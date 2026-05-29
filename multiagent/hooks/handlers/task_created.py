"""
hooks/handlers/task_created.py — built-in handler for the task.created event.

Fires every time a new task is received by the intake module.
Use this as a template for custom pre-processing hooks.

Event payload keys:
    type        str         "task.created"
    timestamp   str         ISO timestamp
    task_id     str         UUID of the new task
    title       str         task title
    priority    str         "low" | "normal" | "high" | "critical"
"""

from __future__ import annotations

import logging

log = logging.getLogger(__name__)


async def on_task_created(payload: dict) -> None:
    """
    Default handler: log every incoming task.
    Replace or extend this to add Slack notifications, database inserts,
    rate-limiting checks, or any other pre-processing.
    """
    log.info(
        "[Hook:task.created] id=%s  title=%r  priority=%s",
        payload.get("task_id", "?")[:8],
        payload.get("title", ""),
        payload.get("priority", "?"),
    )
