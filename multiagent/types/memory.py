"""
types/memory.py — defines how knowledge is stored and retrieved.

Memory has two tiers:

  Short-term: lives in RAM for the duration of one session.
    Purpose: share context between agents running in the same swarm.
    Example: PlannerAgent's output becomes context for CoderAgent.

  Long-term: persisted to disk or a database, survives restarts.
    Purpose: learn from past runs. Give agents history.
    Example: "Last time we built auth, we used JWT — here's the pattern."

MemoryEntry is intentionally generic. It can hold an agent result,
a user note, or an indexed external document. The `tags` field
supports flexible category-based filtering.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class MemoryTier(str, Enum):
    SHORT_TERM = "short-term"
    LONG_TERM  = "long-term"


class MemoryEntryType(str, Enum):
    TASK_RESULT = "task-result"  # output of a completed agent run
    PLAN        = "plan"         # a completed plan (pattern learning)
    NOTE        = "note"         # user or system annotation
    ERROR       = "error"        # recorded failure with context
    DOCUMENT    = "document"     # indexed external document


class MemoryEntry(BaseModel):
    """A single piece of stored knowledge."""
    id: str
    tier: MemoryTier
    type: MemoryEntryType

    title: str         # human-readable summary for quick scanning
    content: str       # the actual stored knowledge (text or JSON string)

    # Tags support fast category filtering (e.g. ["python", "auth", "bug"]).
    tags: list[str] = Field(default_factory=list)

    # Flexible key-value metadata (e.g. {"task_id": "...", "model": "..."}).
    metadata: dict[str, Any] = Field(default_factory=dict)

    created_at: datetime = Field(default_factory=datetime.utcnow)
    last_accessed_at: datetime = Field(default_factory=datetime.utcnow)

    # Embedding vector for semantic search (populated in Phase 6).
    embedding: list[float] | None = None


class MemoryQuery(BaseModel):
    """What the caller sends to search memory."""
    text: str                         # natural language query
    tags: list[str] | None = None     # optional tag filter
    type: MemoryEntryType | None = None
    tier: MemoryTier | None = None
    limit: int = 5                    # max results


class MemoryResult(BaseModel):
    """What the memory system returns for a query."""
    entries: list[MemoryEntry]
    query: MemoryQuery
    total_found: int


class MemoryWriteInput(BaseModel):
    """
    What you pass to write a new memory entry.
    id, created_at, and last_accessed_at are assigned by the MemoryManager.
    """
    tier: MemoryTier
    type: MemoryEntryType
    title: str
    content: str
    tags: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
