"""
providers/registry.py — builds and holds the provider instance(s).

Phase 4: single-provider edition.
Only AnthropicProvider is registered. The registry still exposes the
same .get() API so if a second provider is added later (just add an
adapter file + a block in _build_all), the rest of the system needs
zero changes.

Why keep a registry at all when there's only one provider?
  - The registry owns the httpx.AsyncClient lifecycle (connection pooling).
  - It provides a single .close_all() to cleanly shut down connections.
  - Adding provider #2 is one block of code here — nothing else changes.
"""

from __future__ import annotations

import logging

from multiagent.config.schema import Settings
from multiagent.types import IProvider

from .anthropic import build_anthropic_provider

log = logging.getLogger(__name__)


class ProviderRegistry:
    """
    Owns all provider instances. Hand it to build_agent_registry().

    Usage:
        registry = ProviderRegistry(settings)
        provider = registry.get()          # returns the default (Anthropic)
        provider = registry.get("anthropic") # explicit name also works
    """

    def __init__(self, settings: Settings) -> None:
        self._providers: dict[str, IProvider] = {}
        self._default = settings.default_provider
        self._build_all(settings)

    def _build_all(self, settings: Settings) -> None:
        """Instantiate all configured providers at startup."""

        cfg = settings.anthropic
        if not cfg.api_key:
            log.warning(
                "ANTHROPIC_API_KEY is not set. "
                "Agents will fail until a key is added to .env."
            )
            return

        provider = build_anthropic_provider(
            api_key=cfg.api_key,
            model=cfg.default_model,
            base_url=cfg.base_url,
            temperature=cfg.default_temperature,
            max_tokens=cfg.default_max_tokens,
            timeout=cfg.timeout_seconds,
        )
        self._providers["anthropic"] = provider

        log.info(
            "Provider ready: anthropic  model=%s  base=%s",
            cfg.default_model,
            cfg.base_url or "https://api.anthropic.com",
        )

        # Adding a second provider later looks like this:
        # if settings.openai.api_key:
        #     self._providers["openai"] = build_openai_provider(settings.openai)

    def get(self, name: str | None = None) -> IProvider:
        """
        Return a provider by name, or the default if name is None.
        Raises KeyError with a helpful message if not configured.
        """
        target = name or self._default
        if target not in self._providers:
            if self._providers:
                fallback = next(iter(self._providers))
                log.warning("Provider '%s' not found — using '%s'", target, fallback)
                return self._providers[fallback]
            raise KeyError(
                "No providers are configured. "
                "Add ANTHROPIC_API_KEY to your .env file and restart."
            )
        return self._providers[target]

    def available(self) -> list[str]:
        """Names of all registered providers."""
        return list(self._providers.keys())

    async def ping_all(self) -> dict[str, bool]:
        """Health-check every provider. Returns {name: is_alive}."""
        results: dict[str, bool] = {}
        for name, provider in self._providers.items():
            results[name] = await provider.ping()
        return results

    async def close_all(self) -> None:
        """Release all HTTP connection pools. Call on shutdown."""
        for name, provider in self._providers.items():
            if hasattr(provider, "close"):
                await provider.close()  # type: ignore[attr-defined]
                log.debug("Provider closed: %s", name)
