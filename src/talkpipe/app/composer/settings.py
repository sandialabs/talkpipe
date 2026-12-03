"""What the composer remembers between sessions, for every workflow."""

from __future__ import annotations

from PySide6.QtCore import QSettings

_MODULES = "modules"


def _store() -> QSettings:
    # an ini file in the user's configuration directory, on every platform
    return QSettings(
        QSettings.Format.IniFormat,
        QSettings.Scope.UserScope,
        "talkpipe",
        "talkpipe-composer",
    )


def global_modules() -> list[str]:
    """Extra module files loaded for every workflow."""
    value = _store().value(_MODULES, [])
    if isinstance(value, str):  # a one-item list is stored as a string
        return [value] if value else []
    return [str(v) for v in value if v] if isinstance(value, list) else []


def set_global_modules(paths: list[str]) -> None:
    store = _store()
    store.setValue(_MODULES, list(paths))
    store.sync()
