"""What the composer remembers between sessions, for every workflow."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSettings

_MODULES = "modules"
_RECENT = "recent"
_MY_STEPS = "my_steps"
_MY_ANALYSES = "my_analyses"
_SUGGEST_EXPORT = "suggest_export"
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


def _save(key: str, value: str | list[str]) -> None:
    store = _store()
    store.setValue(key, value)
    store.sync()


def suggest_export() -> bool:
    """Whether a good run brings up the bar that suggests exporting."""
    return str(_store().value(_SUGGEST_EXPORT, "true")).lower() != "false"


def set_suggest_export(on: bool) -> None:
    _save(_SUGGEST_EXPORT, "true" if on else "false")


def my_steps_folder() -> Path:
    """Where the steps the user keeps are: a Python file each."""
    return _folder(_MY_STEPS)


def set_my_steps_folder(path: str | Path) -> None:
    _save(_MY_STEPS, str(path))


def my_analyses_folder() -> Path:
    """Where an export as a folder goes: a folder for each analysis."""
    return _folder(_MY_ANALYSES)


def set_my_analyses_folder(path: str | Path) -> None:
    _save(_MY_ANALYSES, str(path))


def _folder(key: str) -> Path:
    named = _store().value(key, "")
    return Path(str(named)) if named else Path.home() / key
