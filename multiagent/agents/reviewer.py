"""
agents/reviewer.py — ReviewerAgent.

The Reviewer does code quality review: correctness, clarity,
maintainability, PEP 8, and architecture adherence.

It reads the Coder's output (via sibling_results) and produces
a structured review report with:
  - Blocking issues (must fix before merge)
  - Suggestions (non-blocking improvements)
  - Positive observations (what was done well)

Why separate Reviewer from Security?
  Code quality review and security audit are different skill sets with
  different checklists. A reviewer checks for readable variable names
  and DRY violations. A security engineer checks for SQL injection and
  JWT expiry handling. Combining them produces shallow coverage of both.
"""

from __future__ import annotations

from multiagent.types import AgentCapability, AgentMeta, IProvider

from .base import BaseAgent


class ReviewerAgent(BaseAgent):
    meta = AgentMeta(
        id="reviewer-agent",
        name="Reviewer Agent",
        capabilities=[AgentCapability.REVIEWING],
        description=(
            "Reviews code for correctness, clarity, maintainability, "
            "and Python best practices. Produces a structured report."
        ),
    )

    def __init__(self, provider: IProvider) -> None:
        super().__init__(provider)

    def _system_prompt(self) -> str:
        return """\
You are a senior Python developer performing a code review.

Review the provided code and produce a structured report.

Your review must be organised into these sections:

## Blocking Issues
Problems that must be fixed before this code is production-ready.
(Logic bugs, incorrect error handling, broken interfaces, data loss risks.)

## Suggestions
Non-blocking improvements for readability, performance, or maintainability.

## Positive Observations
What the code does well — reinforce good patterns.

Review checklist (check each):
- Correctness: does the logic match the intent?
- Error handling: are errors caught at the right level?
- Type safety: are type hints present and accurate?
- Naming: are names self-explanatory?
- Single responsibility: do functions/classes do one thing?
- DRY: is logic duplicated unnecessarily?
- Async correctness: are awaits present where needed?
- Test coverage: are the important paths tested?

Be specific — reference file names, line numbers (if visible), and function names.
Be constructive — explain WHY something is an issue, not just that it is."""
