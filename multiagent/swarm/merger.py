"""
swarm/merger.py — combines multiple agent outputs into one MergedResult.

The merger runs after all agents complete. It:
  1. Picks the "primary output" — the most important result
     (coder > architect > planner > other > last successful).
  2. Builds a unified markdown summary showing every agent's contribution.
  3. Computes totals: tokens, duration, success rate.

Why have a Merger at all?
  Each agent produces one TaskResult (a piece of the whole).
  External callers (CLI, MCP, the user) want ONE answer.
  The Merger turns N results into 1 coherent response — it's the
  "reduce" step of the map-reduce pattern.

MergedResult is what gets:
  - Returned to the caller of Orchestrator.run()
  - Stored in long-term memory as a "plan" entry
  - Surfaced by the MCP health-check tool
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from multiagent.types import Plan, TaskResult

# Agent types in descending priority for "primary output" selection.
# We want the coder's output as the primary result for coding tasks,
# planner's for planning tasks, etc.
_PRIMARY_PRIORITY = [
    "coder", "architect", "planner",
    "reviewer", "security", "tester", "docs",
]


class MergedResult(BaseModel):
    """
    The combined output of a completed swarm run.
    Contains every agent's result plus a unified summary.
    """
    task_id: str
    plan_id: str

    # True only when ALL steps succeeded.
    success: bool
    # True when at least one step succeeded (partial run is still useful).
    partial_success: bool

    # Per-agent results in execution order.
    results: list[TaskResult]

    # The "main" output extracted from the most important successful agent.
    primary_output: str

    # Markdown document combining all agent outputs — good for storage and display.
    summary: str

    total_tokens: int
    total_duration_ms: int
    agent_count: int
    completed_at: datetime = Field(default_factory=datetime.utcnow)


class ResultMerger:
    """
    Combines a list of TaskResult objects into one MergedResult.
    Instantiated fresh per swarm run — no shared state.
    """

    def merge(self, plan: Plan, results: list[TaskResult]) -> MergedResult:
        successful = [r for r in results if r.success]

        primary = self._pick_primary(successful)
        total_tokens = sum(r.tokens_used or 0 for r in results)
        total_duration = sum(r.duration_ms or 0 for r in results)
        summary = self._build_summary(plan, results)

        return MergedResult(
            task_id=plan.task_id,
            plan_id=plan.id,
            success=len(successful) == len(results) and len(results) > 0,
            partial_success=len(successful) > 0,
            results=results,
            primary_output=primary.output if primary else "",
            summary=summary,
            total_tokens=total_tokens,
            total_duration_ms=total_duration,
            agent_count=len(results),
        )

    def _pick_primary(self, successful: list[TaskResult]) -> TaskResult | None:
        """Return the highest-priority successful result."""
        for priority_type in _PRIMARY_PRIORITY:
            for r in successful:
                if r.agent_type == priority_type:
                    return r
        # Fall back to the last successful result.
        return successful[-1] if successful else None

    def _build_summary(self, plan: Plan, results: list[TaskResult]) -> str:
        """Build a markdown document summarising all agent outputs."""
        successful = [r for r in results if r.success]
        total_tokens = sum(r.tokens_used or 0 for r in results)

        header = [
            "# Multi-Agent Pipeline Results",
            "",
            f"**Plan:** {plan.summary}",
            f"**Agents run:** {len(results)}  "
            f"**Succeeded:** {len(successful)}  "
            f"**Total tokens:** {total_tokens:,}",
            "",
            "---",
            "",
        ]

        body: list[str] = []
        for r in results:
            ok = "OK" if r.success else "FAIL"
            meta_parts = []
            if r.tokens_used:
                meta_parts.append(f"{r.tokens_used:,} tokens")
            if r.duration_ms:
                meta_parts.append(f"{r.duration_ms:,}ms")
            meta = " | ".join(meta_parts)

            body.append(f"## [{ok}] {r.agent_type.upper()} Agent")
            if meta:
                body.append(f"*{meta}*")
            body.append("")
            if r.success:
                body.append(r.output)
            else:
                body.append(f"*Error: {r.error or 'Unknown error'}*")
            body.append("")
            body.append("---")
            body.append("")

        return "\n".join(header + body)
