"""
mcp/server.py — MCP server with auth, permissions, and plugin tool support.

Phase 10 additions:
  - AuthManager validates _auth_key argument if auth is enabled
  - PermissionChecker ensures the caller's role can use the requested tool
  - Plugin-registered tools are served alongside built-in tools

Auth flow (when MULTIAGENT_API_KEYS is set):
  1. Every tool call must include "_auth_key" in its arguments.
  2. AuthManager validates the key and returns a role.
  3. PermissionChecker checks if that role can call the requested tool.
  4. If either check fails, an error JSON is returned (not an exception).

Auth is transparent to Claude Desktop (stdio mode):
  When auth is disabled (default), _auth_key is ignored and all tools
  are accessible. Claude Desktop users see no difference.
"""

from __future__ import annotations

import json
import logging

from mcp.server import Server
from mcp.server.models import InitializationOptions
from mcp.server.lowlevel import NotificationOptions
from mcp.types import Tool, TextContent

from multiagent.security.auth import AuthManager
from multiagent.security.permissions import PermissionChecker

from .tools import (
    ToolContext,
    handle_health_check,
    handle_init,
    handle_plan,
    handle_run_swarm,
    handle_save_memory,
    handle_search_memory,
    handle_spawn_agent,
    handle_assign_task,
)

log = logging.getLogger(__name__)

# Built-in tool schemas
_BUILTIN_TOOLS: list[Tool] = [
    Tool(
        name="init",
        description=(
            "Initialize the multi-agent system and return its current status: "
            "active providers, registered agents, memory stats, and session ID."
        ),
        inputSchema={"type": "object", "properties": {}},
    ),
    Tool(
        name="plan",
        description=(
            "Decompose a task into a multi-agent execution plan without running agents. "
            "Shows which agents will run, their order, and which steps run in parallel."
        ),
        inputSchema={
            "type": "object",
            "properties": {
                "title":       {"type": "string"},
                "description": {"type": "string"},
                "priority":    {"type": "string", "enum": ["low","normal","high","critical"], "default": "normal"},
            },
            "required": ["title", "description"],
        },
    ),
    Tool(
        name="run-swarm",
        description=(
            "Execute a task using the full multi-agent swarm pipeline. "
            "Agents run in dependency order with parallelism where possible."
        ),
        inputSchema={
            "type": "object",
            "properties": {
                "title":       {"type": "string"},
                "description": {"type": "string"},
                "priority":    {"type": "string", "enum": ["low","normal","high","critical"], "default": "normal"},
            },
            "required": ["title", "description"],
        },
    ),
    Tool(
        name="spawn-agent",
        description="Run a single specific agent on a task.",
        inputSchema={
            "type": "object",
            "properties": {
                "agent_type": {"type": "string",
                               "enum": ["planner","architect","coder","tester","reviewer","security","docs"]},
                "title":       {"type": "string"},
                "description": {"type": "string"},
            },
            "required": ["agent_type", "title", "description"],
        },
    ),
    Tool(
        name="assign-task",
        description="Assign and immediately run a task on a specific agent.",
        inputSchema={
            "type": "object",
            "properties": {
                "title":       {"type": "string"},
                "description": {"type": "string"},
                "agent_type":  {"type": "string",
                                "enum": ["planner","architect","coder","tester","reviewer","security","docs"]},
                "priority":    {"type": "string", "enum": ["low","normal","high","critical"], "default": "normal"},
            },
            "required": ["title", "description", "agent_type"],
        },
    ),
    Tool(
        name="save-memory",
        description="Save a note or snippet to long-term memory for future agent recall.",
        inputSchema={
            "type": "object",
            "properties": {
                "title":   {"type": "string"},
                "content": {"type": "string"},
                "tags":    {"type": "array", "items": {"type": "string"}},
            },
            "required": ["title", "content"],
        },
    ),
    Tool(
        name="search-memory",
        description="Search past agent outputs and notes in memory.",
        inputSchema={
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "limit": {"type": "integer", "default": 5},
                "tags":  {"type": "array", "items": {"type": "string"}},
            },
            "required": ["query"],
        },
    ),
    Tool(
        name="health-check",
        description="Check system health: provider reachability, memory stats, registered agents.",
        inputSchema={"type": "object", "properties": {}},
    ),
]

# Maps built-in tool names to their handler functions
_BUILTIN_DISPATCH = {
    "init":          handle_init,
    "plan":          handle_plan,
    "run-swarm":     handle_run_swarm,
    "spawn-agent":   handle_spawn_agent,
    "assign-task":   handle_assign_task,
    "save-memory":   handle_save_memory,
    "search-memory": handle_search_memory,
    "health-check":  handle_health_check,
}


class McpServer:
    """
    MCP server with auth, permissions, and dynamic plugin tool registration.
    """

    def __init__(
        self,
        orchestrator,
        memory,
        providers,
        agents: dict,
        plugin_ctx=None,          # PluginContext | None (Phase 9)
        auth_manager: AuthManager | None = None,
        config=None,
    ) -> None:
        self._ctx = ToolContext(
            orchestrator=orchestrator,
            memory=memory,
            providers=providers,
            agents=agents,
        )
        self._plugin_ctx = plugin_ctx
        self._auth     = auth_manager or AuthManager.from_env()
        self._perms    = PermissionChecker()
        self._server   = self._build_server()

        extra_count = len(plugin_ctx.extra_tools) if plugin_ctx else 0
        log.info(
            "McpServer ready — %d built-in tools + %d plugin tools  auth=%s",
            len(_BUILTIN_TOOLS), extra_count,
            "enabled" if self._auth.is_enabled() else "disabled",
        )

    def _all_tools(self) -> list[Tool]:
        """Return built-in tools + any tools registered by plugins."""
        tools = list(_BUILTIN_TOOLS)
        if self._plugin_ctx:
            for rt in self._plugin_ctx.extra_tools.values():
                tools.append(Tool(
                    name=rt.name,
                    description=rt.description,
                    inputSchema=rt.input_schema,
                ))
        return tools

    def _build_server(self) -> Server:
        server = Server("multiagent-orchestrator")

        @server.list_tools()
        async def list_tools() -> list[Tool]:
            return self._all_tools()

        @server.call_tool()
        async def call_tool(name: str, arguments: dict | None) -> list[TextContent]:
            args = dict(arguments or {})

            # ── Phase 10: Auth check ─────────────────────────────────────
            if self._auth.is_enabled():
                api_key = args.pop("_auth_key", None)
                role = self._auth.validate(api_key or "")
                if role is None:
                    result_text = json.dumps({
                        "error": "Unauthorized: invalid or missing _auth_key",
                        "hint": "Pass your API key as _auth_key in the tool arguments",
                    })
                    return [TextContent(type="text", text=result_text)]

                if not self._perms.can_call(role, name):
                    result_text = json.dumps({
                        "error": f"Permission denied: role '{role}' cannot call '{name}'",
                        "allowed_tools": self._perms.allowed_tools(role),
                    })
                    return [TextContent(type="text", text=result_text)]
            else:
                args.pop("_auth_key", None)   # silently ignore if auth disabled

            log.info("MCP call: %s  args=%s", name, list(args.keys()))

            # ── Dispatch ─────────────────────────────────────────────────
            try:
                # Built-in tools
                if name in _BUILTIN_DISPATCH:
                    handler = _BUILTIN_DISPATCH[name]
                    if args:
                        result_text = await handler(self._ctx, **args)
                    else:
                        result_text = await handler(self._ctx)

                # Plugin tools
                elif self._plugin_ctx and name in self._plugin_ctx.extra_tools:
                    rt = self._plugin_ctx.extra_tools[name]
                    result_text = await rt.handler(self._ctx, **args)

                else:
                    result_text = json.dumps({"error": f"Unknown tool: {name}"})

            except Exception as exc:
                log.exception("MCP tool error: %s", name)
                result_text = json.dumps({
                    "error": f"{type(exc).__name__}: {exc}",
                    "tool": name,
                })

            return [TextContent(type="text", text=result_text)]

        return server

    async def run_stdio(self) -> None:
        """Start the MCP server in stdio transport mode."""
        import mcp.server.stdio
        log.info("McpServer: stdio transport starting")
        async with mcp.server.stdio.stdio_server() as (read_stream, write_stream):
            await self._server.run(
                read_stream, write_stream,
                InitializationOptions(
                    server_name="multiagent-orchestrator",
                    server_version="0.1.0",
                    capabilities=self._server.get_capabilities(
                        notification_options=NotificationOptions(),
                        experimental_capabilities={},
                    ),
                ),
            )
