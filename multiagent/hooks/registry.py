"""
hooks/registry.py — named hook registry built on top of EventBus.

The HookRegistry adds metadata (name, description, source) to handlers
registered on the EventBus, making them visible to the health-check tool
and inspectable at runtime.

Without the registry:
  bus.on("task.created", some_function)   ← anonymous, no metadata

With the registry:
  registry.register(
      event="task.created",
      name="log-new-tasks",
      handler=some_function,
      description="Logs every incoming task to the console",
  )

Difference from a plain dict of handlers:
  The registry is the single source of truth for "what hooks are active".
  The MCP health-check tool reads registry.list_all() and shows the user
  exactly which hooks are running and what they do.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from .events import EventBus, EventHandler

log = logging.getLogger(__name__)


@dataclass
class HookEntry:
    """Metadata about one registered hook."""
    name: str                   # human-readable slug, e.g. "log-task-created"
    event_type: str             # which event triggers this hook
    description: str            # what the hook does
    source: str = "built-in"    # "built-in" | "plugin:<name>" | "user"
    handler: EventHandler = field(repr=False, default=None)  # type: ignore[assignment]


class HookRegistry:
    """
    Named hook registry backed by an EventBus.

    Usage:
        registry = HookRegistry(bus)

        registry.register(
            event="task.completed",
            name="notify-on-complete",
            handler=my_notify_handler,
            description="Sends a desktop notification when a task finishes",
        )

        # Later — list all hooks:
        hooks = registry.list_all()
    """

    def __init__(self, bus: EventBus) -> None:
        self._bus = bus
        self._hooks: list[HookEntry] = []

    def register(
        self,
        event: str,
        name: str,
        handler: EventHandler,
        description: str = "",
        source: str = "built-in",
    ) -> None:
        """Register a named hook handler on the event bus."""
        self._bus.on(event, handler)
        entry = HookEntry(
            name=name,
            event_type=event,
            description=description,
            source=source,
            handler=handler,
        )
        self._hooks.append(entry)
        log.info("Hook registered: '%s' on event '%s' (%s)", name, event, source)

    def unregister(self, name: str) -> bool:
        """Unregister a hook by name. Returns True if found and removed."""
        for entry in list(self._hooks):
            if entry.name == name:
                self._bus.off(entry.event_type, entry.handler)
                self._hooks.remove(entry)
                log.info("Hook unregistered: '%s'", name)
                return True
        return False

    def list_all(self) -> list[dict[str, str]]:
        """Return all registered hooks as a list of dicts (for display)."""
        return [
            {
                "name": h.name,
                "event": h.event_type,
                "description": h.description,
                "source": h.source,
            }
            for h in self._hooks
        ]

    def list_for_event(self, event_type: str) -> list[HookEntry]:
        return [h for h in self._hooks if h.event_type == event_type]

    def count(self) -> int:
        return len(self._hooks)
