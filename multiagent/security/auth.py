"""
security/auth.py — API key authentication for the orchestration system.

Authentication is OPTIONAL and disabled by default.
It is enabled when MULTIAGENT_API_KEYS is set in .env.

Key format in .env:
    # With role prefix (recommended):
    MULTIAGENT_API_KEYS=admin:key-abc123,user:key-xyz456,readonly:key-qrs789

    # Without role prefix (all keys get admin role):
    MULTIAGENT_API_KEYS=key-abc123,key-xyz456

Roles: admin | user | readonly
  - admin    → all 8 MCP tools + plugin tools
  - user     → run tools (run-swarm, spawn-agent) but not save-memory
  - readonly → only plan, search-memory, health-check, init

Why auth is disabled by default:
  The primary transport is stdio (Claude Desktop). The MCP process is
  launched as a trusted subprocess — the client already controls it at
  the OS level. Auth adds no security value here.

  Auth matters when the server is exposed over HTTP to multiple clients.
  In that case, set MULTIAGENT_API_KEYS and each client sends their key
  as a standard Authorization header or as _auth_key in the tool args.
"""

from __future__ import annotations

import logging
import os

from .permissions import Role

log = logging.getLogger(__name__)


class AuthManager:
    """
    Validates API keys and maps them to roles.

    Usage:
        auth = AuthManager.from_env()

        if auth.is_enabled():
            role = auth.validate("my-api-key")
            if role is None:
                raise Unauthorized()
            print(role)  # "admin"
        else:
            # Auth disabled — all callers get admin
            role = "admin"
    """

    def __init__(self, key_roles: dict[str, str]) -> None:
        # Maps raw key → role string.  Empty dict = auth disabled.
        self._key_roles = key_roles
        if key_roles:
            log.info("AuthManager: enabled — %d key(s) configured", len(key_roles))
        else:
            log.info("AuthManager: disabled (set MULTIAGENT_API_KEYS to enable)")

    @classmethod
    def from_env(cls) -> AuthManager:
        """
        Build AuthManager from the MULTIAGENT_API_KEYS environment variable.
        Returns an instance with an empty key map (auth disabled) if not set.
        """
        raw = os.environ.get("MULTIAGENT_API_KEYS", "").strip()
        if not raw:
            return cls({})

        key_roles: dict[str, str] = {}
        for token in raw.split(","):
            token = token.strip()
            if not token:
                continue
            if ":" in token:
                role_str, key = token.split(":", 1)
                role_str = role_str.strip().lower()
                key = key.strip()
                # Validate role
                valid_roles = {r.value for r in Role}
                if role_str not in valid_roles:
                    log.warning("Unknown role '%s' in MULTIAGENT_API_KEYS — defaulting to 'user'", role_str)
                    role_str = Role.USER.value
            else:
                key = token
                role_str = Role.ADMIN.value  # plain key → admin

            if key:
                key_roles[key] = role_str

        return cls(key_roles)

    def is_enabled(self) -> bool:
        """True when at least one API key is configured."""
        return bool(self._key_roles)

    def validate(self, api_key: str) -> str | None:
        """
        Validate an API key.

        Returns:
            Role string ("admin" | "user" | "readonly") if key is valid.
            None if the key is invalid or auth is disabled.
        """
        if not self.is_enabled():
            return Role.ADMIN.value   # auth disabled → everyone is admin

        role = self._key_roles.get(api_key)
        if role is None:
            log.warning("AuthManager: invalid API key rejected")
        return role
