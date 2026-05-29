"""
swarm/ — parallel multi-agent execution engine.

Public exports:
    from multiagent.swarm import SwarmExecutor, MergedResult
"""

from .executor import SwarmExecutor
from .merger import MergedResult

__all__ = ["SwarmExecutor", "MergedResult"]
