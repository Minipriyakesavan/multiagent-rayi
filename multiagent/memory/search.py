"""
memory/search.py — keyword scoring for memory retrieval.

Shared by both ShortTermMemory and PersistentMemory so scoring
is consistent regardless of which backend is searched.

Phase 6 uses keyword matching.
Phase 9+ can replace this with embedding-based semantic search
without changing any callers — just swap this module's implementation.

Scoring rules (additive):
  +3  per query word found in entry title    (titles are concise summaries)
  +2  per query word found in entry tags     (tags are curated keywords)
  +1  per query word found in entry content  (content is long, lower weight)

Ties are broken by recency: newer entries rank higher.
"""

from __future__ import annotations

from multiagent.types import MemoryEntry, MemoryQuery


def filter_and_rank(
    entries: list[MemoryEntry],
    query: MemoryQuery,
) -> list[MemoryEntry]:
    """
    Filter a list of MemoryEntry objects by the query constraints,
    score them by keyword relevance, and return the top `query.limit` results.

    Args:
        entries: the candidate entries to rank
        query:   the search query with text, optional filters, and limit

    Returns:
        Up to query.limit entries, sorted best-first.
    """
    # Split query into meaningful words (skip stop-words by length filter)
    words = {w.lower() for w in query.text.split() if len(w) > 2}

    scored: list[tuple[int, MemoryEntry]] = []

    for entry in entries:
        # ── Hard filters ─────────────────────────────────────────────────
        if query.type and entry.type != query.type:
            continue
        if query.tier and entry.tier != query.tier:
            continue
        if query.tags and not any(t in entry.tags for t in query.tags):
            continue

        # ── Keyword scoring ───────────────────────────────────────────────
        score = 0
        title_lower   = entry.title.lower()
        content_lower = entry.content.lower()
        tags_lower    = [t.lower() for t in entry.tags]

        for word in words:
            if word in title_lower:
                score += 3
            if any(word in tag for tag in tags_lower):
                score += 2
            if word in content_lower:
                score += 1

        scored.append((score, entry))

    # Sort: score descending, then by recency descending (tiebreaker)
    scored.sort(
        key=lambda x: (x[0], x[1].created_at.timestamp()),
        reverse=True,
    )

    return [entry for _, entry in scored[: query.limit]]
