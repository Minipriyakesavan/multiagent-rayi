# multiagent-rayi

**Drop-in multi-agent AI orchestration — install once, use in any chatbot.**

Give Claude Desktop (or any MCP-compatible client) a full multi-agent pipeline with a single `pip install`.

```bash
pip install multiagent-rayi
multiagent-rayi setup
# Restart Claude Desktop
# Done — 8 AI tools available in every conversation
```

---

## What it does

When you ask Claude a complex question that needs code written, reviewed, tested, and documented — normally that is one agent doing everything sequentially. With `multiagent-rayi`, it becomes a **parallel team**:

```
Your question
     |
  Planner  (creates a step-by-step strategy)
     |
  Architect  (designs data models and API contracts)
     |
  Coder  (writes production Python with type hints)
     |
  +-- Tester   (writes pytest test suite)          <- parallel
  +-- Reviewer (code quality + PEP 8 audit)        <- parallel
  +-- Security (OWASP vulnerability scan)          <- parallel
     |
  Docs  (README, docstrings, API reference)
```

Every agent passes its output to the next as context. Results are stored in long-term memory so future tasks learn from past work.

---

## Requirements

- Python 3.11+
- An API key from one of:
  - [MiniMax](https://minimax.io) (recommended — `sk-cp-...`)
  - [Anthropic](https://console.anthropic.com) (Claude models — `sk-ant-...`)

---

## Quick Start

### 1. Install

```bash
pip install multiagent-rayi
```

### 2. Setup (interactive wizard)

```bash
multiagent-rayi setup
```

The wizard will:
- Ask for your API key
- Save it to `~/.multiagent-rayi/.env`
- Auto-patch your Claude Desktop `claude_desktop_config.json`

### 3. Restart Claude Desktop

Close and reopen Claude Desktop. The 8 tools will appear automatically.

### 4. Use it

In any Claude conversation, you can now say:

> "Use **run-swarm** to build a Python REST API with JWT authentication, unit tests, and documentation."

Claude will orchestrate the full multi-agent pipeline and return combined results.

---

## Manual Configuration (Claude Desktop)

If the wizard didn't work, add this to your `claude_desktop_config.json`:

**Windows:** `%APPDATA%\Claude\claude_desktop_config.json`  
**macOS:** `~/Library/Application Support/Claude/claude_desktop_config.json`  
**Linux:** `~/.config/Claude/claude_desktop_config.json`

```json
{
  "mcpServers": {
    "multiagent-rayi": {
      "command": "multiagent-rayi-mcp",
      "args": [],
      "env": {
        "ANTHROPIC_API_KEY": "your-api-key-here",
        "ANTHROPIC_BASE_URL": "https://api.minimax.io/anthropic",
        "ANTHROPIC_DEFAULT_MODEL": "MiniMax-M2.7"
      }
    }
  }
}
```

For Anthropic Claude models, omit `ANTHROPIC_BASE_URL`.

---

## Available MCP Tools

| Tool | Description | Cost |
|---|---|---|
| `init` | System status: providers, agents, memory | Free |
| `plan` | Decompose a task into agent pipeline | Free |
| `run-swarm` | Execute full multi-agent pipeline | API tokens |
| `spawn-agent` | Run one specific specialist agent | API tokens |
| `assign-task` | Assign task to a named agent | API tokens |
| `save-memory` | Store a note to long-term memory | Free |
| `search-memory` | Search past agent outputs | Free |
| `health-check` | Check API and system status | ~1 token |

---

## Terminal Usage

```bash
# Show execution plan (no tokens spent)
multiagent-rayi plan \
  --title "Build a FastAPI app" \
  --description "REST API with JWT auth, SQLAlchemy, and Alembic migrations"

# Run a full swarm
multiagent-rayi run \
  --title "Build a FastAPI app" \
  --description "REST API with JWT auth, SQLAlchemy, and Alembic migrations" \
  --priority high

# Check system status
multiagent-rayi status

# Start the MCP server manually
multiagent-rayi mcp
```

---

## Environment Variables

Set in `~/.multiagent-rayi/.env` or in your shell:

| Variable | Default | Description |
|---|---|---|
| `ANTHROPIC_API_KEY` | *(required)* | Your API key |
| `ANTHROPIC_BASE_URL` | `https://api.anthropic.com` | API endpoint (change for MiniMax) |
| `ANTHROPIC_DEFAULT_MODEL` | `claude-sonnet-4-6` | Model to use |
| `SWARM_CONCURRENCY` | `4` | Max parallel agents |
| `LOG_LEVEL` | `info` | `debug / info / warning / error` |
| `MULTIAGENT_API_KEYS` | *(empty = no auth)* | MCP auth keys: `admin:key1,user:key2` |

---

## Adding Plugins

Drop a `plugin.py` file into `~/.multiagent-rayi/plugins/my-plugin/`:

```python
from multiagent.plugins.interface import Plugin, PluginContext

class MyPlugin(Plugin):
    name = "my-plugin"
    version = "1.0.0"

    async def setup(self, ctx: PluginContext) -> None:
        # Register a new agent
        ctx.register_agent("my-agent", MyAgent(ctx.default_provider))

        # Add a new MCP tool
        ctx.register_tool("my-tool", "Does something", schema, handler)

        # Subscribe to events
        ctx.register_hook("task.completed", "my-hook", my_handler)
```

Plugins are auto-loaded at startup — no config needed.

---

## Supported AI Providers

This release supports the **Anthropic Messages API** and any proxy that implements the same interface (MiniMax, Azure AI, etc.).

Set `ANTHROPIC_BASE_URL` to point at any compatible endpoint:

```bash
# MiniMax (OpenAI-compatible Anthropic endpoint)
ANTHROPIC_BASE_URL=https://api.minimax.io/anthropic
ANTHROPIC_DEFAULT_MODEL=MiniMax-M2.7

# Real Anthropic API
ANTHROPIC_BASE_URL=        # leave blank
ANTHROPIC_DEFAULT_MODEL=claude-sonnet-4-6
```

---

## License

MIT — see [LICENSE](LICENSE)
