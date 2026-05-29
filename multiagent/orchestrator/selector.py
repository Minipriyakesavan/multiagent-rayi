"""
orchestrator/selector.py — matches a SubTask to the best available agent.

Responsibility: given a SubTask's required agent_type and the registry
of available agents, return the single best agent instance to handle it.

Why a separate Selector and not just a dict lookup?
  - Priority: if two agents both claim "coding" capability, the Selector
    can prefer the one with the better model or lower latency.
  - Fallback: if the requested agent type isn't found, the Selector
    falls back to a general-purpose agent rather than crashing.
  - Future extensibility: Phase 5 will add load-based selection,
    and Phase 10 will add permission-aware selection. Having a dedicated
    class makes those additions isolated.

For Phase 2, the logic is: exact agent_type match → capability match →
general fallback. No scoring yet.
"""

from __future__ import annotations

import logging

from multiagent.types import AgentCapability, IAgent, SubTask

log = logging.getLogger(__name__)

# Maps the string agent_type (used in SubTask) to an AgentCapability enum.
# This allows SubTask.agent_type = "coder" to match AgentCapability.CODING.
_TYPE_TO_CAPABILITY: dict[str, AgentCapability] = {
    "planner":   AgentCapability.PLANNING,
    "architect": AgentCapability.ARCHITECTURE,
    "coder":     AgentCapability.CODING,
    "tester":    AgentCapability.TESTING,
    "reviewer":  AgentCapability.REVIEWING,
    "security":  AgentCapability.SECURITY,
    "docs":      AgentCapability.DOCUMENTATION,
    "research":  AgentCapability.RESEARCH,
    "general":   AgentCapability.GENERAL,
}


class AgentSelector:
    """
    Picks the best agent for a SubTask from a registry of IAgent instances.

    Usage:
        selector = AgentSelector(registry)
        agent = await selector.select(sub_task)
    """

    def __init__(self, registry: dict[str, IAgent]) -> None:
        # Registry: { agent_meta.id → IAgent }
        # e.g. {"coder-agent": <CoderAgent>, "planner-agent": <PlannerAgent>}
        self._registry = registry

    async def select(self, sub_task: SubTask) -> IAgent:
        """
        Return the best available agent for this SubTask.

        Selection strategy (in order):
          1. Look for an agent whose meta.id matches sub_task.agent_type exactly.
          2. Look for an agent that lists the required capability.
          3. Fall back to a "general" agent.
          4. If nothing is found, raise SelectionError.

        Args:
            sub_task: the SubTask needing an agent

        Returns:
            An IAgent instance ready to receive .run(context)

        Raises:
            SelectionError: if no suitable agent is found
        """
        requested_type = sub_task.agent_type.lower()
        log.debug("Selecting agent for sub_task=%s type=%r", sub_task.id, requested_type)

        # ── Pass 1: exact id match (e.g. "coder-agent") ──────────────────
        if requested_type in self._registry:
            agent = self._registry[requested_type]
            log.debug("Selected by exact id: %s", agent.meta.id)
            return agent

        # ── Pass 2: capability match ──────────────────────────────────────
        required_cap = _TYPE_TO_CAPABILITY.get(requested_type)
        if required_cap:
            for agent in self._registry.values():
                if required_cap in agent.meta.capabilities:
                    log.debug(
                        "Selected by capability %s: %s",
                        required_cap.value, agent.meta.id,
                    )
                    return agent

        # ── Pass 3: general fallback ──────────────────────────────────────
        for agent in self._registry.values():
            if AgentCapability.GENERAL in agent.meta.capabilities:
                log.warning(
                    "No specific agent for type=%r — falling back to general: %s",
                    requested_type, agent.meta.id,
                )
                return agent

        raise SelectionError(
            f"No agent found for type={requested_type!r} and no general fallback registered."
        )

    def available_types(self) -> list[str]:
        """Return all agent types currently registered (useful for health-check)."""
        return list(self._registry.keys())


class SelectionError(Exception):
    """Raised when no suitable agent can be found for a SubTask."""
