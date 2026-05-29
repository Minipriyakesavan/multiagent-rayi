"""
test_mcp.py — end-to-end test for multiagent-rayi.
Run: python test_mcp.py
"""
import json, queue, subprocess, sys, threading, time

EXE = r"C:\Users\JAYAMURUGAN\AppData\Local\Programs\Python\Python311\Scripts\multiagent-rayi-mcp.EXE"
TMP = r"C:\Users\JAYAMURUGAN\AppData\Local\Temp"

results = []

def check(name, ok, detail=""):
    mark = "PASS" if ok else "FAIL"
    msg = f"  [{mark}] {name}"
    if detail:
        msg += f"  ({detail})"
    print(msg)
    results.append((name, ok))


# ── MCP session helper ────────────────────────────────────────────────────────

class McpSession:
    def __init__(self):
        self.proc = subprocess.Popen(
            [EXE], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, bufsize=1, cwd=TMP,
        )
        self._q = queue.Queue()
        t = threading.Thread(target=self._reader, daemon=True)
        t.start()
        self._handshake()

    def _reader(self):
        for line in self.proc.stdout:
            line = line.strip()
            if line:
                self._q.put(line)

    def _send(self, obj):
        self.proc.stdin.write(json.dumps(obj) + "\n")
        self.proc.stdin.flush()

    def _recv(self, expected_id, timeout=20):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                d = json.loads(self._q.get(timeout=0.5))
                if d.get("id") == expected_id:
                    return d
            except (queue.Empty, json.JSONDecodeError):
                pass
        return None

    def _handshake(self):
        # MCP requires: initialize -> (wait for response) -> notifications/initialized
        self._send({"jsonrpc": "2.0", "id": 0, "method": "initialize",
                    "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                               "clientInfo": {"name": "test", "version": "1.0"}}})
        self._recv(0, timeout=20)
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})
        time.sleep(0.2)

    def list_tools(self):
        self._send({"jsonrpc": "2.0", "id": 99, "method": "tools/list", "params": {}})
        r = self._recv(99)
        if r:
            return [t["name"] for t in r.get("result", {}).get("tools", [])]
        return []

    def call_tool(self, call_id, name, args):
        self._send({"jsonrpc": "2.0", "id": call_id, "method": "tools/call",
                    "params": {"name": name, "arguments": args}})
        r = self._recv(call_id, timeout=30)
        if r:
            content = r.get("result", {}).get("content", [])
            if content:
                try:
                    return json.loads(content[0]["text"])
                except Exception:
                    return content[0]["text"]
        return None

    def close(self):
        self.proc.terminate()
        try:
            self.proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self.proc.kill()


# ── Tests ─────────────────────────────────────────────────────────────────────

def test_1_handshake_and_tools():
    print("Test 1: MCP protocol handshake + tools/list")
    s = McpSession()
    try:
        tools = s.list_tools()
        check("tools/list returns 8 tools", len(tools) == 8, str(tools))
        expected = {"init", "plan", "run-swarm", "spawn-agent", "assign-task",
                    "save-memory", "search-memory", "health-check"}
        check("all expected tool names present", set(tools) == expected,
              f"got {set(tools)}")
    finally:
        s.close()
    print()


def test_2_health_check():
    print("Test 2: health-check tool")
    s = McpSession()
    try:
        data = s.call_tool(10, "health-check", {})
        check("health-check responds", data is not None, str(data)[:80])
        if data:
            check("status is healthy", data.get("status") == "healthy", data.get("status"))
            check("API provider is OK", data.get("providers", {}).get("anthropic") == "OK")
            check("7+ agents registered", len(data.get("agents", [])) >= 7,
                  f'{len(data.get("agents", []))} agents')
    finally:
        s.close()
    print()


def test_3_plan():
    print("Test 3: plan tool (zero tokens)")
    s = McpSession()
    try:
        data = s.call_tool(20, "plan", {
            "title": "Build a Python auth API",
            "description": "FastAPI with JWT, SQLAlchemy, unit tests, security audit"
        })
        check("plan responds", data is not None, str(data)[:80])
        if data:
            check("has execution steps", data.get("step_count", 0) >= 3,
                  f'{data.get("step_count")} steps')
            check("has summary", bool(data.get("summary")), data.get("summary", "")[:60])
            check("mode is swarm", data.get("execution_mode") == "swarm")
    finally:
        s.close()
    print()


def test_4_memory():
    print("Test 4: save-memory then search-memory")
    s = McpSession()
    try:
        # save
        saved = s.call_tool(30, "save-memory", {
            "title": "Test: Python bcrypt password hashing pattern",
            "content": "Always use bcrypt with work factor >= 12. Never store plaintext passwords.",
            "tags": ["python", "security", "bcrypt"]
        })
        check("save-memory stores entry", saved and saved.get("stored") is True,
              str(saved)[:60] if saved else "no response")

        # search
        found = s.call_tool(31, "search-memory", {
            "query": "python bcrypt password", "limit": 5
        })
        check("search-memory returns results", found and found.get("total_found", 0) >= 1,
              f'{found.get("total_found",0)} results' if found else "no response")
    finally:
        s.close()
    print()


def test_5_real_agent(run_real=False):
    """Optional: runs a real agent (costs tokens). Set run_real=True to enable."""
    print("Test 5: spawn-agent (single real AI call)")
    if not run_real:
        print("  [SKIP] Set run_real=True to enable (uses API tokens)")
        print()
        return

    s = McpSession()
    try:
        data = s.call_tool(40, "spawn-agent", {
            "agent_type": "coder",
            "title": "Python add function",
            "description": "Write a Python function add(a, b) that returns a + b with type hints."
        })
        check("spawn-agent responds", data is not None)
        if data:
            check("success", data.get("success") is True)
            check("output contains Python code", "def add" in data.get("output", ""),
                  data.get("output", "")[:100])
    finally:
        s.close()
    print()


def test_6_cli():
    print("Test 6: CLI commands")
    import os

    for cmd, needle in [
        # --help shows CLI subcommands (setup/mcp/run/plan/status).
        # "run-swarm" is an MCP tool, NOT a CLI subcommand — check for "setup" instead.
        (["multiagent-rayi", "--help"], "setup"),
        (["multiagent-rayi", "status"], "API connection"),
        (["multiagent-rayi", "plan",
          "--title", "Email validator",
          "--description", "Python function to validate email addresses"], "PLANNER"),
    ]:
        r = subprocess.run(cmd, capture_output=True, text=True,
                           cwd=TMP, timeout=20, encoding="utf-8", errors="replace")
        ok = needle in r.stdout
        check(f"  {cmd[1]}", ok, f"found {repr(needle)}" if ok else f"missing {repr(needle)}")
    print()


# ── Run all tests ─────────────────────────────────────────────────────────────

print()
print("=" * 60)
print("  multiagent-rayi  End-to-End Test Suite")
print("=" * 60)
print()

test_1_handshake_and_tools()
test_2_health_check()
test_3_plan()
test_4_memory()
test_5_real_agent(run_real=False)   # change to True to test real AI calls
test_6_cli()

passed = sum(1 for _, ok in results if ok)
total = len(results)
failed_names = [n for n, ok in results if not ok]

print("=" * 60)
print(f"  Results: {passed}/{total} tests passed")
if passed == total:
    print("  ALL PASSED - multiagent-rayi is working correctly")
else:
    print(f"  FAILED: {', '.join(failed_names)}")
print("=" * 60)
sys.exit(0 if passed == total else 1)
