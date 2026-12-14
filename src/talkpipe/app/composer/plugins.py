"""Finding and starting composer plugins.

A plugin is a callable that takes the :class:`~talkpipe.app.composer.api.Composer`
of a window and does what it likes with it: add a pane, add menu actions,
listen for changes, edit the workflow. A package offers one through the
``talkpipe.composer.plugins`` entry-point group::

    [project.entry-points."talkpipe.composer.plugins"]
    my_plugin = "my_package.composer:plugin"

Code that is already running (a test, a module file loaded through Settings)
can call :func:`register` instead. Whatever the callable returns is kept for
as long as the window lives; if it has a ``close()`` method, that is called
when the window closes.

A plugin is Python code running inside the composer with the user's rights.
Only installed packages and files the user chose are loaded.
This module does not import Qt.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from dataclasses import dataclass
from importlib.metadata import entry_points
from typing import Any

from talkpipe.util.constants import COMPOSER_NO_PLUGINS

logger = logging.getLogger(__name__)

GROUP = "talkpipe.composer.plugins"
#: Entry points that name a recipe, or a list of them, for the Recipes tab.
RECIPES_GROUP = "talkpipe.composer.recipes"
#: Set to anything but "", "0" or "false" to start the composer without plugins.
DISABLE_VARIABLE = "TALKPIPE_COMPOSER_NO_PLUGINS"

Plugin = Callable[[Any], Any]


@dataclass
class PluginInfo:
    """One plugin and what became of starting it."""

    name: str
    origin: str = ""
    """The distribution it came from (``package 1.2``), or "registered"."""
    error: str = ""
    """Why it could not be loaded or started; empty when it is running."""
    handle: Any = None
    """What the plugin returned."""


_registered: dict[str, Plugin] = {}


def register(name: str, plugin: Plugin) -> None:
    """Offer ``plugin`` to every composer window opened from now on.

    A window that is already open picks it up the next time it reloads its
    extra modules (Settings, or opening a workflow that names some).
    """
    _registered[name] = plugin


def unregister(name: str) -> None:
    _registered.pop(name, None)


def disabled() -> bool:
    """Whether the ``composer_no_plugins`` setting says to load none: the
    environment variable ``TALKPIPE_COMPOSER_NO_PLUGINS`` as it is now, or
    the key in ``~/.talkpipe.toml``."""
    from talkpipe.util.config import get_config

    value = os.environ.get(DISABLE_VARIABLE)
    if value is None:
        value = get_config(ignore_env=True).get(COMPOSER_NO_PLUGINS, "")
    return str(value).strip().lower() not in ("", "0", "false")


def discover() -> list[tuple[PluginInfo, Plugin | None]]:
    """Every plugin on offer: installed entry points, then registered ones.

    One that cannot be imported is returned with its error and no callable.
    """
    found: list[tuple[PluginInfo, Plugin | None]] = []
    for entry in sorted(entry_points(group=GROUP), key=lambda e: e.name):
        dist = entry.dist
        origin = f"{dist.name} {dist.version}" if dist is not None else ""
        info = PluginInfo(entry.name, origin)
        try:
            loaded = entry.load()
            if not callable(loaded):
                info.error = f"{entry.value} is not callable"
        except Exception as e:  # whatever the plugin's import raises
            info.error = f"could not be imported: {type(e).__name__}: {e}"
        found.append((info, None if info.error else loaded))
    taken = {info.name for info, _ in found}
    for name, plugin in _registered.items():
        if name not in taken:
            found.append((PluginInfo(name, "registered"), plugin))
    return found


def offered_recipes() -> list[tuple[str, Any]]:
    """What the ``talkpipe.composer.recipes`` entry points name, each with
    the entry point it came from: a recipe, or each recipe of a list or
    tuple. Nothing when plugins are disabled; an entry point that cannot be
    imported is logged and left out.
    """
    if disabled():
        return []
    found: list[tuple[str, Any]] = []
    for entry in sorted(entry_points(group=RECIPES_GROUP), key=lambda e: e.name):
        try:
            loaded = entry.load()
        except Exception:  # whatever the package's import raises
            logger.warning(f"Composer recipes {entry.name} failed", exc_info=True)
            continue
        several = loaded if isinstance(loaded, (list, tuple)) else [loaded]
        found.extend((entry.name, recipe) for recipe in several)
    return found


def start(composer: Any, already: list[PluginInfo]) -> list[PluginInfo]:
    """Start every plugin not in ``already`` and return the new records.

    A plugin that raises is recorded with its error; the others start
    regardless, and the composer carries on.
    """
    if disabled():
        return []
    running = {info.name for info in already}
    started: list[PluginInfo] = []
    for info, plugin in discover():
        if info.name in running:
            continue
        if plugin is not None:
            try:
                info.handle = plugin(composer)
            except Exception as e:  # whatever the plugin's own code raises
                logger.warning(f"Composer plugin {info.name} failed", exc_info=True)
                info.error = f"failed to start: {type(e).__name__}: {e}"
        started.append(info)
    return started


def close(plugins: list[PluginInfo]) -> None:
    """Tell every plugin that returned something with ``close()`` to stop."""
    for info in plugins:
        closer = getattr(info.handle, "close", None)
        if callable(closer):
            try:
                closer()
            except Exception:  # a plugin must not stop the window closing
                logger.warning(f"Composer plugin {info.name} failed to close")
