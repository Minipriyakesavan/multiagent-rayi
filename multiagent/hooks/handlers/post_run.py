"""
hooks/handlers/post_run.py — built-in handler for the task.completed event.

Fires after every full swarm (or single-agent) run completes.
Receives the MergedResult so handlers can inspect agent outputs,
token counts, and success status.

Event payload keys:
    type            str             "task.completed"
    timestamp       str             ISO timestamp
    task_id         str             UUID of the completed task
    task_title      str             task title
    success         bool            True if all agents succeeded
    total_tokens    int             total API tokens consumed
    agent_count     int             number of agents that ran
    total_duration_ms int           wall-clock time in milliseconds
    merged_result   MergedResult    full result object (for advanced handlers)

Example use cases:
    - Write a cost report to a CSV file
    - Send a Slack/email notification
    - Trigger a follow-up task automatically
    - Update a dashboard / metrics system
"""

from __future__ import annotations

import logging

log = logging.getLogger(__name__)


async def on_task_completed(payload: dict) -> None:
    """Default handler: log a one-line completion summary."""
    success = payload.get("success", False)
    flag = "SUCCESS" if success else "FAILED"
    log.info(
        "[Hook:task.completed] [%s] title=%r  agents=%d  tokens=%d  %dms",
        flag,
        payload.get("task_title", ""),
        payload.get("agent_count", 0),
        payload.get("total_tokens", 0),
        payload.get("total_duration_ms", 0),
    )
