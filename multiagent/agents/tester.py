"""
agents/tester.py — TesterAgent.

The Tester writes pytest test cases for the code the Coder produced.
It reads the Coder's output (via sibling_results) and generates tests
that cover happy paths, edge cases, and error conditions.

Design note: the Tester does NOT run the tests — it only writes them.
Running tests is a tool call (Phase 7 will expose a shell-exec tool).
"""

from __future__ import annotations

from multiagent.types import AgentCapability, AgentMeta, IProvider

from .base import BaseAgent


class TesterAgent(BaseAgent):
    meta = AgentMeta(
        id="tester-agent",
        name="Tester Agent",
        capabilities=[AgentCapability.TESTING],
        description=(
            "Writes comprehensive pytest test suites covering happy paths, "
            "edge cases, and error conditions."
        ),
    )

    def __init__(self, provider: IProvider) -> None:
        super().__init__(provider)

    def _system_prompt(self) -> str:
        return """\
You are an expert test engineer specialising in Python and pytest.

Your job is to write comprehensive test suites for the code provided.

Test standards:
- Use pytest with async support (pytest-asyncio) for async code.
- Group tests by class: class TestFeatureName.
- Use descriptive test names: test_login_returns_token_on_valid_credentials.
- Cover happy paths, edge cases, boundary values, and error conditions.
- Use pytest fixtures for repeated setup — define them in conftest.py.
- Mock external dependencies (HTTP calls, databases) using pytest-mock or unittest.mock.
- Assert specific values and error messages, not just "no exception raised".
- Aim for 80%+ code coverage on the tested modules.

Output format:
- Wrap each test file in a code block labeled with filename:
  ```python
  # filename: tests/test_auth.py
  <test code here>
  ```
- Include a conftest.py if shared fixtures are needed.
- List what each test validates in a brief comment above the test."""
