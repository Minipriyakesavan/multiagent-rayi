"""
config/loader.py — singleton settings accessor.

.env file lookup order (first file found wins):
  1.  .env in the current working directory   (development / project mode)
  2.  <user_data_dir>/.env                    (global pip-install mode)

override=False rule:
  Environment variables already set by the CALLING PROCESS take precedence
  over anything in .env files.

  Why this matters for Claude Code:
    When Claude Code adds multiagent-rayi as an MCP server, it injects
    ANTHROPIC_API_KEY, ANTHROPIC_BASE_URL etc. into the subprocess environment.
    With override=False those injected values are kept — our .env only fills
    in variables that are NOT already set.

  Why this also works standalone (terminal / Claude Desktop):
    A fresh shell has no ANTHROPIC_* vars set, so our .env provides them all.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

from .schema import Settings

_settings: Settings | None = None


def _find_env_file() -> Path | None:
    """Return the first .env file found in the lookup chain."""
    # 1. Local .env (developer / project-specific)
    local = Path(".env")
    if local.exists():
        return local

    # 2. User data dir .env (pip-installed, global use)
    from .paths import user_env_path
    user_env = user_env_path()
    if user_env.exists():
        return user_env

    return None


def get_settings() -> Settings:
    """Return application settings, building them on first call."""
    global _settings
    if _settings is None:
        env_file = _find_env_file()
        if env_file:
            # override=True: our .env file always wins.
            #
            # Why not override=False?
            #   This machine (and most developer machines) have ANTHROPIC_API_KEY
            #   set globally (e.g. for Claude Desktop / other tools). That key is
            #   typically a real Anthropic key, NOT the MiniMax proxy key in our .env.
            #   With override=False, the wrong key wins → 401 errors.
            #
            # Is Claude Code safe?
            #   Claude Code's .mcp.json (without explicit env block) does NOT inject
            #   env vars. The subprocess inherits whatever is in the shell. Our .env
            #   wins → correct MiniMax key is used.
            #   If you add an "env" block to .mcp.json, those values also get
            #   overridden by our .env — but since setup wizard writes the same
            #   values to both places, there is no practical conflict.
            load_dotenv(env_file, override=True)
        _settings = Settings()
    return _settings


def _clear_settings_cache() -> None:
    """For tests only — reset the singleton so tests can inject env vars."""
    global _settings
    _settings = None
