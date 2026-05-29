"""
mcp/ — Model Context Protocol server layer.

Exposes the orchestration system as MCP tools so any MCP-compatible
client (Claude Desktop, VS Code, external scripts) can call the system.

Public export:
    from multiagent.mcp import McpServer
"""

from .server import McpServer

__all__ = ["McpServer"]
