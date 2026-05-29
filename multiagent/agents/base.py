"""
agents/base.py — BaseAgent abstract class.

Every specialist agent inherits from this class. BaseAgent handles all
the shared logic that every agent needs:

  1. Building the message list from AgentContext
     (system prompt + memory context + sibling results + task)
  2. Calling the provider
  3. Packaging the raw completion into a TaskResult
  4. Timing the run

Subclasses only need to define:
  - meta: class attribute with AgentMeta
  - _system_prompt(): returns the specialist persona string

This means adding a new specialist agent requires ~20 lines of code,
not 100+ lines of boilerplate.

Why ABC and not Protocol here?
  Protocol is the external contract (types/agent.py IAgent).
  ABC is the internal implementation base — it carries shared code.
  Agents use ABC; the orchestrator only sees IAgent Protocol.
"""

from __future__ import annotations

import logging
import time
from abc import ABC, abstractmethod
from datetime import datetime

from multiagent.types import (
    AgentContext,
    AgentMeta,
    Artifact,
    IProvider,
    Message,
    MessageRole,
    TaskResult,
)

log = logging.getLogger(__name__)

# Maximum number of memory entries to include in context.
# Keeping this small prevents the prompt from growing too long.
_MAX_MEMORY_ENTRIES = 3

# Maximum number of sibling results to include in context.
_MAX_SIBLING_RESULTS = 5


class BaseAgent(ABC):
    """
    Shared foundation for all specialist agents.

    Each subclass gets a fully working run() method for free.
    It only needs to define its meta and its system prompt.
    """

    # Subclasses define this at class level:
    #   meta = AgentMeta(id="coder-agent", name="Coder Agent", ...)
    meta: AgentMeta

    def __init__(self, provider: IProvider) -> None:
        self._provider = provider

    # ── Public interface (satisfies IAgent Protocol) ─────────────────────

    async def run(self, context: AgentContext) -> TaskResult:
        """
        Full execution pipeline:
          1. Build messages from context
          2. Call the AI provider
          3. Package result
        """
        log.info(
            "[%s] Starting sub_task=%s title=%r",
            self.meta.id, context.sub_task.id, context.sub_task.title,
        )
        start = time.monotonic()

        messages = self._build_messages(context)
        response = await self._provider.complete(messages)

        duration_ms = int((time.monotonic() - start) * 1000)

        result = TaskResult(
            sub_task_id=context.sub_task.id,
            agent_type=context.sub_task.agent_type,
            success=response.finish_reason != "error",
            output=response.content,
            artifacts=self._extract_artifacts(response.content),
            tokens_used=response.tokens_used.get("total"),
            duration_ms=duration_ms,
            error=None if response.finish_reason != "error" else "Provider returned error",
            completed_at=datetime.utcnow(),
        )

        log.info(
            "[%s] Done sub_task=%s tokens=%s duration=%dms success=%s",
            self.meta.id, context.sub_task.id,
            result.tokens_used, duration_ms, result.success,
        )
        return result

    async def ping(self) -> bool:
        """Delegate health check to the underlying provider."""
        return await self._provider.ping()

    # ── Abstract methods subclasses must implement ───────────────────────

    @abstractmethod
    def _system_prompt(self) -> str:
        """
        Return this agent's system prompt — its specialist persona.
        This is the ONLY thing that makes one agent different from another.
        """
        ...

    # ── Private helpers ──────────────────────────────────────────────────

    def _build_messages(self, context: AgentContext) -> list[Message]:
        """
        Assemble the full message list that gets sent to the provider.

        Structure:
          [SYSTEM] agent persona
          [USER]   memory context  (if any)
          [ASST]   acknowledgement (keeps conversation valid)
          [USER]   sibling results (if any)
          [ASST]   acknowledgement
          [USER]   the actual task
        """
        messages: list[Message] = [
            Message(role=MessageRole.SYSTEM, content=self._system_prompt())
        ]

        # ── Memory context ──────────────────────────────────────────────
        relevant = context.memory_entries[:_MAX_MEMORY_ENTRIES]
        if relevant:
            memory_block = "\n\n".join(
                f"[{e.type.value.upper()} — {e.title}]\n{e.content}"
                for e in relevant
            )
            messages.append(Message(
                role=MessageRole.USER,
                content=f"Relevant context from past work:\n\n{memory_block}",
            ))
            messages.append(Message(
                role=MessageRole.ASSISTANT,
                content="Understood — I'll use this context to inform my work.",
            ))

        # ── Sibling results (what other agents already produced) ─────────
        prior = [r for r in context.sibling_results if r.success][:_MAX_SIBLING_RESULTS]
        if prior:
            sibling_block = "\n\n".join(
                f"[{r.agent_type.upper()} OUTPUT]\n{r.output}"
                for r in prior
            )
            messages.append(Message(
                role=MessageRole.USER,
                content=f"Previous agents in this pipeline produced:\n\n{sibling_block}",
            ))
            messages.append(Message(
                role=MessageRole.ASSISTANT,
                content="Got it — I'll build on this work.",
            ))

        # ── The actual task ──────────────────────────────────────────────
        messages.append(Message(
            role=MessageRole.USER,
            content=(
                f"## Task\n**{context.sub_task.title}**\n\n"
                f"{context.sub_task.description}"
            ),
        ))

        return messages

    def _extract_artifacts(self, content: str) -> list[Artifact]:
        """
        Scan the agent output for markdown code blocks and extract them
        as Artifact objects so callers can inspect generated code separately.

        Example: ```python\\nprint('hello')\\n``` becomes an Artifact.
        """
        import re
        artifacts: list[Artifact] = []
        # Match ```language\\n...\\n```
        pattern = re.compile(r"```(\w*)\n(.*?)```", re.DOTALL)
        for i, match in enumerate(pattern.finditer(content)):
            lang = match.group(1).strip() or "text"
            code = match.group(2).strip()
            if code:
                artifacts.append(Artifact(
                    type="code",
                    label=f"{self.meta.id}-snippet-{i + 1}",
                    content=code,
                    language=lang,
                ))
        return artifacts
