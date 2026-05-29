"""
types/agent.py — defines what an agent is and how it communicates.

Every specialist agent (Planner, Coder, Tester, etc.) must satisfy the
IAgent Protocol. The orchestrator only knows about IAgent — it never
imports any concrete agent class directly.

Why typing.Protocol instead of ABC?
    Protocol = structural typing ("if it walks like a duck and quacks like
    a duck, it's a duck"). Any class with the right methods is automatically
    an IAgent, without needing to inherit from it. This is the Python
    equivalent of TypeScript interfaces.

    ABC = nominal typing ("you must explicitly inherit from me").
    We use ABC for the concrete BaseAgent in agents/base.py,
    but the interface contract here uses Protocol so the orchestrator
    has no coupling to the agents package at all.
"""

from __future__ import annotations

from enum import Enum
from typing import Protocol, runtime_checkable

from pydantic import BaseModel

# Direct imports are safe — task.py and memory.py do not import from agent.py,
# so there is no circular dependency.
from .memory import MemoryEntry
from .task import SubTask, TaskResult


class AgentCapability(str, Enum):
    """What a given agent is good at. Used by the Selector."""
    PLANNING       = "planning"
    ARCHITECTURE   = "architecture"
    CODING         = "coding"
    TESTING        = "testing"
    REVIEWING      = "reviewing"
    SECURITY       = "security"
    DOCUMENTATION  = "documentation"
    RESEARCH       = "research"
    GENERAL        = "general"


class AgentMeta(BaseModel):
    """
    Static metadata about an agent — registered at startup.
    The Selector reads this to decide which agent to assign to a SubTask.
    """
    id: str                         # unique slug, e.g. "coder-agent"
    name: str                       # display name, e.g. "Coder Agent"
    capabilities: list[AgentCapability]
    description: str
    provider_override: str | None = None  # force a specific AI provider


class AgentContext(BaseModel):
    """
    Everything an agent needs to work on a SubTask.

    The orchestrator assembles this context before calling agent.run().
    Agents build their prompts from this — they don't fetch their own
    context independently.
    """
    sub_task: SubTask
    memory_entries: list[MemoryEntry]   # relevant past context
    sibling_results: list[TaskResult]   # other SubTasks already completed
    session_id: str


@runtime_checkable
class IAgent(Protocol):
    """
    The contract every agent must satisfy.

    @runtime_checkable means you can do `isinstance(obj, IAgent)` at runtime,
    which is useful for the agent registry to validate registered agents.
    """
    meta: AgentMeta

    async def run(self, context: AgentContext) -> TaskResult:
        """Execute the SubTask and return the result."""
        ...

    async def ping(self) -> bool:
        """Return True if the agent and its provider are reachable."""
        ...
