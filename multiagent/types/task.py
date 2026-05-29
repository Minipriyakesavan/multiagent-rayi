"""
types/task.py — the shape of work flowing through the orchestrator.

A Task is the raw unit of work that arrives from outside the system
(CLI, MCP call, API request). The orchestrator normalizes it and may
split it into one or more SubTask objects that agents actually execute.

Why separate Task and SubTask?
    Task  = what the user asked for (coarse-grained, comes from outside)
    SubTask = what one agent will work on (fine-grained, created internally)

This separation lets the Decomposer decide granularity without changing
the external input contract.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class TaskStatus(str, Enum):
    """Lifecycle states every Task and SubTask passes through."""
    PENDING   = "pending"    # received, not yet started
    PLANNING  = "planning"   # orchestrator is building the plan
    RUNNING   = "running"    # agent(s) are actively working
    MERGING   = "merging"    # combining agent outputs
    COMPLETED = "completed"  # successfully finished
    FAILED    = "failed"     # unrecoverable error
    CANCELLED = "cancelled"  # stopped by user or system


class TaskPriority(str, Enum):
    """Controls swarm scheduling order."""
    LOW      = "low"
    NORMAL   = "normal"
    HIGH     = "high"
    CRITICAL = "critical"


class Task(BaseModel):
    """
    The raw task that enters the system from an external source.
    Created by intake.py after validating the caller's input.
    """
    id: str
    title: str
    description: str
    priority: TaskPriority = TaskPriority.NORMAL
    status: TaskStatus = TaskStatus.PENDING

    # Caller hints — optional, the system can ignore or override these.
    preferred_provider: str | None = None
    preferred_agent: str | None = None

    # Arbitrary context the caller wants agents to see (e.g. project files).
    context: dict[str, Any] = Field(default_factory=dict)

    # Optional callback ID to notify when the task finishes.
    callback_id: str | None = None

    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class SubTask(BaseModel):
    """
    A piece of the original Task assigned to one specific agent.
    Created by decomposer.py — never arrives from outside the system.
    """
    id: str
    parent_task_id: str       # which Task this belongs to
    agent_type: str           # which kind of agent should handle it
    title: str
    description: str
    status: TaskStatus = TaskStatus.PENDING

    # IDs of SubTasks that must complete before this one starts.
    # The swarm scheduler reads this to build the execution graph.
    depends_on: list[str] = Field(default_factory=list)

    # Populated once the assigned agent completes its work.
    result: TaskResult | None = None

    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class Artifact(BaseModel):
    """
    A structured piece of output beyond plain text —
    e.g. a code block, a generated file, a JSON payload.
    """
    type: str       # "code" | "file" | "json" | "markdown" | "diagram"
    label: str
    content: str
    language: str | None = None   # for code: "python", "typescript", etc.
    file_path: str | None = None  # if this maps to a real file


class TaskResult(BaseModel):
    """What an agent returns after completing a SubTask."""
    sub_task_id: str
    agent_type: str
    success: bool
    output: str                              # main text output
    artifacts: list[Artifact] = Field(default_factory=list)
    tokens_used: int | None = None
    duration_ms: int | None = None
    error: str | None = None
    completed_at: datetime = Field(default_factory=datetime.utcnow)
