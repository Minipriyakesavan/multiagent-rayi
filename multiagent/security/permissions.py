"""
security/permissions.py — role-based access control for MCP tools.

Three roles with increasing trust levels:
  readonly  → can see and query, but not run agents or modify memory
  user      → can run the swarm and query memory, but not write notes
  admin     → unrestricted access to all tools including plugin tools

The permission matrix is explicit: every tool must be in the allowed set
for a role to use it. Unknown tools are DENIED by default.

Adding a new role or tool permission requires only this file — the MCP
server reads _PERMISSIONS at dispatch time without caching.
"""

from __future__ import annotations

import logging
from enum import Enum

log = logging.getLogger(__name__)


class Role(str, Enum):
    ADMIN    = "admin"
    USER     = "user"
    READONLY = "readonly"


# Explicit allowlist per role.
# A tool NOT listed here is denied for that role.
_PERMISSIONS: dict[str, frozenset[str]] = {
    Role.READONLY: frozenset({
        "init",
        "plan",
        "search-memory",
        "health-check",
    }),
    Role.USER: frozenset({
        "init",
        "plan",
        "run-swarm",
        "spawn-agent",
        "assign-task",
        "search-memory",
        "health-check",
        # save-memory is NOT in user role — users read but don't write notes
    }),
    Role.ADMIN: frozenset({
        "init",
        "plan",
        "run-swarm",
        "spawn-agent",
        "assign-task",
        "save-memory",
        "search-memory",
        "health-check",
        # Plugin tools are always admin-only unless explicitly opened
        # (checked dynamically in PermissionChecker.can_call)
    }),
}


class PermissionChecker:
    """
    Checks whether a role can call a specific tool.

    Usage:
        checker = PermissionChecker()

        if not checker.can_call(role="user", tool="save-memory"):
            return json.dumps({"error": "Permission denied"})
    """

    def can_call(self, role: str, tool_name: str) -> bool:
        """
        Return True if the role is permitted to call the tool.

        Admin role can call any tool (including plugin-registered tools).
        Other roles are checked against the explicit allowlist.
        """
        if role == Role.ADMIN.value:
            return True   # admin is unrestricted

        allowed = _PERMISSIONS.get(role, frozenset())
        permitted = tool_name in allowed

        if not permitted:
            log.warning(
                "Permission denied: role=%r  tool=%r", role, tool_name
            )
        return permitted

    def allowed_tools(self, role: str) -> list[str]:
        """Return all tool names this role can call."""
        if role == Role.ADMIN.value:
            return list(_PERMISSIONS[Role.ADMIN.value])
        return sorted(_PERMISSIONS.get(role, frozenset()))
