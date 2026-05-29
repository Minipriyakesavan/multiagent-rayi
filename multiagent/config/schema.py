"""
config/schema.py — application configuration.

Providers: Anthropic only.
  The Anthropic adapter is pointed at MiniMax's Anthropic-compatible proxy
  (ANTHROPIC_BASE_URL=https://api.minimax.io/anthropic) so it works with
  MiniMax-M2.7 without any code changes.

  When you add a new provider later, add a new Settings block here and
  a new provider adapter in providers/. The orchestrator and agents
  never need to change — they talk to IProvider, not to Anthropic directly.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class AnthropicSettings(BaseSettings):
    """
    Reads from env vars with ANTHROPIC_ prefix.
    All fields are optional so the system starts even without a key
    (health-check will report the provider as down, not crash at boot).
    """
    model_config = SettingsConfigDict(env_prefix="ANTHROPIC_")

    api_key: str | None = Field(default=None)

    # Overridable base URL — points at MiniMax proxy in production.
    # Set ANTHROPIC_BASE_URL= to use the real Anthropic API.
    base_url: str | None = None              # reads ANTHROPIC_BASE_URL

    # Model to use for all agents unless overridden per-agent.
    default_model: str = "MiniMax-M2.7"     # reads ANTHROPIC_DEFAULT_MODEL

    # Generation defaults — can be tuned per-run via CompletionOptions.
    default_temperature: float = 0.7
    default_max_tokens: int = 4096
    timeout_seconds: int = 120               # reads ANTHROPIC_TIMEOUT_SECONDS


def _default_memory_path() -> str:
    """Use user data dir when no MEMORY_PATH env var is set."""
    try:
        from .paths import user_memory_path
        return str(user_memory_path())
    except Exception:
        return "./data/memory"


def _default_plugin_dir() -> str:
    """Use user plugins dir when no PLUGIN_DIR env var is set."""
    try:
        from .paths import user_plugins_path
        return str(user_plugins_path())
    except Exception:
        return "./plugins"


class MemorySettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MEMORY_")

    backend: Literal["file", "sqlite", "none"] = "file"
    # Default: user data dir (works after global pip install)
    # Override: set MEMORY_PATH=./data/memory for local dev
    path: str = Field(default_factory=_default_memory_path)


class McpSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MCP_")

    port: int = Field(default=3100, ge=1024, le=65535)
    host: str = "localhost"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    anthropic: AnthropicSettings = Field(default_factory=AnthropicSettings)
    default_provider: str = "anthropic"

    swarm_concurrency: int = Field(default=4, ge=1, le=32)
    memory: MemorySettings = Field(default_factory=MemorySettings)
    mcp: McpSettings = Field(default_factory=McpSettings)
    log_level: Literal["debug", "info", "warning", "error"] = "info"

    # Phase 8: directory watched for file.changed events (empty = disabled)
    watch_dir: str = ""                          # reads WATCH_DIR

    # Phase 9: directory scanned for plugins — defaults to user data dir
    plugin_dir: str = Field(default_factory=_default_plugin_dir)  # reads PLUGIN_DIR

    # Phase 10: comma-separated API keys, e.g. "admin:key1,user:key2"
    # Leave empty to disable auth (default for local use with Claude Desktop)
    api_keys: str = ""                           # reads MULTIAGENT_API_KEYS (via env directly)

    @field_validator("swarm_concurrency", mode="before")
    @classmethod
    def coerce_int(cls, v: object) -> int:
        return int(v) if isinstance(v, str) else v  # type: ignore[return-value]
