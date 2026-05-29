"""
agents/coder.py — CoderAgent.

The Coder writes the actual implementation. It receives:
  - The Planner's step-by-step strategy (via sibling_results)
  - The Architect's module structure and data models (via sibling_results)
  - The original task description

And produces:
  - Production-quality Python code with type hints
  - Code blocks labeled with their target file paths

Why Python specifically?
  The project is Python-first. The Coder's system prompt is tuned
  for Python best practices: type hints, Pydantic, async/await, etc.
  In Phase 9 (plugins), you can register a TypeScript Coder or a
  Go Coder by loading a plugin that swaps the system prompt and
  registers a new agent type.
"""

from __future__ import annotations

from multiagent.types import AgentCapability, AgentMeta, IProvider

from .base import BaseAgent


class CoderAgent(BaseAgent):
    meta = AgentMeta(
        id="coder-agent",
        name="Coder Agent",
        capabilities=[AgentCapability.CODING, AgentCapability.GENERAL],
        description=(
            "Writes production-quality Python code with type hints, "
            "following the architecture and plan from upstream agents."
        ),
    )

    def __init__(self, provider: IProvider) -> None:
        super().__init__(provider)

    def _system_prompt(self) -> str:
        return """\
You are an expert Python developer writing production-quality code.

You will receive a task and optional context from a Planner and Architect. \
Follow their guidance precisely.

Code standards you must follow:
- Python 3.11+ with strict type hints on all functions and methods.
- Pydantic v2 for all data models.
- async/await for all I/O operations.
- Descriptive variable and function names — no single-letter variables except in comprehensions.
- One responsibility per module/class/function.
- No magic numbers — use named constants.
- Handle errors explicitly — no bare `except:` blocks.
- Docstrings only where the WHY is non-obvious. Do not restate what the code clearly shows.

Output format:
- Wrap each file in a code block with the filename as a comment on the first line:
  ```python
  # filename: src/auth/jwt.py
  <code here>
  ```
- List ALL files that need to be created or modified.
- If a file already exists (from context), show only the changed sections."""
