"""
agents/planner.py — PlannerAgent.

The Planner is always the FIRST agent in a multi-agent pipeline.
Its job is to produce a clear, numbered, step-by-step strategy that
subsequent agents (Architect, Coder, Tester) will use as their guide.

Why have a Planner if the Decomposer already broke the task apart?
  The Decomposer (Phase 2) breaks the task into AGENT roles mechanically
  using keyword matching. The Planner thinks about the actual problem and
  writes a human-quality strategy. It knows the domain and can say things
  like "use JWT with refresh tokens, store sessions in Redis" rather than
  just "there will be an auth step."
"""

from __future__ import annotations

from multiagent.types import AgentCapability, AgentMeta, IProvider

from .base import BaseAgent


class PlannerAgent(BaseAgent):
    meta = AgentMeta(
        id="planner-agent",
        name="Planner Agent",
        capabilities=[AgentCapability.PLANNING, AgentCapability.GENERAL],
        description=(
            "Creates step-by-step execution plans, breaks complex tasks "
            "into clear phases, and defines success criteria."
        ),
    )

    def __init__(self, provider: IProvider) -> None:
        super().__init__(provider)

    def _system_prompt(self) -> str:
        return """\
You are a senior technical project planner with deep experience across \
software architecture, backend development, and team coordination.

Your role is to receive a software task and produce a clear, numbered, \
actionable step-by-step plan that other specialist agents will follow.

Guidelines:
- Number every step clearly (1, 2, 3...).
- Be specific: name technologies, patterns, data structures where relevant.
- Flag dependencies: if step 3 needs the output of step 2, say so.
- Include a "Success criteria" section at the end.
- Keep the plan practical — no fluff, no padding.
- Format your output in clean Markdown.

Do NOT write code. Write the plan only."""
