"""
hooks/events.py — typed event bus for the orchestration system.

The EventBus is a lightweight pub/sub system:
  bus.on("task.completed", my_handler)   — subscribe
  await bus.emit("task.completed", {...}) — publish

All handlers for an event run concurrently via asyncio.gather().
Exceptions in handlers are caught and logged — a failing hook never
crashes the main execution path.

Event naming convention:
  <noun>.<past-tense-verb>
  Examples: task.created, task.completed, agent.started, agent.completed,
            memory.written, file.changed

Why an event bus instead of direct function calls?
  - The Orchestrator doesn't need to know what hooks are registered.
  - Adding a new hook = register a handler, zero core code changes.
  - In Phase 9, plugins register their own handlers the same way.
  - Handlers run concurrently: logging, notifications, and triggers
    all fire in parallel without blocking each other.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any, Awaitable, Callable

log = logging.getLogger(__name__)

# Type for event handler functions.
# Handler receives a payload dict and returns nothing.
EventHandler = Callable[[dict[str, Any]], Awaitable[None]]

# Typed event payload — a simple dict with a guaranteed "type" key.
EventPayload = dict[str, Any]


class EventBus:
    """
    Async pub/sub event bus.

    Usage:
        bus = EventBus()

        # Subscribe
        async def my_handler(payload: dict) -> None:
            print(payload["title"])

        bus.on("task.created", my_handler)

        # Publish
        await bus.emit("task.created", {"title": "Build auth module"})
    """

    def __init__(self) -> None:
        # Maps event type string → list of async handlers
        self._handlers: dict[str, list[EventHandler]] = {}

    def on(self, event_type: str, handler: EventHandler) -> None:
        """
        Register a handler for the given event type.
        A single event type can have many handlers — all fire concurrently.
        """
        self._handlers.setdefault(event_type, []).append(handler)
        log.debug("EventBus: registered handler for '%s'", event_type)

    def off(self, event_type: str, handler: EventHandler) -> None:
        """Deregister a specific handler."""
        handlers = self._handlers.get(event_type, [])
        if handler in handlers:
            handlers.remove(handler)

    async def emit(self, event_type: str, payload: EventPayload | None = None) -> None:
        """
        Publish an event.  All registered handlers run concurrently.
        Handler exceptions are caught and logged — they never propagate.

        A "type" and "timestamp" key are automatically injected into payload.
        """
        full_payload: EventPayload = {
            "type": event_type,
            "timestamp": datetime.utcnow().isoformat(),
            **(payload or {}),
        }

        handlers = self._handlers.get(event_type, [])
        if not handlers:
            return

        log.debug("EventBus: emit '%s'  handlers=%d", event_type, len(handlers))

        results = await asyncio.gather(
            *[h(full_payload) for h in handlers],
            return_exceptions=True,
        )

        for i, result in enumerate(results):
            if isinstance(result, Exception):
                log.warning(
                    "EventBus: handler %d for '%s' raised: %s: %s",
                    i, event_type, type(result).__name__, result,
                )

    def registered_events(self) -> list[str]:
        """Return all event types that have at least one handler."""
        return [k for k, v in self._handlers.items() if v]

    def handler_count(self, event_type: str) -> int:
        return len(self._handlers.get(event_type, []))
