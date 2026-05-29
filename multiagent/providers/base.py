"""
providers/base.py — BaseProvider with retry logic and typed exceptions.

Phase 4 adds three important production features on top of Phase 3's
simple try/except:

1. Typed exceptions
   Instead of catching a generic Exception and returning finish_reason="error",
   we now raise specific exception types so callers can respond intelligently:
     - ProviderAuthError      → bad API key; no point retrying
     - ProviderRateLimitError → too many requests; wait, then retry
     - ProviderServerError    → 5xx from the API; retry with backoff
     - ProviderTimeoutError   → request timed out; retry
     - ProviderError          → base class for all of the above

2. Retry with exponential backoff
   For transient failures (rate limits, server errors, timeouts) the
   provider retries automatically up to MAX_RETRIES times, waiting
   exponentially longer between each attempt.
   This makes the system resilient to brief API hiccups without any
   change required in the agents or orchestrator.

3. Retry-after header awareness
   When Anthropic/MiniMax returns 429 with a Retry-After header, we
   wait exactly as long as the API asks instead of guessing.

Architecture note: BaseProvider.complete() is the ONLY entry point for
all provider calls. It owns the retry loop. Subclasses implement
_do_complete() — just the raw HTTP call, no retry logic.
"""

from __future__ import annotations

import asyncio
import logging
import time
from abc import ABC, abstractmethod

from multiagent.types import CompletionOptions, CompletionResponse, Message, ProviderConfig

log = logging.getLogger(__name__)

# ── Retry configuration ────────────────────────────────────────────────────
MAX_RETRIES = 3           # maximum number of retry attempts after the first try
BASE_BACKOFF = 1.0        # seconds — doubles each retry: 1s, 2s, 4s
MAX_BACKOFF = 60.0        # cap so we never wait more than 1 minute


# ── Typed exceptions ───────────────────────────────────────────────────────

class ProviderError(Exception):
    """Base class for all provider-related errors."""
    def __init__(self, message: str, provider: str = "") -> None:
        self.provider = provider
        super().__init__(message)


class ProviderAuthError(ProviderError):
    """
    API key is missing, invalid, or expired.
    Never retried — fix the key first.
    """


class ProviderRateLimitError(ProviderError):
    """
    Too many requests — the API rate limit was hit.
    Always retried after waiting for retry_after seconds.
    """
    def __init__(self, retry_after: float = 10.0, provider: str = "") -> None:
        self.retry_after = retry_after
        super().__init__(
            f"Rate limit exceeded. Retry after {retry_after:.0f}s.",
            provider=provider,
        )


class ProviderServerError(ProviderError):
    """
    The provider API returned a 5xx status code.
    Retried with exponential backoff.
    """
    def __init__(self, status_code: int, detail: str = "", provider: str = "") -> None:
        self.status_code = status_code
        super().__init__(f"Server error {status_code}: {detail}", provider=provider)


class ProviderTimeoutError(ProviderError):
    """
    The HTTP request timed out before the provider responded.
    Retried with exponential backoff.
    """


# ── Base class ─────────────────────────────────────────────────────────────

class BaseProvider(ABC):
    """
    Shared foundation for all AI provider adapters.

    Subclasses must implement:
      _do_complete()  — the raw HTTP call; raises typed ProviderError on failure
      ping()          — returns True if the API is reachable

    Subclasses get for free:
      complete()      — retry loop + timing + safe error result on exhaustion
    """

    def __init__(self, config: ProviderConfig) -> None:
        self.config = config

    # ── Public interface ─────────────────────────────────────────────────

    async def complete(
        self,
        messages: list[Message],
        options: CompletionOptions | None = None,
    ) -> CompletionResponse:
        """
        Call the provider with automatic retry on transient failures.

        Returns a CompletionResponse always — never raises.
        On permanent failure (exhausted retries or auth error), the response
        has finish_reason="error" and content="".
        """
        opts = options or CompletionOptions()
        last_error: Exception | None = None

        for attempt in range(MAX_RETRIES + 1):
            start = time.monotonic()
            try:
                response = await self._do_complete(messages, opts)
                response.duration_ms = int((time.monotonic() - start) * 1000)
                if attempt > 0:
                    log.info(
                        "[%s] Succeeded on attempt %d/%d",
                        self.config.provider, attempt + 1, MAX_RETRIES + 1,
                    )
                return response

            except ProviderAuthError as exc:
                # Auth errors are permanent — no point retrying.
                log.error("[%s] Auth error: %s", self.config.provider, exc)
                return self._error_response(str(exc))

            except ProviderRateLimitError as exc:
                # Respect the Retry-After value the API gave us.
                wait = min(exc.retry_after, MAX_BACKOFF)
                log.warning(
                    "[%s] Rate limit hit (attempt %d/%d) — waiting %.0fs",
                    self.config.provider, attempt + 1, MAX_RETRIES + 1, wait,
                )
                last_error = exc
                if attempt < MAX_RETRIES:
                    await asyncio.sleep(wait)

            except (ProviderServerError, ProviderTimeoutError) as exc:
                # Transient failure — exponential backoff.
                wait = min(BASE_BACKOFF * (2 ** attempt), MAX_BACKOFF)
                log.warning(
                    "[%s] Transient error (attempt %d/%d): %s — retrying in %.0fs",
                    self.config.provider, attempt + 1, MAX_RETRIES + 1, exc, wait,
                )
                last_error = exc
                if attempt < MAX_RETRIES:
                    await asyncio.sleep(wait)

            except Exception as exc:
                # Unexpected error — log and give up immediately.
                log.error(
                    "[%s] Unexpected error: %s: %s",
                    self.config.provider, type(exc).__name__, exc,
                )
                return self._error_response(str(exc))

        # All retries exhausted.
        log.error(
            "[%s] All %d attempts failed. Last error: %s",
            self.config.provider, MAX_RETRIES + 1, last_error,
        )
        return self._error_response(str(last_error))

    @abstractmethod
    async def ping(self) -> bool:
        """Return True if the provider API is reachable."""
        ...

    # ── Subclass contract ────────────────────────────────────────────────

    @abstractmethod
    async def _do_complete(
        self,
        messages: list[Message],
        options: CompletionOptions,
    ) -> CompletionResponse:
        """
        Perform the actual API call.

        MUST raise the appropriate ProviderError subclass on failure:
          - ProviderAuthError      for 401/403
          - ProviderRateLimitError for 429
          - ProviderServerError    for 5xx
          - ProviderTimeoutError   for request timeouts

        Do NOT catch exceptions here — let complete() handle retries.
        """
        ...

    # ── Shared helpers ───────────────────────────────────────────────────

    def _effective_max_tokens(self, options: CompletionOptions) -> int:
        return options.max_tokens or self.config.max_tokens

    def _effective_temperature(self, options: CompletionOptions) -> float:
        if options.temperature is not None:
            return options.temperature
        return self.config.temperature

    def _error_response(self, detail: str) -> CompletionResponse:
        return CompletionResponse(
            content="",
            model=self.config.model,
            provider=self.config.provider,
            finish_reason="error",
            tokens_used={"prompt": 0, "completion": 0, "total": 0},
            duration_ms=0,
        )
