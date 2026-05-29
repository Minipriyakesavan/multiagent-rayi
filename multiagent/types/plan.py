"""
types/plan.py — defines the execution plan produced by the Decomposer.

A Plan is a directed graph of SubTasks with dependency edges.
The Swarm Scheduler reads the graph and determines execution order.

Why a graph instead of a flat list?
    Real tasks have natural parallelism. For example:
      [1] Planner runs first (no deps)
      [2] Architect and Researcher run in parallel (both depend on [1])
      [3] Coder depends on [2] Architect only
      [4] Tester depends on [3] Coder
      [5] Reviewer and Security run in parallel (both depend on [4])

    A flat list forces sequential execution and wastes time. The graph
    lets the executor find all "ready" nodes (deps satisfied) and launch
    them concurrently.

The dependency graph is expressed through SubTask.depends_on —
a list of sibling SubTask IDs. No separate edge list needed.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field

from .task import SubTask


class PlanStatus(str, Enum):
    DRAFT     = "draft"      # just created by Decomposer
    APPROVED  = "approved"   # (future) human or auto-approved
    EXECUTING = "executing"  # Swarm Executor is running it
    COMPLETED = "completed"  # all SubTasks finished successfully
    FAILED    = "failed"     # one or more SubTasks failed unrecoverably


class Plan(BaseModel):
    """
    The full execution plan for one Task.
    Created by the Decomposer; consumed by the Swarm Executor.
    """
    id: str
    task_id: str              # the parent Task this plan belongs to
    status: PlanStatus = PlanStatus.DRAFT

    # All SubTasks in dependency order.
    # Dependency information is inside SubTask.depends_on.
    steps: list[SubTask] = Field(default_factory=list)

    # High-level description written by the PlannerAgent (Phase 3).
    summary: str = ""

    # Which execution path the Router chose.
    execution_mode: str = "single"  # "single" | "swarm"

    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class PlanStep(BaseModel):
    """
    A lightweight view of one node in the execution graph.
    Used by the Scheduler to track which SubTasks are ready to run.
    """
    sub_task_id: str
    agent_type: str
    depends_on: list[str]  # sub_task_ids that must complete first
    is_ready: bool = False
    is_completed: bool = False
