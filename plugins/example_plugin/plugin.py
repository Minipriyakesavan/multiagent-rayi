"""
plugins/example_plugin/plugin.py — a complete example plugin.

This plugin demonstrates every extension point:
  1. Registers a new "summarizer" agent
  2. Adds a new MCP tool: "summarize"
  3. Subscribes to the task.created event to log task metadata

To activate this plugin: it auto-loads because it lives in ./plugins/.
To deactivate: delete or rename this directory.

Study this file when writing your own plugin:
  - Subclass Plugin, set name/version/description
  - Implement async setup(ctx) — register everything here
  - Optionally implement async teardown() — clean up resources
"""

from __future__ import annotations

import json
import logging

from multiagent.agents.base import BaseAgent
from multiagent.plugins.interface import Plugin, PluginContext
from multiagent.types import AgentCapability, AgentMeta, IProvider

log = logging.getLogger("plugin.example")


# ── Custom Agent ─────────────────────────────────────────────────────────────

class SummarizerAgent(BaseAgent):
    """
    A custom agent that produces concise summaries.
    Registered by this plugin — not part of the core agents/ package.
    """
    meta = AgentMeta(
        id="summarizer-agent",
        name="Summarizer Agent",
        capabilities=[AgentCapability.DOCUMENTATION, AgentCapability.GENERAL],
        description="Produces concise bullet-point summaries of any content.",
    )

    def __init__(self, provider: IProvider) -> None:
        super().__init__(provider)

    def _system_prompt(self) -> str:
        return (
            "You are an expert at concise summarisation. "
            "Read the provided content carefully and produce a "
            "bullet-point summary of the 5 most important points. "
            "Be direct and precise. No padding."
        )


# ── Custom MCP Tool Handler ───────────────────────────────────────────────────

async def handle_summarize(ctx, text: str) -> str:
    """
    MCP tool handler: summarize the given text using the SummarizerAgent.
    ctx is the ToolContext injected by the McpServer.
    """
    from multiagent.types import AgentContext, SubTask, TaskStatus
    import uuid

    # Build a minimal SubTask
    sub_task = SubTask(
        id=str(uuid.uuid4()),
        parent_task_id=str(uuid.uuid4()),
        agent_type="summarizer",
        title="Summarize provided text",
        description=f"Please summarize the following:\n\n{text[:2000]}",
        status=TaskStatus.PENDING,
        depends_on=[],
    )

    # Get the agent from the registry
    agent = ctx.agents.get("summarizer") or ctx.agents.get("summarizer-agent")
    if not agent:
        return json.dumps({"error": "Summarizer agent not found — plugin may not be loaded"})

    context = AgentContext(
        sub_task=sub_task,
        memory_entries=[],
        sibling_results=[],
        session_id=ctx.orchestrator._session_id,
    )

    result = await agent.run(context)
    return json.dumps({
        "success": result.success,
        "tokens": result.tokens_used or 0,
        "summary": result.output[:2000],
    }, indent=2)


# ── Event Hook Handler ────────────────────────────────────────────────────────

async def log_task_with_metadata(payload: dict) -> None:
    """Fires on task.created — logs detailed task metadata."""
    log.info(
        "[ExamplePlugin] New task: id=%s  title=%r  priority=%s",
        payload.get("task_id", "?")[:8],
        payload.get("title", ""),
        payload.get("priority", "normal"),
    )


# ── Plugin Class ──────────────────────────────────────────────────────────────

class ExamplePlugin(Plugin):
    name = "example-plugin"
    version = "1.0.0"
    description = "Demo plugin: adds a SummarizerAgent, summarize MCP tool, and task.created hook"

    async def setup(self, ctx: PluginContext) -> None:
        # 1. Register the custom agent
        agent = SummarizerAgent(provider=ctx.default_provider)
        ctx.register_agent("summarizer", agent)
        log.info("ExamplePlugin: SummarizerAgent registered")

        # 2. Register a new MCP tool
        ctx.register_tool(
            name="summarize",
            description=(
                "Summarize any text into 5 key bullet points. "
                "Powered by the SummarizerAgent."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "text": {
                        "type": "string",
                        "description": "The text to summarize",
                    }
                },
                "required": ["text"],
            },
            # Note: handler receives (ctx, **args) — ctx is injected by McpServer
            handler=handle_summarize,
        )
        log.info("ExamplePlugin: 'summarize' MCP tool registered")

        # 3. Subscribe to an event
        ctx.register_hook(
            event="task.created",
            name="example-task-logger",
            handler=log_task_with_metadata,
            description="Logs metadata for every incoming task (example plugin)",
        )
        log.info("ExamplePlugin: task.created hook registered")

    async def teardown(self) -> None:
        log.info("ExamplePlugin: teardown complete")
