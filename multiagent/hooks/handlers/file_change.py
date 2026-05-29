"""
hooks/handlers/file_change.py — file system watcher that emits file.changed events.

The watcher polls a directory at a configurable interval.
When any file's modification time changes, it emits a file.changed event
on the EventBus. You can hook agent workflows to these events — for example,
automatically run a "tester" agent when a Python file changes.

Why polling instead of OS file events (watchdog/inotify)?
  - Zero extra dependencies — polling works on Windows, Linux, and macOS.
  - For development use cases, 2-second polling is accurate enough.
  - OS-native file watching (watchdog) can be added as a plugin in Phase 9.

Event payload keys:
    type        str     "file.changed"
    timestamp   str     ISO timestamp
    path        str     absolute path of the changed file
    extension   str     file extension, e.g. ".py"
    directory   str     parent directory
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

log = logging.getLogger(__name__)


class FileWatcher:
    """
    Watches a directory for file changes and emits 'file.changed' events.

    Usage:
        watcher = FileWatcher(bus, watch_dir="./src", interval=2.0)
        asyncio.create_task(watcher.run())   # runs indefinitely in background
    """

    def __init__(
        self,
        bus,                            # EventBus
        watch_dir: str = ".",
        extensions: list[str] | None = None,   # None = watch everything
        interval: float = 2.0,          # seconds between polls
    ) -> None:
        self._bus = bus
        self._watch_dir = Path(watch_dir).resolve()
        self._extensions = {e if e.startswith(".") else f".{e}" for e in (extensions or [])}
        self._interval = interval
        self._last_seen: dict[str, float] = {}
        self._running = False

    async def run(self) -> None:
        """
        Poll loop — runs forever until stop() is called.
        Designed to run as an asyncio background task:
            task = asyncio.create_task(watcher.run())
            ...
            task.cancel()
        """
        self._running = True
        log.info(
            "FileWatcher: watching %s  ext=%s  interval=%.1fs",
            self._watch_dir,
            self._extensions or "all",
            self._interval,
        )

        # Initial scan — don't fire events for files that already exist.
        self._snapshot()

        while self._running:
            await asyncio.sleep(self._interval)
            await self._check()

    def stop(self) -> None:
        self._running = False

    def _snapshot(self) -> None:
        """Record the current state of all watched files (no events)."""
        for path in self._iter_files():
            self._last_seen[str(path)] = path.stat().st_mtime

    async def _check(self) -> None:
        """Compare current mtimes against snapshot; emit events for changes."""
        for path in self._iter_files():
            key = str(path)
            mtime = path.stat().st_mtime
            if key not in self._last_seen:
                # New file
                self._last_seen[key] = mtime
                await self._bus.emit("file.changed", {
                    "path": key,
                    "extension": path.suffix,
                    "directory": str(path.parent),
                    "change": "created",
                })
            elif self._last_seen[key] != mtime:
                # Modified file
                self._last_seen[key] = mtime
                await self._bus.emit("file.changed", {
                    "path": key,
                    "extension": path.suffix,
                    "directory": str(path.parent),
                    "change": "modified",
                })

    def _iter_files(self):
        """Yield all watched files in the directory."""
        if not self._watch_dir.exists():
            return
        for path in self._watch_dir.rglob("*"):
            if not path.is_file():
                continue
            if self._extensions and path.suffix not in self._extensions:
                continue
            # Skip hidden files and __pycache__
            if any(part.startswith(".") or part == "__pycache__" for part in path.parts):
                continue
            yield path


async def on_file_changed(payload: dict) -> None:
    """
    Default file.changed handler: log the event.
    Replace with your own logic — e.g. auto-run the tester agent
    when a .py file is modified.
    """
    log.info(
        "[Hook:file.changed] [%s] %s",
        payload.get("change", "?"),
        payload.get("path", "?"),
    )
