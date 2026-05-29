"""
mcp/tools.py — MCP tool handler implementations.

Each function here is a pure async handler:
  - Takes structured arguments (already validated by McpServer)
  - Calls into the Orchestrator, MemoryManager, or ProviderRegistry
  - Returns a plain string (JSON) to be wrapped in TextContent by the server

Design: handlers live here, MCP wiring lives in server.py.
This separation means:
  - Handlers are testable without MCP infrastructure.
  - server.py stays thin — just registration boilerplate.
  - Adding a new tool = add a function here + register in server.py.

The "context" object (ToolContext) is a lightweight dataclass that
holds all the system components a tool might need. It is created once
at server startup and injected into every handler call.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from multiagent.types import (
    AgentContext,
    AgentMeta,
    IAgent,
    MemoryEntryType,
    MemoryQuery,
    MemoryTier,
    MemoryWriteInput,
    SubTask,
    TaskStatus,
)


@dataclass
class ToolContext:
    """
    Everything a tool handler might need.
    Constructed once in McpServer.__init__ and reused for every call.
    """
    orchestrator: Any   # Orchestrator
    memory: Any         # MemoryManager
    providers: Any      # ProviderRegistry
    agents: dict        # {str: IAgent}


# ── Tool: init ────────────────────────────────────────────────────────────────

async def handle_init(ctx: ToolContext) -> str:
    """
    Initialize the system and return a status snapshot.
    Call this first to confirm the server is alive and configured correctly.
    """
    mem_stats = ctx.memory.stats()
    provider_names = ctx.providers.available()
    unique_agents = sorted({
        a.meta.id for a in ctx.agents.values()
    })

    return json.dumps({
        "status": "ready",
        "session_id": ctx.orchestrator._session_id,
        "providers": provider_names,
        "agents": unique_agents,
        "memory": mem_stats,
        "timestamp": datetime.utcnow().isoformat(),
    }, indent=2)


# ── Tool: plan ────────────────────────────────────────────────────────────────

async def handle_plan(
    ctx: ToolContext,
    title: str,
    description: str,
    priority: str = "normal",
) -> str:
    """
    Decompose a task into a multi-agent execution plan.
    Returns the plan without running any agents — no tokens spent.
    Use this to preview what the swarm will do before committing.
    """
    plan = await ctx.orchestrator.plan_only({
        "title": title,
        "description": description,
        "priority": priority,
    })

    steps = [
        {
            "step": i + 1,
            "agent": s.agent_type,
            "title": s.title,
            "depends_on": s.depends_on,
        }
        for i, s in enumerate(plan.steps)
    ]

    return json.dumps({
        "plan_id": plan.id,
        "summary": plan.summary,
        "execution_mode": plan.execution_mode,
        "step_count": len(steps),
        "steps": steps,
    }, indent=2)


# ── Tool: run-swarm ────────────────────────────────────────────────────────────

async def handle_run_swarm(
    ctx: ToolContext,
    title: str,
    description: str,
    priority: str = "normal",
) -> str:
    """
    Execute a task through the full multi-agent swarm pipeline.
    Agents run in dependency order (with parallelism where possible).
    Results are stored in long-term memory automatically.
    """
    merged = await ctx.orchestrator.run({
        "title": title,
        "description": description,
        "priority": priority,
    })

    per_agent = [
        {
            "agent": r.agent_type,
            "success": r.success,
            "tokens": r.tokens_used or 0,
            "duration_ms": r.duration_ms or 0,
            "error": r.error,
        }
        for r in merged.results
    ]

    # Truncate primary output for MCP transport (clients can use search-memory
    # to retrieve the full content later).
    primary = merged.primary_output
    truncated = len(primary) > 4000
    if truncated:
        primary = primary[:4000] + "\n\n... [truncated — use search-memory to retrieve full output]"

    return json.dumps({
        "success": merged.success,
        "partial_success": merged.partial_success,
        "agents_run": merged.agent_count,
        "total_tokens": merged.total_tokens,
        "total_duration_ms": merged.total_duration_ms,
        "per_agent": per_agent,
        "primary_output": primary,
        "output_truncated": truncated,
    }, indent=2)


# ── Tool: spawn-agent ──────────────────────────────────────────────────────────

async def handle_spawn_agent(
    ctx: ToolContext,
    agent_type: str,
    title: str,
    description: str,
) -> str:
    """
    Run a single specific agent on a task without a full pipeline.
    Useful when you only need one specialist's output.
    """
    from multiagent.orchestrator.selector import AgentSelector, SelectionError

    # Build a minimal SubTask for the requested agent
    sub_task = SubTask(
        id=str(uuid.uuid4()),
        parent_task_id=str(uuid.uuid4()),
        agent_type=agent_type,
        title=title,
        description=description,
        status=TaskStatus.PENDING,
        depends_on=[],
    )

    # Select the agent
    selector = AgentSelector(ctx.agents)
    try:
        agent = await selector.select(sub_task)
    except SelectionError as exc:
        return json.dumps({
            "success": False,
            "error": str(exc),
            "available_agents": selector.available_types(),
        }, indent=2)

    # Search memory for relevant context
    mem_result = await ctx.memory.search(
        MemoryQuery(text=f"{agent_type} {description[:120]}", limit=3)
    )

    # Run the agent
    context = AgentContext(
        sub_task=sub_task,
        memory_entries=mem_result.entries,
        sibling_results=[],
        session_id=ctx.orchestrator._session_id,
    )

    result = await agent.run(context)

    # Store result in memory
    if result.success:
        await ctx.memory.store_result(result, title)

    output = result.output
    if len(output) > 4000:
        output = output[:4000] + "\n\n... [truncated]"

    return json.dumps({
        "agent": result.agent_type,
        "success": result.success,
        "tokens": result.tokens_used or 0,
        "duration_ms": result.duration_ms or 0,
        "artifacts": len(result.artifacts),
        "output": output,
        "error": result.error,
    }, indent=2)


# ── Tool: assign-task ──────────────────────────────────────────────────────────

async def handle_assign_task(
    ctx: ToolContext,
    title: str,
    description: str,
    agent_type: str,
    priority: str = "normal",
) -> str:
    """
    Assign a task to a specific agent and immediately run it.
    An alias for spawn-agent with task-style input.
    """
    return await handle_spawn_agent(ctx, agent_type, title, description)


# ── Tool: save-memory ──────────────────────────────────────────────────────────

async def handle_save_memory(
    ctx: ToolContext,
    title: str,
    content: str,
    tags: list[str] | None = None,
) -> str:
    """
    Save a note, snippet, or any text to long-term memory.
    It will be recalled automatically in future agent runs via similarity search.
    """
    entry = await ctx.memory.write(MemoryWriteInput(
        tier=MemoryTier.LONG_TERM,
        type=MemoryEntryType.NOTE,
        title=title,
        content=content,
        tags=tags or [],
        metadata={"source": "mcp-client"},
    ))

    return json.dumps({
        "stored": True,
        "entry_id": entry.id,
        "title": entry.title,
        "tier": entry.tier.value,
        "tags": entry.tags,
        "created_at": entry.created_at.isoformat(),
    }, indent=2)


# ── Tool: search-memory ────────────────────────────────────────────────────────

async def handle_search_memory(
    ctx: ToolContext,
    query: str,
    limit: int = 5,
    tags: list[str] | None = None,
) -> str:
    """
    Search past agent outputs, plans, and notes stored in memory.
    Results are ranked by keyword relevance + recency.
    """
    result = await ctx.memory.search(
        MemoryQuery(text=query, tags=tags, limit=limit)
    )

    entries = [
        {
            "id": e.id,
            "type": e.type.value,
            "tier": e.tier.value,
            "title": e.title,
            "tags": e.tags,
            "preview": e.content[:300] + ("..." if len(e.content) > 300 else ""),
            "created_at": e.created_at.isoformat(),
        }
        for e in result.entries
    ]

    return json.dumps({
        "query": query,
        "total_found": result.total_found,
        "entries": entries,
    }, indent=2)


# ── Tool: health-check ─────────────────────────────────────────────────────────

async def handle_health_check(ctx: ToolContext) -> str:
    """
    Check system health: provider reachability, memory stats, registered agents.
    Returns overall status: 'healthy', 'degraded', or 'down'.
    """
    provider_health = await ctx.providers.ping_all()
    mem_stats = ctx.memory.stats()

    unique_agents = sorted({
        f"{a.meta.id} ({', '.join(c.value for c in a.meta.capabilities[:2])})"
        for a in ctx.agents.values()
    })

    all_ok = all(provider_health.values())
    status = "healthy" if all_ok else ("degraded" if any(provider_health.values()) else "down")

    return json.dumps({
        "status": status,
        "providers": {
            name: "OK" if alive else "UNREACHABLE"
            for name, alive in provider_health.items()
        },
        "memory": mem_stats,
        "agents": unique_agents,
        "timestamp": datetime.utcnow().isoformat(),
    }, indent=2)
