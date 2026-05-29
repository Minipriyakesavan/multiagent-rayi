"""
types/provider.py — the common interface all AI backends must satisfy.

This is the most important abstraction in the whole system.

Every AI provider has a different REST API:
  - OpenAI uses  POST /chat/completions with {"messages": [...]}
  - Anthropic uses POST /messages with {"messages": [...], "system": "..."}
  - Gemini uses  POST /generateContent with {"contents": [...]}
  - Ollama uses  POST /api/chat  with {"messages": [...]}

We normalize them all behind one interface: IProvider.
Agents call provider.complete(messages) and never care which backend
is actually running. Swapping GPT-4 for Claude requires zero agent changes.

Why Protocol instead of ABC here?
    Same reasoning as IAgent — structural typing decouples the providers
    package from the types package at import time.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, Field


class MessageRole(str, Enum):
    SYSTEM    = "system"
    USER      = "user"
    ASSISTANT = "assistant"
    TOOL      = "tool"


class ToolCallRequest(BaseModel):
    """When the model wants to call a tool, it sends one of these."""
    id: str
    name: str
    arguments: dict[str, Any]


class Message(BaseModel):
    """A single turn in a conversation."""
    role: MessageRole
    content: str

    # For tool-result messages: which call this is responding to.
    tool_call_id: str | None = None

    # For assistant messages that include tool invocations.
    tool_calls: list[ToolCallRequest] | None = None


class ToolDefinitionInput(BaseModel):
    """
    A tool description sent to the model so it knows what to call.
    Uses JSON Schema for the parameters field.
    """
    name: str
    description: str
    parameters: dict[str, Any]  # JSON Schema object


class ProviderConfig(BaseModel):
    """Configuration for one provider instance."""
    provider: str       # "openai" | "anthropic" | "gemini" | "cohere" | "ollama"
    api_key: str | None = None
    base_url: str | None = None
    model: str
    temperature: float = 0.7
    max_tokens: int = 4096
    timeout: int = 60   # seconds


class CompletionOptions(BaseModel):
    """Per-call overrides that take precedence over ProviderConfig defaults."""
    temperature: float | None = None
    max_tokens: int | None = None
    tools: list[ToolDefinitionInput] = Field(default_factory=list)
    stop_sequences: list[str] = Field(default_factory=list)


class CompletionResponse(BaseModel):
    """Normalized response from any provider after a completion call."""
    content: str
    model: str
    provider: str
    tokens_used: dict[str, int] = Field(
        default_factory=lambda: {"prompt": 0, "completion": 0, "total": 0}
    )
    finish_reason: str = "stop"   # "stop" | "length" | "tool_calls" | "error"
    tool_calls: list[ToolCallRequest] = Field(default_factory=list)
    duration_ms: int = 0


@runtime_checkable
class IProvider(Protocol):
    """
    The contract every provider adapter must satisfy.

    Agents receive an IProvider instance and call complete() — they
    never import openai, anthropic, or any SDK directly.
    """
    config: ProviderConfig

    async def complete(
        self,
        messages: list[Message],
        options: CompletionOptions | None = None,
    ) -> CompletionResponse:
        """Send messages, return a normalized completion response."""
        ...

    async def ping(self) -> bool:
        """Return True if the provider API is reachable."""
        ...
