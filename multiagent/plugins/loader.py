"""
plugins/loader.py — discovers and loads plugins from the filesystem.

Plugin discovery:
  1. Scan the configured plugins directory (default: ./plugins/).
  2. For each sub-directory, look for a file named plugin.py.
  3. Import it and find all Plugin subclasses defined inside.
  4. Instantiate each class and call await plugin.setup(ctx).

Plugin directory layout:
  plugins/
    my_plugin/
      plugin.py      ← must contain a class that subclasses Plugin
      __init__.py    ← optional
    another_plugin/
      plugin.py

Future: also load installed Python packages that declare an entry point:
  [project.entry-points."multiagent.plugins"]
  my-plugin = "my_package.plugin:MyPlugin"

The PluginLoader is intentionally simple — it trusts plugins.
Security sandboxing belongs in Phase 10 (federation module).
"""

from __future__ import annotations

import importlib.util
import logging
from pathlib import Path

from .interface import Plugin, PluginContext

log = logging.getLogger(__name__)


class PluginLoader:
    """
    Discovers, loads, and initializes plugins from a directory.

    Usage:
        loader = PluginLoader(plugin_dir="./plugins")
        plugins = await loader.load_all(ctx)
        # ... run the system ...
        await loader.unload_all()
    """

    def __init__(self, plugin_dir: str = "./plugins") -> None:
        self._dir = Path(plugin_dir)
        self._plugins: list[Plugin] = []

    def discover(self) -> list[type[Plugin]]:
        """
        Scan the plugins directory and return all Plugin subclasses found.
        Does NOT instantiate or call setup() — just returns the classes.
        """
        if not self._dir.exists():
            log.debug("PluginLoader: no plugins directory found at %s", self._dir)
            return []

        found: list[type[Plugin]] = []

        for plugin_file in sorted(self._dir.glob("*/plugin.py")):
            try:
                classes = self._load_file(plugin_file)
                found.extend(classes)
            except Exception as exc:
                log.error("PluginLoader: failed to load %s: %s", plugin_file, exc)

        log.info("PluginLoader: discovered %d plugin class(es)", len(found))
        return found

    async def load_all(self, ctx: PluginContext) -> list[Plugin]:
        """
        Discover, instantiate, and initialize all plugins.
        Returns the list of live plugin instances.
        """
        classes = self.discover()
        for cls in classes:
            try:
                plugin = cls()
                await plugin.setup(ctx)
                self._plugins.append(plugin)
                log.info(
                    "Plugin loaded: %s v%s — %s",
                    plugin.name, plugin.version, plugin.description,
                )
            except Exception as exc:
                log.error(
                    "PluginLoader: plugin %s setup() failed: %s",
                    getattr(cls, "name", cls.__name__), exc,
                )
        return self._plugins

    async def unload_all(self) -> None:
        """Call teardown() on all loaded plugins (for graceful shutdown)."""
        for plugin in reversed(self._plugins):
            try:
                await plugin.teardown()
                log.debug("Plugin unloaded: %s", plugin.name)
            except Exception as exc:
                log.warning("Plugin teardown failed for %s: %s", plugin.name, exc)
        self._plugins.clear()

    def loaded(self) -> list[Plugin]:
        return list(self._plugins)

    # ── private ──────────────────────────────────────────────────────────

    def _load_file(self, path: Path) -> list[type[Plugin]]:
        """Import a plugin.py file and return all Plugin subclasses in it."""
        module_name = f"multiagent_plugin_{path.parent.name}"
        spec = importlib.util.spec_from_file_location(module_name, path)
        if spec is None or spec.loader is None:
            raise ImportError(f"Cannot create module spec for {path}")

        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)  # type: ignore[union-attr]

        classes: list[type[Plugin]] = []
        for obj in vars(module).values():
            if (
                isinstance(obj, type)
                and issubclass(obj, Plugin)
                and obj is not Plugin
            ):
                classes.append(obj)
        return classes
