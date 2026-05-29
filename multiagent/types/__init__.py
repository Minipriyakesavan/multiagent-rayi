"""
types/ — single import point for every shared model in the system.

All other packages import from here:
    from multiagent.types import Task, SubTask, IAgent, Plan ...

Never import directly from a sub-module (e.g. types.task) — always go
through this __init__.py so reorganizing internals doesn't break callers.
"""

from .task import Task, SubTask, TaskResult, Artifact, TaskStatus, TaskPriority
from .agent import AgentMeta, AgentContext, AgentCapability, IAgent
from .plan import Plan, PlanStep, PlanStatus
from .memory import (
    MemoryEntry,
    MemoryQuery,
    MemoryResult,
    MemoryWriteInput,
    MemoryTier,
    MemoryEntryType,
)
from .provider import (
    Message,
    MessageRole,
    ProviderConfig,
    CompletionOptions,
    CompletionResponse,
    ToolCallRequest,
    ToolDefinitionInput,
    IProvider,
)
from .tool import ToolDefinition, ToolCall, ToolResult, ToolParameterSchema

__all__ = [
    # task
    "Task", "SubTask", "TaskResult", "Artifact", "TaskStatus", "TaskPriority",
    # agent
    "AgentMeta", "AgentContext", "AgentCapability", "IAgent",
    # plan
    "Plan", "PlanStep", "PlanStatus",
    # memory
    "MemoryEntry", "MemoryQuery", "MemoryResult", "MemoryWriteInput",
    "MemoryTier", "MemoryEntryType",
    # provider
    "Message", "MessageRole", "ProviderConfig", "CompletionOptions",
    "CompletionResponse", "ToolCallRequest", "ToolDefinitionInput", "IProvider",
    # tool
    "ToolDefinition", "ToolCall", "ToolResult", "ToolParameterSchema",
]
