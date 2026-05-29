"""
orchestrator/intake.py — first gate for all incoming tasks.

Responsibility: receive raw input (a plain dict from CLI, MCP, or API),
validate it, normalize it into a proper Task object, and hand it off.

Why a dedicated intake step?
  - It centralizes all input sanitization in one place.
  - Every other module downstream can trust that it is working with a
    valid Task — they never need to check for missing fields themselves.
  - It assigns the Task ID and timestamps here so the rest of the system
    never worries about ID generation or time zones.

What intake does NOT do:
  - It does not decide how to run the task (that is the Router).
  - It does not call any AI provider.
  - It does not write to memory.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime
from typing import Any

from pydantic import ValidationError

from multiagent.types import Task, TaskPriority, TaskStatus

log = logging.getLogger(__name__)


class IntakeError(Exception):
    """Raised when the raw input cannot be normalized into a valid Task."""


class TaskIntake:
    """
    Receives raw input and returns a validated Task.

    Usage:
        intake = TaskIntake()
        task = await intake.receive({"title": "...", "description": "..."})
    """

    async def receive(self, raw: dict[str, Any]) -> Task:
        """
        Validate and normalize raw input into a Task.

        Args:
            raw: A dict with at minimum {"title": str, "description": str}.
                 All other fields are optional.

        Returns:
            A fully populated Task with id, status, and timestamps set.

        Raises:
            IntakeError: if validation fails.
        """
        log.debug("Intake received raw input: title=%r", raw.get("title"))

        # Normalize priority — accept case variations like "HIGH", "High"
        if "priority" in raw:
            raw["priority"] = str(raw["priority"]).lower()

        # Inject system-managed fields — callers must not set these.
        raw.setdefault("id", str(uuid.uuid4()))
        raw.setdefault("status", TaskStatus.PENDING)
        raw.setdefault("created_at", datetime.utcnow())
        raw.setdefault("updated_at", datetime.utcnow())

        try:
            task = Task(**raw)
        except ValidationError as exc:
            # Convert Pydantic's nested error list into a readable message.
            details = "; ".join(
                f"{'.'.join(str(l) for l in e['loc'])}: {e['msg']}"
                for e in exc.errors()
            )
            raise IntakeError(f"Invalid task input: {details}") from exc

        log.info("Task accepted: id=%s title=%r priority=%s",
                 task.id, task.title, task.priority.value)
        return task

    def _validate_required(self, raw: dict[str, Any]) -> None:
        """Guard: raise early if the two non-negotiable fields are missing."""
        if not raw.get("title", "").strip():
            raise IntakeError("Task 'title' is required and cannot be empty.")
        if not raw.get("description", "").strip():
            raise IntakeError("Task 'description' is required and cannot be empty.")
