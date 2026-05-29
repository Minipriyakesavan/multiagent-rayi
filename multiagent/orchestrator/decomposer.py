"""
orchestrator/decomposer.py — breaks a Task into one or more SubTasks.

Responsibility: analyze the Task's title and description, decide which
specialist agents are needed, create SubTask objects for each, and set
up the dependency graph between them.

Why a separate Decomposer and not just "one agent does everything"?
  - Specialization: a Coder agent is better at code than a Planner.
    Splitting the work means each agent uses a focused prompt and returns
    higher-quality output.
  - Parallelism: once the plan is made, Architect + Researcher can run
    at the same time. A single agent would have to do them sequentially.
  - Observability: you can see exactly which agents ran, in what order,
    and what each one produced.

Phase 2 implementation: rule-based decomposition.
  We use keyword matching and task complexity heuristics to decide which
  agents to include. In Phase 3, the PlannerAgent will take over this
  role and use an LLM to produce the plan.

Dependency model (default pipeline):
  planner → architect → coder → tester → reviewer
                        └─────────────→ security   (parallel with tester)
                                         └→ docs    (parallel with reviewer)
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime

from multiagent.types import Plan, PlanStatus, SubTask, Task, TaskStatus

log = logging.getLogger(__name__)

# ── Keyword → agent mapping ────────────────────────────────────────────────
# If any of these words appear in the task title or description, the
# corresponding agent type is included in the plan.
_KEYWORD_AGENTS: list[tuple[list[str], str]] = [
    (["architect", "design", "structure", "schema", "database", "api"],  "architect"),
    (["code", "implement", "build", "write", "function", "class", "module"], "coder"),
    (["test", "spec", "unit test", "integration", "coverage"],            "tester"),
    (["review", "audit", "check", "quality", "lint"],                     "reviewer"),
    (["security", "auth", "permission", "vulnerability", "encrypt"],      "security"),
    (["document", "readme", "docstring", "explain", "comment"],           "docs"),
]

# How many keywords need to match before we consider the task "complex"
# (i.e., worth running a full pipeline instead of a single agent).
_COMPLEXITY_THRESHOLD = 2


class TaskDecomposer:
    """
    Analyzes a Task and returns a Plan containing one or more SubTasks.

    Single-step tasks → one SubTask assigned to the best-fit agent.
    Multi-step tasks  → a pipeline of SubTasks with dependency edges.
    """

    async def decompose(self, task: Task) -> Plan:
        """
        Produce a Plan from a Task.

        Args:
            task: a validated Task from intake.py

        Returns:
            A Plan with at least one SubTask.
        """
        log.info("Decomposing task: id=%s title=%r", task.id, task.title)

        combined_text = f"{task.title} {task.description}".lower()
        matched_agents = self._detect_agents(combined_text)

        if len(matched_agents) < _COMPLEXITY_THRESHOLD:
            # Simple task — just one generic agent or the single match.
            agent = matched_agents[0] if matched_agents else "coder"
            steps = self._build_single_step(task, agent)
            mode = "single"
            summary = f"Simple task: delegated to {agent} agent."
        else:
            # Complex task — build a full pipeline.
            steps = self._build_pipeline(task, matched_agents)
            mode = "swarm"
            summary = (
                f"Multi-agent pipeline: {len(steps)} steps — "
                + ", ".join(s.agent_type for s in steps)
            )

        plan = Plan(
            id=str(uuid.uuid4()),
            task_id=task.id,
            status=PlanStatus.DRAFT,
            steps=steps,
            summary=summary,
            execution_mode=mode,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )

        log.info(
            "Plan created: id=%s mode=%s steps=%d summary=%r",
            plan.id, plan.execution_mode, len(plan.steps), plan.summary,
        )
        return plan

    # ── private helpers ────────────────────────────────────────────────────

    def _detect_agents(self, text: str) -> list[str]:
        """
        Return agent types whose keywords appear in the task text.
        Always includes "planner" first (it runs before everything else).
        """
        found: list[str] = []
        for keywords, agent in _KEYWORD_AGENTS:
            if any(kw in text for kw in keywords):
                found.append(agent)

        # Planner always leads — it creates the high-level strategy.
        # If it wasn't detected via keywords, add it for complex tasks.
        if "planner" not in found and len(found) >= 1:
            found.insert(0, "planner")

        return found if found else ["coder"]

    def _build_single_step(self, task: Task, agent_type: str) -> list[SubTask]:
        """Create one SubTask with no dependencies."""
        return [
            SubTask(
                id=str(uuid.uuid4()),
                parent_task_id=task.id,
                agent_type=agent_type,
                title=task.title,
                description=task.description,
                status=TaskStatus.PENDING,
                depends_on=[],
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow(),
            )
        ]

    def _build_pipeline(self, task: Task, agent_types: list[str]) -> list[SubTask]:
        """
        Create a list of SubTasks with dependency edges.

        Pipeline rules:
          - Planner (index 0) has no dependencies.
          - Each subsequent step depends on the step before it.
          - Exception: "security" and "docs" are treated as parallel
            with "reviewer" and "tester" respectively, not sequential.

        This gives us a DAG like:
          planner → architect → coder → tester   ← sequential core
                                      └→ security  ← parallel branch
                                        └→ reviewer
                                          └→ docs
        """
        steps: list[SubTask] = []
        prev_id: str | None = None

        # Define which agents can run in parallel with the previous step.
        _parallel_with_prev = {"security", "docs"}

        for agent_type in agent_types:
            sub_id = str(uuid.uuid4())

            # Parallel agents depend on the step before the previous one
            # (they share the dependency of the main pipeline agent).
            if agent_type in _parallel_with_prev and len(steps) >= 2:
                depends_on = [steps[-2].id]
            elif prev_id:
                depends_on = [prev_id]
            else:
                depends_on = []

            step = SubTask(
                id=sub_id,
                parent_task_id=task.id,
                agent_type=agent_type,
                title=f"[{agent_type.upper()}] {task.title}",
                description=self._agent_prompt(agent_type, task.description),
                status=TaskStatus.PENDING,
                depends_on=depends_on,
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow(),
            )
            steps.append(step)
            # Only advance the "main chain" pointer for non-parallel agents.
            if agent_type not in _parallel_with_prev:
                prev_id = sub_id

        return steps

    def _agent_prompt(self, agent_type: str, base_description: str) -> str:
        """Augment the task description with agent-specific instructions."""
        prefixes: dict[str, str] = {
            "planner":    "Create a clear step-by-step plan for:\n",
            "architect":  "Design the architecture and data structures for:\n",
            "coder":      "Implement the following feature:\n",
            "tester":     "Write comprehensive tests for:\n",
            "reviewer":   "Review and suggest improvements for:\n",
            "security":   "Perform a security audit of:\n",
            "docs":       "Write clear documentation for:\n",
        }
        prefix = prefixes.get(agent_type, f"Handle the following as {agent_type}:\n")
        return f"{prefix}{base_description}"
