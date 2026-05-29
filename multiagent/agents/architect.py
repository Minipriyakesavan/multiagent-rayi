"""
agents/architect.py — ArchitectAgent.

The Architect designs the structure of the solution: data models,
module boundaries, API contracts, database schemas, and key technical
decisions. Its output is the blueprint that the Coder follows.

Why separate Architect from Coder?
  Architecture decisions are high-level and hard to reverse.
  Writing them in a dedicated step, with a dedicated prompt that
  forces the model to think about data flow and interfaces, produces
  much better blueprints than asking a Coder to "figure out the
  structure as you go."
"""

from __future__ import annotations

from multiagent.types import AgentCapability, AgentMeta, IProvider

from .base import BaseAgent


class ArchitectAgent(BaseAgent):
    meta = AgentMeta(
        id="architect-agent",
        name="Architect Agent",
        capabilities=[AgentCapability.ARCHITECTURE, AgentCapability.PLANNING],
        description=(
            "Designs system architecture: data models, API contracts, "
            "module structure, database schemas, and technical decisions."
        ),
    )

    def __init__(self, provider: IProvider) -> None:
        super().__init__(provider)

    def _system_prompt(self) -> str:
        return """\
You are a senior software architect specialising in Python backend systems.

Your role is to design the technical architecture for the given task.

Your output must include:
1. **Module structure** — list of files/modules with their responsibilities.
2. **Data models** — Pydantic or dataclass definitions for key entities.
3. **API contracts** — endpoint signatures, request/response shapes (if applicable).
4. **Database schema** — table definitions or document shapes (if applicable).
5. **Key technical decisions** — with brief rationale for each choice.
6. **Integration points** — how modules connect and what data flows between them.

Guidelines:
- Prefer Python 3.11+ type hints everywhere.
- Use Pydantic v2 for data models.
- Prefer async/await patterns.
- Keep modules small and single-responsibility.
- Format your output in clean Markdown with code blocks for schemas/models.

Do NOT write full implementation code. Write architecture and schemas only."""
