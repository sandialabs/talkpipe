"""What the composer remembers between sessions, for every workflow."""

from __future__ import annotations

from PySide6.QtCore import QSettings

_MODULES = "modules"
_RECENT = "recent"
#: How many files File ▸ Open Recent lists.
RECENT_LIMIT = 10


def _store() -> QSettings:
    # an ini file in the user's configuration directory, on every platform
    return QSettings(
        QSettings.Format.IniFormat,
        QSettings.Scope.UserScope,
        "talkpipe",
        "talkpipe-composer",
    )


def _paths(value: object) -> list[str]:
    if isinstance(value, str):  # a one-item list is stored as a string
        return [value] if value else []
    return [str(v) for v in value if v] if isinstance(value, list) else []


def global_modules() -> list[str]:
    """The global extra module files: loaded whatever project is open."""
    return _paths(_store().value(_MODULES, []))


def set_global_modules(paths: list[str]) -> None:
    _save(_MODULES, paths)


def recent_files() -> list[str]:
    """Workflows and projects opened or saved lately, the latest first."""
    return _paths(_store().value(_RECENT, []))


def add_recent_file(path: str) -> None:
    """Put ``path`` at the top of :func:`recent_files`, keeping at most
    :data:`RECENT_LIMIT`."""
    kept = [p for p in recent_files() if p != path]
    set_recent_files([path, *kept][:RECENT_LIMIT])


def set_recent_files(paths: list[str]) -> None:
    _save(_RECENT, paths)


def _save(key: str, paths: list[str]) -> None:
    store = _store()
    store.setValue(key, list(paths))
    store.sync()
