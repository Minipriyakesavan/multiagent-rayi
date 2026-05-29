"""
swarm/scheduler.py — dependency-aware execution ordering.

The scheduler answers one question at each execution step:
  "Which SubTasks are ready to run right now?"

A SubTask is ready when:
  1. It has not been started yet (not in completed_ids or running_ids).
  2. Every task listed in its depends_on is in completed_ids.
     (We include failed steps in completed_ids so the graph never deadlocks
     — downstream agents will see empty/error sibling results.)

Why does the scheduler exist as a separate class?
  It has no side effects and holds no state. Its pure functions make it
  trivial to unit test: given a plan and a set of completed IDs,
  what should run next? This isolation matters when debugging stuck swarms.

Example plan execution with this scheduler:
  Plan:
    planner  (deps: [])
    architect (deps: [planner])
    coder     (deps: [architect])
    tester    (deps: [coder])
    reviewer  (deps: [coder])     ← parallel with tester
    security  (deps: [coder])     ← parallel with tester + reviewer

  Wave 1: get_ready({}, {})       → [planner]
  Wave 2: get_ready({planner}, {})→ [architect]
  Wave 3: get_ready({planner, architect}, {}) → [coder]
  Wave 4: get_ready({planner, architect, coder}, {})
         → [tester, reviewer, security]   ← all three run at once!
"""

from __future__ import annotations

from multiagent.types import Plan, SubTask


class SwarmScheduler:

    def get_ready(
        self,
        plan: Plan,
        completed_ids: set[str],
        running_ids: set[str],
    ) -> list[SubTask]:
        """Return all steps whose deps are satisfied and that haven't started."""
        return [
            step for step in plan.steps
            if (
                step.id not in completed_ids
                and step.id not in running_ids
                and all(dep in completed_ids for dep in step.depends_on)
            )
        ]

    def is_finished(self, plan: Plan, completed_ids: set[str]) -> bool:
        """True when every step in the plan has been processed."""
        return all(step.id in completed_ids for step in plan.steps)

    def has_deadlock(
        self,
        plan: Plan,
        completed_ids: set[str],
        running_ids: set[str],
    ) -> bool:
        """
        True when no steps are running AND no steps are ready to run,
        but the plan is not yet finished.
        This means some remaining steps have deps that will never be satisfied.
        """
        if running_ids:
            return False
        if self.is_finished(plan, completed_ids):
            return False
        ready = self.get_ready(plan, completed_ids, running_ids)
        return len(ready) == 0
