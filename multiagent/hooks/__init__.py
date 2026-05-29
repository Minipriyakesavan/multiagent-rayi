"""
hooks/ — event-driven automation layer.

Public exports:
    from multiagent.hooks import EventBus, HookRegistry
"""

from .events import EventBus, EventPayload
from .registry import HookRegistry

__all__ = ["EventBus", "EventPayload", "HookRegistry"]
