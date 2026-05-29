"""
providers/anthropic.py — Anthropic Messages API adapter (Phase 4 hardened).

What changed from Phase 3:
  - HTTP errors are now classified into typed ProviderError subclasses
    (AuthError, RateLimitError, ServerError, TimeoutError) so the
    BaseProvider retry loop can respond intelligently to each.
  - Retry-After header is read from 429 responses so we wait exactly
    as long as the API asks.
  - Connection timeout vs. read timeout are treated differently.
  - A reusable _parse_response() method separates HTTP plumbing from
    response parsing, making the code easier to read and test.

This adapter works with:
  - Real Anthropic API:   base_url=None (defaults to api.anthropic.com)
  - MiniMax proxy:        base_url=https://api.minimax.io/anthropic
  Both speak the same POST /v1/messages API shape.
"""

from __future__ import annotations

import logging

import httpx

from multiagent.types import (
    CompletionOptions,
    CompletionResponse,
    Message,
    MessageRole,
    ProviderConfig,
    ToolCallRequest,
)

from .base import (
    BaseProvider,
    ProviderAuthError,
    ProviderRateLimitError,
    ProviderServerError,
    ProviderTimeoutError,
)

log = logging.getLogger(__name__)

ANTHROPIC_API_VERSION = "2023-06-01"
DEFAULT_BASE_URL = "https://api.anthropic.com"


class AnthropicProvider(BaseProvider):
    """
    Adapter for the Anthropic Messages API.

    Injected into every agent via the ProviderRegistry. Agents call
    provider.complete(messages) — they never know this class exists.
    """

    def __init__(self, config: ProviderConfig) -> None:
        super().__init__(config)
        base_url = (config.base_url or DEFAULT_BASE_URL).rstrip("/")
        self._client = httpx.AsyncClient(
            base_url=base_url,
            headers={
                "x-api-key": config.api_key or "",
                "anthropic-version": ANTHROPIC_API_VERSION,
                "content-type": "application/json",
            },
            # Split timeout: 10s to connect, rest for reading the streamed response.
            timeout=httpx.Timeout(connect=10.0, read=float(config.timeout), write=10.0, pool=5.0),
        )
        log.debug(
            "AnthropicProvider ready: base_url=%s model=%s",
            base_url, config.model,
        )

    # ── Core completion call ─────────────────────────────────────────────

    async def _do_complete(
        self,
        messages: list[Message],
        options: CompletionOptions,
    ) -> CompletionResponse:
        """
        Build the Anthropic request, call the API, parse the response.
        Raises typed ProviderError on any failure — never returns on error.
        """
        payload = self._build_payload(messages, options)
        log.debug(
            "[anthropic] POST /v1/messages  model=%s  messages=%d  max_tokens=%d",
            payload["model"], len(payload["messages"]), payload["max_tokens"],
        )

        try:
            resp = await self._client.post("/v1/messages", json=payload)
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(
                f"Request timed out after {self.config.timeout}s",
                provider="anthropic",
            ) from exc
        except httpx.ConnectError as exc:
            raise ProviderServerError(0, f"Connection failed: {exc}", provider="anthropic") from exc

        return self._parse_response(resp)

    # ── Request builder ──────────────────────────────────────────────────

    def _build_payload(
        self,
        messages: list[Message],
        options: CompletionOptions,
    ) -> dict:
        """
        Convert our internal Message list into Anthropic's API shape.

        Key difference from OpenAI:
          - The system prompt is a TOP-LEVEL "system" string, not a message.
          - Tool results use a special content block format.
        """
        system_parts: list[str] = []
        chat_messages: list[dict] = []

        for msg in messages:
            if msg.role == MessageRole.SYSTEM:
                system_parts.append(msg.content)

            elif msg.role == MessageRole.TOOL:
                # Tool results: Anthropic expects them as user messages
                # with a tool_result content block.
                chat_messages.append({
                    "role": "user",
                    "content": [{
                        "type": "tool_result",
                        "tool_use_id": msg.tool_call_id or "",
                        "content": msg.content,
                    }],
                })

            elif msg.tool_calls:
                # Assistant message that includes tool invocations.
                chat_messages.append({
                    "role": "assistant",
                    "content": [
                        {
                            "type": "tool_use",
                            "id": tc.id,
                            "name": tc.name,
                            "input": tc.arguments,
                        }
                        for tc in msg.tool_calls
                    ],
                })

            else:
                chat_messages.append({
                    "role": msg.role.value,
                    "content": msg.content,
                })

        payload: dict = {
            "model": self.config.model,
            "messages": chat_messages,
            "max_tokens": self._effective_max_tokens(options),
            "temperature": self._effective_temperature(options),
        }

        if system_parts:
            payload["system"] = "\n".join(system_parts).strip()

        if options.tools:
            payload["tools"] = [
                {
                    "name": t.name,
                    "description": t.description,
                    "input_schema": t.parameters,
                }
                for t in options.tools
            ]

        if options.stop_sequences:
            payload["stop_sequences"] = options.stop_sequences

        return payload

    # ── Response parser ──────────────────────────────────────────────────

    def _parse_response(self, resp: httpx.Response) -> CompletionResponse:
        """
        Map the raw HTTP response to a CompletionResponse or raise the
        appropriate typed ProviderError.

        Error classification:
          401  → ProviderAuthError      (permanent — don't retry)
          403  → ProviderAuthError      (permanent)
          429  → ProviderRateLimitError (retry after Retry-After header)
          5xx  → ProviderServerError    (retry with backoff)
          4xx  → ProviderServerError    (other client errors — not retried by default)
        """
        if resp.status_code == 401:
            raise ProviderAuthError(
                "Invalid or missing API key (401). "
                "Check ANTHROPIC_API_KEY in your .env file.",
                provider="anthropic",
            )

        if resp.status_code == 403:
            raise ProviderAuthError(
                "Access forbidden (403). Check API key permissions.",
                provider="anthropic",
            )

        if resp.status_code == 429:
            # Read the exact wait time from the Retry-After header if present.
            retry_after = float(resp.headers.get("retry-after", 10))
            raise ProviderRateLimitError(retry_after=retry_after, provider="anthropic")

        if resp.status_code >= 500:
            # Extract a brief error message from the response body if possible.
            try:
                detail = resp.json().get("error", {}).get("message", resp.text[:200])
            except Exception:
                detail = resp.text[:200]
            raise ProviderServerError(
                resp.status_code, detail, provider="anthropic"
            )

        # Raise for any other 4xx that we haven't handled above.
        resp.raise_for_status()

        # ── Parse the successful response ─────────────────────────────────
        data = resp.json()

        text_parts: list[str] = []
        tool_calls: list[ToolCallRequest] = []

        for block in data.get("content", []):
            if block.get("type") == "text":
                text_parts.append(block["text"])
            elif block.get("type") == "tool_use":
                tool_calls.append(ToolCallRequest(
                    id=block["id"],
                    name=block["name"],
                    arguments=block.get("input", {}),
                ))

        usage = data.get("usage", {})
        prompt_tokens = usage.get("input_tokens", 0)
        completion_tokens = usage.get("output_tokens", 0)

        stop_reason = data.get("stop_reason", "end_turn")
        if tool_calls:
            finish_reason = "tool_calls"
        elif stop_reason in ("end_turn", "stop_sequence"):
            finish_reason = "stop"
        else:
            finish_reason = "length"

        return CompletionResponse(
            content="\n".join(text_parts),
            model=data.get("model", self.config.model),
            provider="anthropic",
            tokens_used={
                "prompt": prompt_tokens,
                "completion": completion_tokens,
                "total": prompt_tokens + completion_tokens,
            },
            finish_reason=finish_reason,
            tool_calls=tool_calls,
        )

    # ── Health check ─────────────────────────────────────────────────────

    async def ping(self) -> bool:
        """
        Send a 1-token request to verify the API key and base URL are working.
        Returns False (never raises) so health-check endpoints stay safe.
        """
        try:
            resp = await self._client.post(
                "/v1/messages",
                json={
                    "model": self.config.model,
                    "messages": [{"role": "user", "content": "ping"}],
                    "max_tokens": 1,
                },
            )
            return resp.status_code == 200
        except Exception:
            return False

    async def close(self) -> None:
        """Release the underlying HTTP connection pool."""
        await self._client.aclose()


# ── Convenience factory ───────────────────────────────────────────────────────

def build_anthropic_provider(
    api_key: str,
    model: str,
    base_url: str | None = None,
    temperature: float = 0.7,
    max_tokens: int = 4096,
    timeout: int = 120,
) -> AnthropicProvider:
    """Build an AnthropicProvider from individual parameters (used by registry)."""
    return AnthropicProvider(
        ProviderConfig(
            provider="anthropic",
            api_key=api_key,
            base_url=base_url,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=timeout,
        )
    )
