"""
memory/manager.py — unified read/write API for both memory tiers.

The MemoryManager is the ONLY way the rest of the system interacts
with memory. Nothing imports ShortTermMemory or PersistentMemory directly.

Two tiers:
  SHORT_TERM  → RAM only, cleared on restart. Used for current-session context.
  LONG_TERM   → RAM + disk (file backend). Survives restarts.

How the orchestrator uses MemoryManager:

  BEFORE an agent runs:
      mem_result = await memory.search(MemoryQuery(text=step.description, limit=3))
      # inject mem_result.entries into AgentContext.memory_entries
      # agents use these in their prompt via BaseAgent._build_messages()

  AFTER an agent completes successfully:
      await memory.store_result(result, task_title)
      # saves output to long-term memory so future runs can reference it

  AFTER the full swarm completes:
      await memory.store_plan_summary(merged_result, task_title)
      # saves the complete pipeline summary for pattern learning

Over time this creates a knowledge base:
  "[CODER] Build JWT auth module" — stores the JWT implementation
  "[TESTER] Build JWT auth module" — stores the test suite
  Future runs on similar tasks retrieve these and produce better output.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime

from multiagent.config.schema import MemorySettings
from multiagent.types import (
    MemoryEntry,
    MemoryEntryType,
    MemoryQuery,
    MemoryResult,
    MemoryTier,
    MemoryWriteInput,
    TaskResult,
)

from .persistent import PersistentMemory
from .short_term import ShortTermMemory

log = logging.getLogger(__name__)


class MemoryManager:

    def __init__(self, config: MemorySettings) -> None:
        self._short_term = ShortTermMemory()

        if config.backend == "file":
            self._long_term: PersistentMemory | None = PersistentMemory(config.path)
        else:
            self._long_term = None
            if config.backend != "none":
                log.warning("Unknown memory backend '%s', using none", config.backend)

    # ── Write ─────────────────────────────────────────────────────────────

    async def write(self, inp: MemoryWriteInput) -> MemoryEntry:
        """
        Store a new memory entry.

        All entries go into short-term RAM.
        LONG_TERM entries are additionally persisted to disk.
        """
        entry = MemoryEntry(
            id=str(uuid.uuid4()),
            tier=inp.tier,
            type=inp.type,
            title=inp.title,
            content=inp.content,
            tags=inp.tags,
            metadata=inp.metadata,
            created_at=datetime.utcnow(),
            last_accessed_at=datetime.utcnow(),
        )

        await self._short_term.write(entry)

        if inp.tier == MemoryTier.LONG_TERM and self._long_term:
            await self._long_term.write(entry)

        log.debug(
            "Memory stored: tier=%s type=%s title=%r",
            inp.tier.value, inp.type.value, inp.title,
        )
        return entry

    async def store_result(self, result: TaskResult, task_title: str) -> MemoryEntry:
        """
        Persist an agent's output as a LONG_TERM memory entry.
        Called after every successful agent run.
        """
        return await self.write(MemoryWriteInput(
            tier=MemoryTier.LONG_TERM,
            type=MemoryEntryType.TASK_RESULT,
            title=f"[{result.agent_type.upper()}] {task_title}",
            content=result.output,
            tags=[result.agent_type, "task-result"],
            metadata={
                "sub_task_id": result.sub_task_id,
                "success": result.success,
                "tokens_used": result.tokens_used,
                "duration_ms": result.duration_ms,
            },
        ))

    async def store_plan_summary(self, summary: str, task_title: str) -> MemoryEntry:
        """
        Persist a full pipeline summary for pattern learning.
        Called after the swarm finishes.
        """
        return await self.write(MemoryWriteInput(
            tier=MemoryTier.LONG_TERM,
            type=MemoryEntryType.PLAN,
            title=f"[PLAN] {task_title}",
            content=summary,
            tags=["plan", "pipeline-summary"],
            metadata={"task_title": task_title},
        ))

    # ── Search ────────────────────────────────────────────────────────────

    async def search(self, query: MemoryQuery) -> MemoryResult:
        """
        Search across both memory tiers, de-duplicate, return ranked results.

        Short-term is searched first (fastest), then long-term.
        The shared keyword scorer in search.py ranks by relevance + recency.
        """
        entries: list[MemoryEntry] = []
        seen: set[str] = set()

        # Short-term first (always available, no I/O)
        if query.tier in (None, MemoryTier.SHORT_TERM):
            for e in await self._short_term.search(query):
                if e.id not in seen:
                    entries.append(e)
                    seen.add(e.id)

        # Long-term next (disk I/O, but has history beyond current session)
        if query.tier in (None, MemoryTier.LONG_TERM) and self._long_term:
            for e in await self._long_term.search(query):
                if e.id not in seen:
                    entries.append(e)
                    seen.add(e.id)

        entries = entries[: query.limit]
        return MemoryResult(
            entries=entries,
            query=query,
            total_found=len(entries),
        )

    async def get(self, entry_id: str) -> MemoryEntry | None:
        """Retrieve a specific entry by ID."""
        entry = await self._short_term.get(entry_id)
        if entry:
            return entry
        if self._long_term:
            return await self._long_term.get(entry_id)
        return None

    def stats(self) -> dict:
        """For health-check and diagnostics."""
        return {
            "short_term_entries": self._short_term.count(),
            "long_term_entries":  (
                self._long_term.entry_count() if self._long_term else 0
            ),
            "backend": "file" if self._long_term else "none",
        }
