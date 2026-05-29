"""
main.py — system entrypoint (Phases 1–10 complete).

Boot order:
  1.  Config                    (Phase 1)
  2.  Logging                   (Phase 1)
  3.  ProviderRegistry          (Phase 4)
  4.  AgentRegistry             (Phase 3)
  5.  MemoryManager             (Phase 6)
  6.  EventBus + HookRegistry   (Phase 8)
  7.  Register built-in hooks   (Phase 8)
  8.  PluginLoader → load all   (Phase 9)
  9.  AuthManager               (Phase 10)
  10. Orchestrator              (Phase 2+5)
  11. Health check              (Phase 4)
  12. Mode-specific runtime     (demo / swarm / mcp)

Modes (MULTIAGENT_MODE env var):
  plan   — show execution plan, no tokens (default)
  swarm  — real parallel multi-agent run
  mcp    — start MCP stdio server for Claude Desktop / VS Code
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys

_MODE = os.environ.get("MULTIAGENT_MODE", "plan").lower()

DEMO_TASK = {
    "title": "Python JWT authentication module",
    "description": (
        "Design and implement a JWT authentication module in Python. "
        "Include: token generation with expiry, token validation, "
        "refresh token rotation, and a FastAPI dependency for protected routes. "
        "Follow security best practices."
    ),
    "priority": "high",
}


def _configure_logging(level: str) -> logging.Logger:
    numeric = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(
        level=numeric,
        format="%(asctime)s [%(levelname)-5s] %(name)s - %(message)s",
        datefmt="%H:%M:%S",
        stream=sys.stdout,
    )
    return logging.getLogger("multiagent")


async def _boot():
    """Boot all system components. Returns a BootResult namedtuple."""
    # ── 1. Config ─────────────────────────────────────────────────────────
    from multiagent.config.loader import get_settings
    config = get_settings()

    # ── 2. Logging ────────────────────────────────────────────────────────
    log = _configure_logging(config.log_level)
    log.info("Multiagent starting  mode=%s  model=%s", _MODE, config.anthropic.default_model)

    # ── 3. Providers ──────────────────────────────────────────────────────
    from multiagent.providers import ProviderRegistry
    providers = ProviderRegistry(config)

    # ── 4. Agents ─────────────────────────────────────────────────────────
    from multiagent.agents.registry import build_agent_registry
    agents = build_agent_registry(providers)

    # ── 5. Memory ─────────────────────────────────────────────────────────
    from multiagent.memory import MemoryManager
    memory = MemoryManager(config.memory)
    m_stats = memory.stats()
    log.info(
        "Memory   : backend=%s  long-term=%d entries",
        m_stats["backend"], m_stats["long_term_entries"],
    )

    # ── 6. EventBus + HookRegistry ────────────────────────────────────────
    from multiagent.hooks import EventBus, HookRegistry
    bus      = EventBus()
    hooks    = HookRegistry(bus)

    # ── 7. Register built-in hooks ────────────────────────────────────────
    from multiagent.hooks.handlers.task_created import on_task_created
    from multiagent.hooks.handlers.post_run import on_task_completed
    from multiagent.hooks.handlers.file_change import FileWatcher, on_file_changed

    hooks.register(
        event="task.created",
        name="builtin-log-task-created",
        handler=on_task_created,
        description="Logs every incoming task",
    )
    hooks.register(
        event="task.completed",
        name="builtin-log-task-completed",
        handler=on_task_completed,
        description="Logs completion summary after every run",
    )
    hooks.register(
        event="file.changed",
        name="builtin-log-file-changed",
        handler=on_file_changed,
        description="Logs file system changes",
    )

    # Optional: start the file watcher as a background task
    watcher_task = None
    if config.watch_dir:
        watcher = FileWatcher(bus, watch_dir=config.watch_dir, extensions=["py"])
        watcher_task = asyncio.create_task(watcher.run())
        log.info("FileWatcher: monitoring %s", config.watch_dir)

    log.info("Hooks    : %d registered", hooks.count())

    # ── 8. Plugins ────────────────────────────────────────────────────────
    from multiagent.plugins import PluginContext, PluginLoader
    plugin_ctx = PluginContext(
        agent_registry=agents,
        hook_registry=hooks,
        memory_manager=memory,
        provider_registry=providers,
    )
    loader = PluginLoader(plugin_dir=config.plugin_dir)
    loaded_plugins = await loader.load_all(plugin_ctx)
    log.info("Plugins  : %d loaded", len(loaded_plugins))

    # ── 9. Auth ───────────────────────────────────────────────────────────
    from multiagent.security import AuthManager
    auth = AuthManager.from_env()

    # ── 10. Orchestrator ──────────────────────────────────────────────────
    from multiagent.orchestrator.orchestrator import Orchestrator
    orchestrator = Orchestrator(
        agent_registry=agents,
        memory_manager=memory,
        event_bus=bus,
    )

    return (config, log, providers, agents, memory, bus, hooks,
            plugin_ctx, loader, auth, orchestrator, watcher_task)


# ── MCP mode ────────────────────────────────────────────────────────────────────

async def bootstrap_mcp() -> None:
    """Start the MCP stdio server (used by Claude Desktop / VS Code)."""

    # Route ALL logging to stderr BEFORE _boot() runs.
    #
    # Why this must happen first:
    #   MCP uses stdio transport — stdout is the JSON-RPC channel.
    #   Any log line written to stdout corrupts the JSON framing and
    #   the client (Claude Code / Claude Desktop) sees a parse error.
    #
    # How it works:
    #   logging.basicConfig() is a no-op when the root logger already has
    #   handlers. By configuring stderr here first, the basicConfig call
    #   inside _configure_logging() silently does nothing — so every log
    #   line from boot onwards goes to stderr, not stdout.
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)-5s] %(name)s - %(message)s",
        datefmt="%H:%M:%S",
        stream=sys.stderr,
    )

    (config, log, providers, agents, memory, bus, hooks,
     plugin_ctx, loader, auth, orchestrator, watcher_task) = await _boot()

    from multiagent.mcp import McpServer
    server = McpServer(
        orchestrator=orchestrator,
        memory=memory,
        providers=providers,
        agents=agents,
        plugin_ctx=plugin_ctx,
        auth_manager=auth,
        config=config.mcp,
    )

    try:
        await server.run_stdio()
    finally:
        if watcher_task:
            watcher_task.cancel()
        await loader.unload_all()
        await providers.close_all()


# ── Demo modes ──────────────────────────────────────────────────────────────────

async def bootstrap_demo() -> None:
    (config, log, providers, agents, memory, bus, hooks,
     plugin_ctx, loader, auth, orchestrator, watcher_task) = await _boot()

    # Health check
    health = await providers.ping_all()
    for name, alive in health.items():
        log.info("Health   : %-12s %s", name, "OK" if alive else "UNREACHABLE")

    sep = "=" * 60
    log.info(sep)

    try:
        if _MODE == "swarm":
            log.info("DEMO: swarm — real parallel agents, real API calls")
            log.info(sep)

            merged = await orchestrator.run(DEMO_TASK)

            log.info("Success       : %s", merged.success)
            log.info("Agents run    : %d", merged.agent_count)
            log.info("Total tokens  : %d", merged.total_tokens)
            log.info("Total duration: %dms", merged.total_duration_ms)
            for r in merged.results:
                flag = "OK  " if r.success else "FAIL"
                log.info("  [%s] %-12s  tokens=%-6s  %sms",
                         flag, r.agent_type, r.tokens_used or 0, r.duration_ms or 0)

            m = memory.stats()
            log.info("Memory after  : short=%d  long=%d",
                     m["short_term_entries"], m["long_term_entries"])

        else:   # "plan"
            log.info("DEMO: plan_only — set MULTIAGENT_MODE=swarm to execute")
            log.info(sep)
            plan = await orchestrator.plan_only(DEMO_TASK)
            log.info("Plan : %s", plan.summary)
            log.info("Mode : %s", plan.execution_mode)
            for i, step in enumerate(plan.steps, 1):
                dep = f" <- {len(step.depends_on)} dep(s)" if step.depends_on else ""
                log.info("  [%d] %-12s%s%s", i, step.agent_type.upper(),
                         step.title[:50], dep)

        log.info(sep)
        log.info("Hooks registered : %d", hooks.count())
        log.info("Plugins loaded   : %d", len(loader.loaded()))
        log.info("Auth enabled     : %s", auth.is_enabled())
        log.info("Done.")

    finally:
        if watcher_task:
            watcher_task.cancel()
        await loader.unload_all()
        await providers.close_all()


# ── Entry points ────────────────────────────────────────────────────────────────

async def _run() -> None:
    if _MODE == "mcp":
        await bootstrap_mcp()
    else:
        await bootstrap_demo()


def main() -> None:
    try:
        asyncio.run(_run())
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        print(f"[FATAL] {exc}", file=sys.stderr)
        sys.exit(1)


def main_mcp() -> None:
    """CLI entry point that always starts in MCP mode."""
    os.environ["MULTIAGENT_MODE"] = "mcp"
    main()


if __name__ == "__main__":
    main()
