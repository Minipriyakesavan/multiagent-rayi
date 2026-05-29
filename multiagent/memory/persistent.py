"""
memory/persistent.py — file-backed JSON storage for long-term memory.

Layout on disk:
  {MEMORY_PATH}/
    index.json         — lightweight metadata for all entries (fast filtering)
    {entry-id}.json    — full entry data per entry (loaded on demand)

Two-phase search:
  1. Filter the index.json (no file reads beyond the index).
     The index holds: id, title, type, tier, tags, created_at.
  2. Load the full entry JSON only for candidates that passed the filter.
  3. Re-rank with the full content using the shared keyword scorer.

This keeps search fast even with thousands of stored entries:
  - Step 1 reads one file (the index).
  - Step 2 reads only the N most relevant files.

Why JSON files instead of a database?
  - Zero setup: no SQLite, no Postgres, no migration scripts.
  - Human-readable: you can open any .json file to inspect a memory entry.
  - Easy backup: just copy the directory.
  - In Phase 9, the backend can be swapped to a vector database with
    zero changes to MemoryManager or any caller.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path

import aiofiles

from multiagent.types import MemoryEntry, MemoryQuery

from .search import filter_and_rank

log = logging.getLogger(__name__)


class PersistentMemory:

    def __init__(self, path: str) -> None:
        self._base = Path(path)
        self._base.mkdir(parents=True, exist_ok=True)
        self._index_path = self._base / "index.json"
        self._index: dict[str, dict] = self._load_index()
        log.info("PersistentMemory ready: path=%s  entries=%d", path, len(self._index))

    # ── Index helpers ─────────────────────────────────────────────────────

    def _load_index(self) -> dict[str, dict]:
        if self._index_path.exists():
            try:
                return json.loads(self._index_path.read_text(encoding="utf-8"))
            except Exception as exc:
                log.warning("Memory index load failed: %s", exc)
        return {}

    async def _save_index(self) -> None:
        async with aiofiles.open(self._index_path, "w", encoding="utf-8") as f:
            await f.write(json.dumps(self._index, indent=2, default=str))

    # ── Write ─────────────────────────────────────────────────────────────

    async def write(self, entry: MemoryEntry) -> None:
        # Persist full entry to its own JSON file
        entry_path = self._base / f"{entry.id}.json"
        async with aiofiles.open(entry_path, "w", encoding="utf-8") as f:
            await f.write(entry.model_dump_json())

        # Update the lightweight index (no full content stored here)
        self._index[entry.id] = {
            "id": entry.id,
            "title": entry.title,
            "type": entry.type.value,
            "tier": entry.tier.value,
            "tags": entry.tags,
            "created_at": entry.created_at.isoformat(),
        }
        await self._save_index()
        log.debug("PersistentMemory: wrote id=%s title=%r", entry.id[:8], entry.title)

    # ── Read ──────────────────────────────────────────────────────────────

    async def get(self, entry_id: str) -> MemoryEntry | None:
        path = self._base / f"{entry_id}.json"
        if not path.exists():
            return None
        try:
            async with aiofiles.open(path, encoding="utf-8") as f:
                data = await f.read()
            entry = MemoryEntry.model_validate_json(data)
            entry.last_accessed_at = datetime.utcnow()
            return entry
        except Exception as exc:
            log.warning("Could not load entry %s: %s", entry_id, exc)
            return None

    async def search(self, query: MemoryQuery) -> list[MemoryEntry]:
        # Phase 1: fast filter against the in-memory index
        candidate_ids = self._filter_index(query)

        # Phase 2: load full entries for candidates
        entries: list[MemoryEntry] = []
        for entry_id in candidate_ids:
            entry = await self.get(entry_id)
            if entry:
                entries.append(entry)

        # Phase 3: full-content re-ranking
        return filter_and_rank(entries, query)

    def _filter_index(self, query: MemoryQuery) -> list[str]:
        """Fast keyword filter against the index (no disk I/O)."""
        words = {w.lower() for w in query.text.split() if len(w) > 2}
        candidates: list[tuple[int, str]] = []

        for entry_id, meta in self._index.items():
            if query.type and meta.get("type") != query.type.value:
                continue
            if query.tier and meta.get("tier") != query.tier.value:
                continue
            if query.tags and not any(t in meta.get("tags", []) for t in query.tags):
                continue

            score = 0
            title_lower = meta.get("title", "").lower()
            for word in words:
                if word in title_lower:
                    score += 3
                if any(word in tag.lower() for tag in meta.get("tags", [])):
                    score += 2
            candidates.append((score, entry_id))

        candidates.sort(key=lambda x: x[0], reverse=True)
        # Load extra so the full-text re-rank has enough to work with
        return [eid for _, eid in candidates[: query.limit * 3]]

    def entry_count(self) -> int:
        return len(self._index)
