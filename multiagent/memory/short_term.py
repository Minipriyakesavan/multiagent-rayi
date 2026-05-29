"""
memory/short_term.py — in-RAM memory for the current session.

Short-term memory:
  - Stores entries in a plain Python dict (no disk I/O).
  - Cleared when the process restarts.
  - Used to share context between agents running in the same swarm:
    e.g. the Planner's output is stored here and the Coder can
    retrieve it via a memory search before starting its work.

Why not just pass results directly as sibling_results?
  Memory gives agents a richer, more flexible recall mechanism:
  - They can query by keyword, not just iterate over a list.
  - They can find results from EARLIER sessions (via long-term memory).
  - The memory abstraction stays the same whether the data is in RAM or on disk.
"""

from __future__ import annotations

import logging
from datetime import datetime

from multiagent.types import MemoryEntry, MemoryQuery

from .search import filter_and_rank

log = logging.getLogger(__name__)


class ShortTermMemory:
    """In-RAM key-value store for the current session's memory entries."""

    def __init__(self) -> None:
        self._store: dict[str, MemoryEntry] = {}

    async def write(self, entry: MemoryEntry) -> None:
        self._store[entry.id] = entry
        log.debug("ShortTerm: +entry id=%s title=%r", entry.id[:8], entry.title)

    async def get(self, entry_id: str) -> MemoryEntry | None:
        entry = self._store.get(entry_id)
        if entry:
            entry.last_accessed_at = datetime.utcnow()
        return entry

    async def search(self, query: MemoryQuery) -> list[MemoryEntry]:
        return filter_and_rank(list(self._store.values()), query)

    def clear(self) -> None:
        self._store.clear()
        log.debug("ShortTerm: cleared")

    def count(self) -> int:
        return len(self._store)
