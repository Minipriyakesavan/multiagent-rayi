"""
swarm/executor.py — parallel agent execution with dependency ordering.

Algorithm: wave-based BFS (Breadth-First Search)
─────────────────────────────────────────────────
Each "wave" is a batch of SubTasks whose dependencies are all satisfied.
Agents in the same wave run concurrently via asyncio.gather().
After a wave completes, the scheduler finds the next batch.

Example for a 6-step JWT auth plan:
  Wave 1:  [planner]                       → 1 API call
  Wave 2:  [architect]                     → 1 API call   (needs planner)
  Wave 3:  [coder]                         → 1 API call   (needs architect)
  Wave 4:  [tester, reviewer, security]    → 3 PARALLEL API calls (all need coder)

Without swarm: 6 sequential calls = sum of all latencies (~90s)
With swarm:    4 waves = planner + architect + coder + max(tester, reviewer, security)
               = much faster because wave 4 runs in parallel (~50s)

The semaphore limits how many API calls happen at the exact same moment.
SWARM_CONCURRENCY=4 means at most 4 agents can call the AI at once.
If a wave has 5 ready agents and concurrency=4, one will wait for a slot.

Why asyncio.gather + semaphore instead of a task queue?
  - gather() is simpler — we think in waves, not in individual tasks.
  - semaphore handles burst limiting without a separate worker pool.
  - For our use case (≤10 agents per plan), this is optimal.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime

from multiagent.types import AgentContext, IAgent, MemoryQuery, Plan, SubTask, TaskResult
from multiagent.orchestrator.selector import AgentSelector, SelectionError

from .merger import MergedResult, ResultMerger
from .scheduler import SwarmScheduler
from .tracker import SwarmTracker

log = logging.getLogger(__name__)


class SwarmExecutor:
    """
    Executes a Plan's SubTasks in parallel with dependency ordering.

    Instantiated fresh per run — no state leaks between tasks.

    Usage:
        executor = SwarmExecutor(agent_registry, memory_manager, concurrency=4)
        merged = await executor.execute(plan)
    """

    def __init__(
        self,
        agent_registry: dict[str, IAgent],
        memory_manager=None,       # MemoryManager | None
        event_bus=None,            # EventBus | None  (Phase 8)
        max_concurrency: int = 4,
        session_id: str = "",
    ) -> None:
        self._selector   = AgentSelector(agent_registry)
        self._memory     = memory_manager
        self._bus        = event_bus
        self._semaphore  = asyncio.Semaphore(max_concurrency)
        self._scheduler  = SwarmScheduler()
        self._tracker    = SwarmTracker()
        self._merger     = ResultMerger()
        self._session_id = session_id

    # ── Public entry point ────────────────────────────────────────────────

    async def execute(self, plan: Plan) -> MergedResult:
        """
        Run all SubTasks in dependency order, as many in parallel as allowed.
        Returns a MergedResult combining all agent outputs.
        """
        self._tracker.init_plan(plan)
        log.info(
            "[Swarm] Starting  plan=%s  steps=%d  concurrency=%d",
            plan.id[:8], len(plan.steps), self._semaphore._value,
        )

        # completed_ids includes BOTH successful and failed steps
        # so that deps are always satisfiable (failed deps produce empty siblings).
        completed_ids: set[str] = set()
        all_results: list[TaskResult] = []
        wave_num = 0

        while not self._scheduler.is_finished(plan, completed_ids):

            if self._scheduler.has_deadlock(plan, completed_ids, running_ids=set()):
                log.error(
                    "[Swarm] Deadlock: remaining steps have unsatisfied deps. "
                    "Completed=%d  Total=%d", len(completed_ids), len(plan.steps)
                )
                break

            ready = self._scheduler.get_ready(plan, completed_ids, running_ids=set())
            if not ready:
                break

            wave_num += 1
            names = [s.agent_type for s in ready]
            log.info("[Swarm] Wave %d  agents=%s", wave_num, names)

            # Mark all steps in this wave as running before launching
            for step in ready:
                self._tracker.mark_running(step.id)

            # Snapshot of results so far — every agent in this wave gets the
            # SAME view of previously completed work (their sibling context).
            sibling_snapshot = list(all_results)

            # Launch the wave concurrently (semaphore caps API parallelism)
            wave_coros = [
                self._run_bounded(step, sibling_snapshot)
                for step in ready
            ]
            wave_raw = await asyncio.gather(*wave_coros, return_exceptions=True)

            # Collect results, normalise exceptions into failed TaskResults
            for step, raw in zip(ready, wave_raw):
                if isinstance(raw, BaseException):
                    result = TaskResult(
                        sub_task_id=step.id,
                        agent_type=step.agent_type,
                        success=False,
                        output="",
                        error=str(raw),
                        completed_at=datetime.utcnow(),
                    )
                else:
                    result = raw

                all_results.append(result)
                completed_ids.add(step.id)
                self._tracker.mark_done(result)

                flag = "OK  " if result.success else "FAIL"
                log.info(
                    "[Swarm]   [%s] %-12s  tokens=%-6s  %sms",
                    flag, step.agent_type,
                    result.tokens_used or 0, result.duration_ms or 0,
                )

        # Print the execution summary table
        log.info("[Swarm] Execution complete  waves=%d", wave_num)
        for line in self._tracker.summary_lines():
            log.info(line)
        log.info("[Swarm] Total tokens: %d", self._tracker.total_tokens())

        return self._merger.merge(plan, all_results)

    # ── Private helpers ───────────────────────────────────────────────────

    async def _run_bounded(
        self,
        step: SubTask,
        sibling_results: list[TaskResult],
    ) -> TaskResult:
        """Acquire the semaphore, then run the step. Releases on completion."""
        async with self._semaphore:
            return await self._run_step(step, sibling_results)

    async def _run_step(
        self,
        step: SubTask,
        sibling_results: list[TaskResult],
    ) -> TaskResult:
        """Select the agent, build context, run, return result."""

        # ── Select agent ─────────────────────────────────────────────────
        try:
            agent = await self._selector.select(step)
        except SelectionError as exc:
            log.error("[Swarm] No agent for step %s (%s): %s", step.id[:8], step.agent_type, exc)
            return TaskResult(
                sub_task_id=step.id,
                agent_type=step.agent_type,
                success=False,
                output="",
                error=str(exc),
                completed_at=datetime.utcnow(),
            )

        # ── Retrieve memory context ───────────────────────────────────────
        # Ask memory for past work relevant to this step.
        # Phase 6 integrates this — in Phase 5 it gracefully does nothing.
        memory_entries = []
        if self._memory:
            try:
                query_text = f"{step.agent_type} {step.description[:120]}"
                mem = await self._memory.search(MemoryQuery(text=query_text, limit=3))
                memory_entries = mem.entries
                if memory_entries:
                    log.debug(
                        "[Swarm] Memory: found %d relevant entries for %s",
                        len(memory_entries), step.agent_type,
                    )
            except Exception as exc:
                log.warning("[Swarm] Memory search failed for step %s: %s", step.id[:8], exc)

        # ── Build context ─────────────────────────────────────────────────
        context = AgentContext(
            sub_task=step,
            memory_entries=memory_entries,
            sibling_results=sibling_results,   # previous waves only
            session_id=self._session_id,
        )

        # Phase 8: emit agent.started before calling the model
        if self._bus:
            await self._bus.emit("agent.started", {
                "agent_id": agent.meta.id, "sub_task_id": step.id,
            })

        # ── Run agent ─────────────────────────────────────────────────────
        try:
            result = await agent.run(context)
        except Exception as exc:
            log.exception(
                "[Swarm] Agent %s raised on step %s", agent.meta.id, step.id[:8]
            )
            result = TaskResult(
                sub_task_id=step.id,
                agent_type=step.agent_type,
                success=False,
                output="",
                error=str(exc),
                completed_at=datetime.utcnow(),
            )

        # Phase 8: emit agent.completed
        if self._bus:
            await self._bus.emit("agent.completed", {
                "agent_id": agent.meta.id,
                "sub_task_id": step.id,
                "success": result.success,
                "tokens": result.tokens_used,
            })

        return result
