"""
orchestrator/router.py — decides the execution path for a Plan.

Responsibility: look at a Plan's steps and decide whether to run
through a single-agent path or a multi-agent swarm path.

The Router does NOT run any agents. It only sets plan.execution_mode
and confirms or overrides what the Decomposer suggested.

Why a separate Router when the Decomposer already sets execution_mode?
  - The Decomposer decides "how many agents are needed for this task".
  - The Router decides "given what we know about current system state
    (concurrency limits, provider availability, cost constraints),
    should we actually use the swarm, or fall back to single-agent?"
  - In Phase 5 (Swarm), the Router will also consider provider health
    and budget limits before committing to parallel execution.

For Phase 2, the routing logic is straightforward:
  - 1 step  → single
  - 2+ steps → swarm (unless forced to single by caller or config)
"""

from __future__ import annotations

import logging

from multiagent.config.loader import get_settings
from multiagent.types import Plan, Task

log = logging.getLogger(__name__)


class RoutingDecision:
    """Value object returned by the Router."""

    def __init__(self, mode: str, reason: str) -> None:
        self.mode = mode      # "single" or "swarm"
        self.reason = reason  # human-readable explanation

    def __repr__(self) -> str:
        return f"RoutingDecision(mode={self.mode!r}, reason={self.reason!r})"


class TaskRouter:
    """
    Examines a Plan and returns a RoutingDecision.

    The decision is then written back to plan.execution_mode by the
    Orchestrator before passing the plan to the Swarm Executor.
    """

    def __init__(self) -> None:
        self._config = get_settings()

    async def route(self, task: Task, plan: Plan) -> RoutingDecision:
        """
        Determine execution mode for the given plan.

        Args:
            task:  the original Task (used to check caller hints)
            plan:  the Plan produced by the Decomposer

        Returns:
            RoutingDecision with .mode ("single" | "swarm") and .reason
        """
        step_count = len(plan.steps)

        # ── Rule 1: caller explicitly requested single-agent ─────────────
        if task.preferred_agent:
            decision = RoutingDecision(
                mode="single",
                reason=f"Caller requested agent '{task.preferred_agent}' explicitly.",
            )
            log.info("Route: %s", decision)
            return decision

        # ── Rule 2: only one step in the plan ────────────────────────────
        if step_count <= 1:
            decision = RoutingDecision(
                mode="single",
                reason="Plan has only one step — no swarm needed.",
            )
            log.info("Route: %s", decision)
            return decision

        # ── Rule 3: swarm concurrency is set to 1 in config ──────────────
        if self._config.swarm_concurrency == 1:
            decision = RoutingDecision(
                mode="single",
                reason="SWARM_CONCURRENCY=1, running sequentially.",
            )
            log.info("Route: %s", decision)
            return decision

        # ── Rule 4: multi-step plan → use swarm ──────────────────────────
        decision = RoutingDecision(
            mode="swarm",
            reason=f"Plan has {step_count} steps — dispatching to swarm executor.",
        )
        log.info("Route: %s", decision)
        return decision
