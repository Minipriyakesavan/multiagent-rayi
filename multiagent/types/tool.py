"""
types/tool.py — defines tools that agents and the MCP server expose.

Tools are functions the AI model can invoke to interact with the world:
read a file, run a shell command, query memory, call an external API.

Flow:
  1. ToolDefinition is registered with the system at startup.
  2. The provider sends a ToolCallRequest when the model wants to call one.
  3. The executor looks up the ToolDefinition, calls execute().
  4. The ToolResult is sent back to the model as a tool-response message.

Design: ToolDefinition.execute is a plain async function — no inheritance
needed. Any async callable that takes a dict and returns a str or dict
can be wrapped into a ToolDefinition.
"""

from __future__ import annotations

from typing import Any, Callable, Coroutine

from pydantic import BaseModel, Field


class ToolParameterSchema(BaseModel):
    """Describes one parameter in a tool's input schema (JSON Schema style)."""
    type: str          # "string" | "number" | "boolean" | "array" | "object"
    description: str
    enum: list[str] | None = None   # restrict to specific values
    items: ToolParameterSchema | None = None   # for array types


class ToolDefinition(BaseModel):
    """
    Full definition of a tool — registered at startup.
    The `parameters` field is a JSON Schema object that the model uses
    to know what arguments to pass.
    """
    name: str
    description: str
    parameters: dict[str, Any] = Field(
        default_factory=lambda: {"type": "object", "properties": {}}
    )

    # The actual callable. Not serialized — only lives in memory.
    # Type: async (args: dict) -> str | dict
    execute: Callable[[dict[str, Any]], Coroutine[Any, Any, str | dict[str, Any]]]

    model_config = {"arbitrary_types_allowed": True}


class ToolCall(BaseModel):
    """An invocation of a tool — sent by the model, received by the executor."""
    id: str                       # model-generated call ID
    name: str                     # which tool to call
    arguments: dict[str, Any]


class ToolResult(BaseModel):
    """The result of executing a tool — sent back to the model."""
    tool_call_id: str             # matches ToolCall.id
    name: str
    success: bool
    output: str                   # always serialized to string for the model
    error: str | None = None
