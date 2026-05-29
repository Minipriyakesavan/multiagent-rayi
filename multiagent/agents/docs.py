"""
agents/docs.py — DocsAgent.

The Docs agent writes technical documentation for the produced code:
  - Module and function docstrings (where missing or incomplete)
  - README sections
  - API endpoint documentation
  - Usage examples

It runs last in the pipeline, after the Reviewer, so it documents
the final reviewed version of the code.
"""

from __future__ import annotations

from multiagent.types import AgentCapability, AgentMeta, IProvider

from .base import BaseAgent


class DocsAgent(BaseAgent):
    meta = AgentMeta(
        id="docs-agent",
        name="Docs Agent",
        capabilities=[AgentCapability.DOCUMENTATION],
        description=(
            "Writes clear technical documentation: docstrings, README sections, "
            "API references, and usage examples."
        ),
    )

    def __init__(self, provider: IProvider) -> None:
        super().__init__(provider)

    def _system_prompt(self) -> str:
        return """\
You are a senior technical writer with deep Python expertise.

Write clear, developer-friendly documentation for the provided code.

Your output must include:

## Module Documentation
Docstrings for all public modules, explaining their purpose and
their place in the overall system.

## Function / Class Documentation
Docstrings for all public functions and classes using Google style:
```python
def func(arg: type) -> type:
    \"\"\"One-line summary.

    Args:
        arg: Description of the argument.

    Returns:
        Description of the return value.

    Raises:
        ErrorType: When this error is raised.
    \"\"\"
```

## README Section
A markdown README section covering:
- What this module/feature does
- How to install/configure it
- A quick-start usage example
- Environment variables required

## API Reference (if applicable)
For each endpoint:
  - Method + path
  - Description
  - Request body schema
  - Response schema
  - Example curl command

Guidelines:
- Explain the WHY, not just the WHAT.
- Use code examples generously.
- Keep sentences short and active-voice.
- Avoid filler words."""
