"""
orchestrator/orchestrator.py — the public API of the core engine (Phase 8).

Phase 8 adds: EventBus integration.
  - task.created emitted after intake validates the task
  - task.completed emitted after execution finishes (with MergedResult)
  - agent.started / agent.completed emitted by SwarmExecutor via bus

The EventBus is optional: pass bus=None and no events are emitted.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from multiagent.config.loader import get_settings
from multiagent.types import (
    AgentContext,
    IAgent,
    MemoryQuery,
    Plan,
    Task,
    TaskResult,
    TaskStatus,
)

from .decomposer import TaskDecomposer
from .intake import TaskIntake
from .router import TaskRouter
from .selector import AgentSelector, SelectionError

if TYPE_CHECKING:
    from multiagent.hooks.events import EventBus
    from multiagent.memory.manager import MemoryManager
    from multiagent.swarm.merger import MergedResult

log = logging.getLogger(__name__)


class Orchestrator:
    """
    Coordinates the full task lifecycle from raw input to merged result.

    Constructor args:
        agent_registry  — dict of agent instances
        memory_manager  — optional MemoryManager for recall and storage
        event_bus       — optional EventBus for hook notifications
    """

    def __init__(
        self,
        agent_registry: dict[str, IAgent],
        memory_manager: MemoryManager | None = None,
        event_bus: EventBus | None = None,
    ) -> None:
        self._registry   = agent_registry
        self._memory     = memory_manager
        self._bus        = event_bus
        self._intake     = TaskIntake()
        self._decomposer = TaskDecomposer()
        self._router     = TaskRouter()
        self._selector   = AgentSelector(agent_registry)
        self._session_id = str(uuid.uuid4())
        log.info("Orchestrator ready (session=%s)", self._session_id)

    # ── Public API ─────────────────────────────────────────────────────────

    async def run(self, raw_input: dict) -> MergedResult:
        """Full pipeline: intake → decompose → route → execute → store memory."""
        task  = await self._intake.receive(raw_input)

        # Phase 8: emit task.created
        if self._bus:
            await self._bus.emit("task.created", {
                "task_id":  task.id,
                "title":    task.title,
                "priority": task.priority.value,
            })

        plan   = await self._build_plan(task)
        merged = await (
            self._run_swarm(task, plan)
            if plan.execution_mode == "swarm"
            else self._run_single(task, plan)
        )

        # Phase 8: emit task.completed
        if self._bus:
            await self._bus.emit("task.completed", {
                "task_id":          task.id,
                "task_title":       task.title,
                "success":          merged.success,
                "total_tokens":     merged.total_tokens,
                "agent_count":      merged.agent_count,
                "total_duration_ms": merged.total_duration_ms,
                "merged_result":    merged,
            })

        if self._memory and merged.partial_success:
            await self._persist_results(merged, task)

        return merged

    async def plan_only(self, raw_input: dict) -> Plan:
        task = await self._intake.receive(raw_input)
        return await self._build_plan(task)

    async def intake_only(self, raw_input: dict) -> Task:
        return await self._intake.receive(raw_input)

    # ── Swarm path ─────────────────────────────────────────────────────────

    async def _run_swarm(self, task: Task, plan: Plan) -> MergedResult:
        from multiagent.swarm.executor import SwarmExecutor
        config = get_settings()
        executor = SwarmExecutor(
            agent_registry=self._registry,
            memory_manager=self._memory,
            event_bus=self._bus,          # Phase 8: pass bus into executor
            max_concurrency=config.swarm_concurrency,
            session_id=self._session_id,
        )
        task.status = TaskStatus.RUNNING
        merged = await executor.execute(plan)
        task.status = TaskStatus.COMPLETED if merged.success else TaskStatus.FAILED
        task.updated_at = datetime.utcnow()
        return merged

    # ── Single-agent path ──────────────────────────────────────────────────

    async def _run_single(self, task: Task, plan: Plan) -> MergedResult:
        from multiagent.swarm.merger import ResultMerger
        results: list[TaskResult] = []
        task.status = TaskStatus.RUNNING

        for step in plan.steps:
            memory_entries = []
            if self._memory:
                mem = await self._memory.search(MemoryQuery(text=step.description[:120], limit=3))
                memory_entries = mem.entries

            try:
                agent = await self._selector.select(step)
            except SelectionError as exc:
                results.append(TaskResult(
                    sub_task_id=step.id, agent_type=step.agent_type,
                    success=False, output="", error=str(exc),
                    completed_at=datetime.utcnow(),
                ))
                continue

            if self._bus:
                await self._bus.emit("agent.started", {
                    "agent_id": agent.meta.id, "sub_task_id": step.id
                })

            context = AgentContext(
                sub_task=step, memory_entries=memory_entries,
                sibling_results=list(results), session_id=self._session_id,
            )
            try:
                result = await agent.run(context)
            except Exception as exc:
                log.exception("Agent %s failed", agent.meta.id)
                result = TaskResult(
                    sub_task_id=step.id, agent_type=step.agent_type,
                    success=False, output="", error=str(exc),
                    completed_at=datetime.utcnow(),
                )

            if self._bus:
                await self._bus.emit("agent.completed", {
                    "agent_id": agent.meta.id, "sub_task_id": step.id,
                    "success": result.success, "tokens": result.tokens_used,
                })

            results.append(result)

        task.status = TaskStatus.COMPLETED if all(r.success for r in results) else TaskStatus.FAILED
        task.updated_at = datetime.utcnow()
        return ResultMerger().merge(plan, results)

    # ── Helpers ────────────────────────────────────────────────────────────

    async def _build_plan(self, task: Task) -> Plan:
        plan     = await self._decomposer.decompose(task)
        decision = await self._router.route(task, plan)
        plan.execution_mode = decision.mode
        plan.updated_at = datetime.utcnow()
        log.info("Plan ready: mode=%s  steps=%d  task=%s",
                 plan.execution_mode, len(plan.steps), task.id[:8])
        return plan

    async def _persist_results(self, merged: MergedResult, task: Task) -> None:
        if not self._memory:
            return
        stored = 0
        for result in merged.results:
            if result.success and result.output.strip():
                await self._memory.store_result(result, task.title)
                stored += 1
        await self._memory.store_plan_summary(merged.summary, task.title)
        log.info("Memory: stored %d agent results + plan summary", stored)
