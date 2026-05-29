"""
agents/registry.py — builds the agent registry from the provider registry.

All 7 agents use the single Anthropic provider (pointed at MiniMax-M2.7
via the proxy). The provider_override field on AgentMeta is available
for future use — if you add a second provider, you can route specific
agents to it by setting meta.provider_override = "provider_name".
"""

from __future__ import annotations

import logging

from multiagent.types import IAgent

from .architect import ArchitectAgent
from .coder import CoderAgent
from .docs import DocsAgent
from .planner import PlannerAgent
from .reviewer import ReviewerAgent
from .security import SecurityAgent
from .tester import TesterAgent

log = logging.getLogger(__name__)


def build_agent_registry(provider_registry) -> dict[str, IAgent]:
    """
    Instantiate all specialist agents and return them keyed by their id.

    Args:
        provider_registry: a ProviderRegistry instance (Phase 3 early version)
                           or any object with a .get(name?) method.

    Returns:
        dict mapping agent_id → IAgent instance.
        e.g. {"planner-agent": PlannerAgent(...), "coder-agent": CoderAgent(...)}
    """
    # Default provider for all agents.
    default_provider = provider_registry.get()

    # Each agent class has a `meta.provider_override` field.
    # If set, we ask the registry for that specific provider.
    # For now all agents use the default — Anthropic (MiniMax-M2.7).
    def _provider_for(agent_class):
        override = agent_class.meta.provider_override
        if override:
            try:
                return provider_registry.get(override)
            except KeyError:
                log.warning(
                    "Agent %s requested provider '%s' which is not configured — "
                    "falling back to default.",
                    agent_class.meta.id, override,
                )
        return default_provider

    agent_classes = [
        PlannerAgent,
        ArchitectAgent,
        CoderAgent,
        TesterAgent,
        ReviewerAgent,
        SecurityAgent,
        DocsAgent,
    ]

    registry: dict[str, IAgent] = {}
    for cls in agent_classes:
        agent = cls(provider=_provider_for(cls))
        registry[cls.meta.id] = agent

        # Also register by short type name so the Selector's keyword lookup works:
        # "coder" → CoderAgent, "planner" → PlannerAgent, etc.
        short_name = cls.meta.id.replace("-agent", "")
        registry[short_name] = agent

        log.info("Agent registered: %s (%s)", cls.meta.id, cls.meta.name)

    return registry
