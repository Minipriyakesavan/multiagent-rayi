"""
swarm/tracker.py — per-agent status tracking inside a swarm run.

The tracker is a lightweight observer: agents don't know it exists.
The SwarmExecutor calls mark_running() and mark_done() as agents
start and finish, giving us a real-time view of swarm progress.

Used by:
  - SwarmExecutor:  to record start/finish times
  - main.py:        to print the execution summary table
  - Phase 7 MCP:    to expose swarm status to external clients
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from multiagent.types import Plan, TaskResult


@dataclass
class AgentStatus:
    """Runtime state of one SubTask."""
    sub_task_id: str
    agent_type: str
    status: str = "pending"       # pending | running | completed | failed
    started_at: datetime | None = None
    finished_at: datetime | None = None
    tokens_used: int = 0
    error: str | None = None

    @property
    def duration_ms(self) -> int | None:
        if self.started_at and self.finished_at:
            return int((self.finished_at - self.started_at).total_seconds() * 1000)
        return None


class SwarmTracker:
    """
    Records the real-time lifecycle of every SubTask in a Plan.

    SwarmExecutor calls:
        tracker.init_plan(plan)          — register all steps
        tracker.mark_running(step_id)   — when a step starts
        tracker.mark_done(result)       — when a step finishes

    Everyone else reads:
        tracker.summary_lines()         — human-readable status table
        tracker.total_tokens()          — total API tokens consumed
    """

    def __init__(self) -> None:
        self._statuses: dict[str, AgentStatus] = {}

    def init_plan(self, plan: Plan) -> None:
        """Register all steps from the plan as 'pending'."""
        for step in plan.steps:
            self._statuses[step.id] = AgentStatus(
                sub_task_id=step.id,
                agent_type=step.agent_type,
            )

    def mark_running(self, sub_task_id: str) -> None:
        if sub_task_id in self._statuses:
            s = self._statuses[sub_task_id]
            s.status = "running"
            s.started_at = datetime.utcnow()

    def mark_done(self, result: TaskResult) -> None:
        if result.sub_task_id not in self._statuses:
            return
        s = self._statuses[result.sub_task_id]
        s.status = "completed" if result.success else "failed"
        s.finished_at = datetime.utcnow()
        s.tokens_used = result.tokens_used or 0
        s.error = result.error

    def get(self, sub_task_id: str) -> AgentStatus | None:
        return self._statuses.get(sub_task_id)

    def summary_lines(self) -> list[str]:
        """Return a table of agent statuses for logging."""
        lines = []
        for s in self._statuses.values():
            dur = f"{s.duration_ms}ms" if s.duration_ms else "---"
            tok = f"tokens={s.tokens_used:,}" if s.tokens_used else ""
            err = f"  err={s.error[:40]!r}" if s.error else ""
            lines.append(
                f"  [{s.status.upper():<10}] {s.agent_type:<12} {dur:<10} {tok}{err}"
            )
        return lines

    def total_tokens(self) -> int:
        return sum(s.tokens_used for s in self._statuses.values())
