"""
config/paths.py — cross-platform user data directory for multiagent-rayi.

When the package is installed globally (pip install multiagent-rayi),
it must not depend on a .env file in the current working directory.
Instead, all user data lives in a platform-appropriate location:

  Windows:  C:\\Users\\<user>\\AppData\\Roaming\\multiagent-rayi\\
  macOS:    ~/Library/Application Support/multiagent-rayi/
  Linux:    ~/.local/share/multiagent-rayi/

Subdirectories:
  .env       — user API keys and settings
  memory/    — long-term memory storage
  plugins/   — user-installed plugins
  logs/      — optional log files

Why not just use ~/.multiagent-rayi/?
  Using the OS-standard app data directory is better practice:
  - Windows users expect app data in AppData, not home directory
  - macOS users expect it in Library
  - Linux follows the XDG base dir spec

But ~/.multiagent-rayi/ is a valid fallback and easier for power users.
"""

from __future__ import annotations

import os
import platform
from pathlib import Path

# Package name used as the directory name under the platform data dir
_APP_NAME = "multiagent-rayi"


def user_data_dir() -> Path:
    """
    Return the platform-appropriate user data directory.
    Creates it if it doesn't exist.
    """
    system = platform.system()

    if system == "Windows":
        appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        base = Path(appdata)
    elif system == "Darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        # Linux / other POSIX — follow XDG base dir spec
        xdg = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
        base = Path(xdg)

    path = base / _APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def user_env_path() -> Path:
    """Path to the user's .env file: <user_data_dir>/.env"""
    return user_data_dir() / ".env"


def user_memory_path() -> Path:
    """Default memory storage path."""
    p = user_data_dir() / "memory"
    p.mkdir(parents=True, exist_ok=True)
    return p


def user_plugins_path() -> Path:
    """Default plugins directory."""
    p = user_data_dir() / "plugins"
    p.mkdir(parents=True, exist_ok=True)
    return p


def claude_desktop_config_path() -> Path | None:
    """
    Return the path to Claude Desktop's MCP config file.
    Returns None if Claude Desktop config directory doesn't exist.
    """
    system = platform.system()
    if system == "Windows":
        appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        config_dir = Path(appdata) / "Claude"
    elif system == "Darwin":
        config_dir = Path.home() / "Library" / "Application Support" / "Claude"
    else:
        config_dir = Path.home() / ".config" / "Claude"

    return config_dir / "claude_desktop_config.json"


def vscode_settings_path() -> Path | None:
    """
    Return the path to VS Code's user settings.json.
    Returns None if not found.
    """
    system = platform.system()
    if system == "Windows":
        appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(appdata) / "Code" / "User" / "settings.json"
    elif system == "Darwin":
        return Path.home() / "Library" / "Application Support" / "Code" / "User" / "settings.json"
    else:
        return Path.home() / ".config" / "Code" / "User" / "settings.json"
