"""
plugins/interface.py — the contract every plugin must satisfy.

A plugin is a Python class that subclasses Plugin and implements setup().
At startup, PluginLoader calls setup(ctx) where ctx is a PluginContext
that exposes every extension point in the system:

    register_agent()    — add a new specialist agent
    register_tool()     — expose a new MCP tool
    register_hook()     — subscribe to a system event
    register_provider() — add a new AI provider adapter

Why plugins instead of just editing core files?
  - Core code stays stable. Plugins are isolated.
  - You can enable/disable functionality without touching multiagent/.
  - Third-party code can extend the system by installing a package —
    no fork needed.

Example plugin (full implementation in plugins/example_plugin/plugin.py):

    class ResearchPlugin(Plugin):
        name = "research-plugin"
        version = "1.0.0"
        description = "Adds a research agent and a web-search MCP tool"

        async def setup(self, ctx: PluginContext) -> None:
            # Add a new agent
            ctx.register_agent("researcher", ResearchAgent(ctx.default_provider))

            # Add a new MCP tool
            ctx.register_tool(
                name="web-search",
                description="Search the web for information",
                input_schema={"type": "object", "properties": {"query": {"type": "string"}}},
                handler=web_search_handler,
            )

            # Subscribe to an event
            ctx.register_hook(
                event="task.created",
                name="research-prefetch",
                handler=prefetch_on_task_created,
            )
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable


@dataclass
class RegisteredTool:
    """A plugin-registered MCP tool definition."""
    name: str
    description: str
    input_schema: dict[str, Any]
    handler: Callable[..., Awaitable[str]]


class PluginContext:
    """
    Everything a plugin can interact with.
    Created once by the PluginLoader and passed into each plugin's setup().
    """

    def __init__(
        self,
        agent_registry: dict,
        hook_registry: Any,          # HookRegistry
        memory_manager: Any,         # MemoryManager
        provider_registry: Any,      # ProviderRegistry
        extra_tools: dict | None = None,
    ) -> None:
        self._agents    = agent_registry
        self._hooks     = hook_registry
        self._memory    = memory_manager
        self._providers = provider_registry
        self._extra_tools: dict[str, RegisteredTool] = extra_tools if extra_tools is not None else {}

    # ── Extension points ──────────────────────────────────────────────────

    def register_agent(self, short_name: str, agent: Any) -> None:
        """
        Add a new agent to the live registry.
        The agent is immediately available for task routing.
        Both 'short_name' and 'agent.meta.id' are registered.
        """
        self._agents[short_name] = agent
        self._agents[agent.meta.id] = agent

    def register_tool(
        self,
        name: str,
        description: str,
        input_schema: dict[str, Any],
        handler: Callable[..., Awaitable[str]],
    ) -> None:
        """
        Register a new MCP tool.
        The McpServer reads extra_tools at request time, so tools registered
        here are available without restarting the server.
        """
        self._extra_tools[name] = RegisteredTool(
            name=name,
            description=description,
            input_schema=input_schema,
            handler=handler,
        )

    def register_hook(
        self,
        event: str,
        name: str,
        handler: Callable[[dict], Awaitable[None]],
        description: str = "",
    ) -> None:
        """Register an event hook handler."""
        self._hooks.register(event=event, name=name, handler=handler,
                             description=description, source="plugin")

    # ── Read-only access for plugins ──────────────────────────────────────

    @property
    def default_provider(self) -> Any:
        """The default AI provider. Use this to construct new agents."""
        return self._providers.get()

    @property
    def memory(self) -> Any:
        """MemoryManager — for reading/writing memory in plugin tools."""
        return self._memory

    @property
    def extra_tools(self) -> dict[str, RegisteredTool]:
        return self._extra_tools


class Plugin(ABC):
    """
    Base class for all plugins.

    Subclass this, set the class attributes, and implement setup().
    The PluginLoader will discover and instantiate your class automatically.
    """

    # Required: set these in your subclass
    name: str = "unnamed-plugin"
    version: str = "1.0.0"
    description: str = ""

    @abstractmethod
    async def setup(self, ctx: PluginContext) -> None:
        """
        Called once at startup with a PluginContext.
        Register your agents, tools, and hooks here.
        """
        ...

    async def teardown(self) -> None:
        """
        Called on graceful shutdown.
        Release resources (open files, connections, background tasks).
        Default implementation does nothing.
        """
