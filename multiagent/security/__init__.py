"""
security/ — authentication, permissions, and federation.

Public exports:
    from multiagent.security import AuthManager, PermissionChecker, FederationManager
"""

from .auth import AuthManager
from .permissions import PermissionChecker, Role
from .federation import FederationManager

__all__ = ["AuthManager", "PermissionChecker", "Role", "FederationManager"]
