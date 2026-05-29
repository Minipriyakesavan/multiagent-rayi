"""
plugins/ — extensibility layer.

Public exports:
    from multiagent.plugins import Plugin, PluginContext, PluginLoader
"""

from .interface import Plugin, PluginContext
from .loader import PluginLoader

__all__ = ["Plugin", "PluginContext", "PluginLoader"]
