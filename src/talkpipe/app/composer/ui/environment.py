"""The talkpipe configuration in effect, and a way to change it.

talkpipe reads its settings from ``~/.talkpipe.toml`` and from ``TALKPIPE_*``
environment variables, which win over the file. The page of the Settings
window defined here shows both beside what each setting is for, and changes
either: the file for good, an environment variable for this session (the
composer and what it runs, until it is closed).
"""

from __future__ import annotations

import json
import os
import re
import tomllib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from talkpipe.util import constants as keys
from talkpipe.util.config import redact, reset_config

CONFIG_PATH = "~/.talkpipe.toml"
PREFIX = "TALKPIPE_"
USED = "Used by this workflow"
OTHER = "Also set"

ValueKind = Literal["text", "number", "bool"]


@dataclass(frozen=True)
class Setting:
    """A configuration key talkpipe reads, and what is worth knowing of it."""

    key: str
    group: str = OTHER
    about: str = ""
    suggestions: tuple[str, ...] = ()
    kind: ValueKind = "text"
    #: An environment variable read under its own name, by a provider's
    #: library rather than by talkpipe: it cannot be set in the file.
    variable: str = ""


SETTINGS: tuple[Setting, ...] = (
    Setting(
        keys.TALKPIPE_SOURCE,
        "Language models",
        "Which provider llmPrompt and the other model segments use when a "
        "step does not name a source.",
        ("ollama", "openai", "anthropic"),
    ),
    Setting(
        keys.TALKPIPE_MODEL_NAME,
        "Language models",
        "The model those segments use when a step does not name one. It must "
        "be a model the provider above offers (for Ollama: one you have pulled).",
        ("llama3.2",),
    ),
    Setting(
        keys.OLLAMA_SERVER_URL,
        "Language models",
        "Where Ollama runs, when it is not on this machine.",
        ("http://localhost:11434",),
    ),
    Setting(
        keys.TALKPIPE_EMBEDDING_MODEL_SOURCE,
        "Language models",
        "Which provider llmEmbed and the search segments use for embeddings.",
        ("ollama", "openai", "model2vec"),
    ),
    Setting(
        keys.TALKPIPE_EMBEDDING_MODEL_NAME,
        "Language models",
        "The embedding model, when a step does not name one. An index must "
        "be searched with the model it was built with.",
        ("mxbai-embed-large", "nomic-embed-text"),
    ),
    Setting(
        keys.LLM_TIMEOUT,
        "Language models",
        "Seconds to wait for a model's reply before the step fails "
        f"(default {keys.DEFAULT_LLM_TIMEOUT:g}). Raise it for slow local models.",
        ("120", "300", "600"),
        "number",
    ),
    Setting(
        "OPENAI_API_KEY",
        "Language models",
        "The key OpenAI's library signs in with. Read from the environment "
        "only, under this name.",
        variable="OPENAI_API_KEY",
    ),
    Setting(
        "ANTHROPIC_API_KEY",
        "Language models",
        "The key Anthropic's library signs in with. Read from the environment "
        "only, under this name.",
        variable="ANTHROPIC_API_KEY",
    ),
    Setting(
        keys.TYPE_CHECK,
        "Checking and logging",
        "What happens when two steps of a pipeline do not fit: warn "
        "(the default), error (refuse to run) or off.",
        ("warn", "error", "off"),
    ),
    Setting(
        keys.LOGGER_LEVELS,
        "Checking and logging",
        "How much each logger reports, as logger:LEVEL pairs. A run prints "
        "what is logged into the Output tab.",
        ("root:WARNING", "root:INFO", "root:INFO,talkpipe:DEBUG"),
    ),
    Setting(
        keys.LOGGER_FILES,
        "Checking and logging",
        "Files to write logs to, as logger:path pairs.",
        ("talkpipe:talkpipe.log",),
    ),
    Setting(
        keys.USER_AGENT,
        "Data",
        "How downloadURL and the other web segments identify themselves.",
    ),
    Setting(
        keys.RSS_URL, "Data", "The feed the rss source reads when a step names none."
    ),
    Setting(keys.SMTP_SERVER, "Data", "The mail server sendEmail sends through."),
    Setting(keys.SMTP_PORT, "Data", "Its port.", ("587", "465"), "number"),
    Setting(keys.IMAP_SERVER, "Data", "The mail server readEmail reads from."),
    Setting(keys.EMAIL_ADDRESS, "Data", "The account both sign in as."),
    Setting(keys.EMAIL_PASSWORD, "Data", "Its password, or an app password."),
    Setting(keys.SENDER_EMAIL, "Data", "The From address of sent mail."),
    Setting(keys.RECIPIENT_EMAIL, "Data", "Who sendEmail writes to by default."),
    Setting(
        keys.EMAIL_TIMEOUT,
        "Data",
        f"Seconds to wait for a mail server (default {keys.DEFAULT_EMAIL_TIMEOUT:g}).",
        kind="number",
    ),
    Setting(
        keys.MONGO_CONNECTION_STRING,
        "Data",
        "The MongoDB that mongoInsert and mongoSearch connect to.",
        ("mongodb://localhost:27017",),
    ),
    Setting(
        keys.MONGO_TIMEOUT,
        "Data",
        f"Seconds to wait for MongoDB (default {keys.DEFAULT_MONGO_TIMEOUT:g}).",
        kind="number",
    ),
    Setting(
        keys.API_KEY,
        "Serving",
        "The key a served workflow asks callers for when it requires one.",
    ),
    Setting(
        keys.COMPOSER_NO_PLUGINS,
        "Composer",
        "Start the composer without its plugins. Takes effect the next time "
        "the composer starts.",
        ("true", "false"),
        "bool",
    ),
)

_BY_KEY = {setting.key.lower(): setting for setting in SETTINGS}
_CONFIG_REFERENCE = re.compile(r"\$([A-Za-z][A-Za-z0-9_]*)")
_KEY_LINE = re.compile(r"""\s*(?:"([^"]+)"|'([^']+)'|([A-Za-z0-9_-]+))\s*=""")


def setting_for(key: str) -> Setting:
    """What is known of ``key``; a bare :class:`Setting` when nothing is."""
    return _BY_KEY.get(key.lower(), Setting(key))


def is_secret(key: str) -> bool:
    """Whether the key's value is one talkpipe keeps out of its logs."""
    return bool(redact({key: ""})[key])


def variable_name(key: str, environ: Mapping[str, str] | None = None) -> str:
    """The environment variable that sets ``key``.

    talkpipe matches the part after ``TALKPIPE_`` without regard to case, so
    a variable that is already set is found however it was written; a new
    one is written in capitals.
    """
    setting = setting_for(key)
    if setting.variable:
        return setting.variable
    wanted = (PREFIX + key).upper()
    for name in os.environ if environ is None else environ:
        if name.upper() == wanted:
            return name
    return wanted


def used_keys(steps: Iterable[Mapping[str, Any]]) -> list[str]:
    """The configuration keys the workflow's steps refer to as ``$key``."""
    found: dict[str, None] = {}
    for step in steps:
        for value in step.get("params", {}).values():
            match = (
                _CONFIG_REFERENCE.fullmatch(value) if isinstance(value, str) else None
            )
            if match:
                found.setdefault(match.group(1))
    return list(found)


# -- the file ----------------------------------------------------------------


def read_file(path: str | Path = CONFIG_PATH) -> tuple[dict[str, Any], str]:
    """The top-level values of the configuration file, and what is wrong
    with the file ("" when nothing is, or it does not exist)."""
    try:
        text = Path(path).expanduser().read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}, ""
    except OSError as e:
        return {}, f"The file cannot be read: {e}"
    try:
        return tomllib.loads(text), ""
    except tomllib.TOMLDecodeError as e:
        return {}, f"The file is not valid TOML: {e}"


def coerce(key: str, text: str) -> Any:
    """``text`` as the value to store for ``key``: a number or true/false
    where the setting is one, otherwise the text. Raises ``ValueError``."""
    kind = setting_for(key).kind
    stripped = text.strip()
    if kind == "bool":
        if stripped.lower() not in ("true", "false"):
            raise ValueError(f"{key} is true or false.")
        return stripped.lower() == "true"
    if kind == "number":
        try:
            return int(stripped)
        except ValueError:
            try:
                return float(stripped)
            except ValueError:
                raise ValueError(f"{key} takes a number, not {text!r}.") from None
    return text


def _toml_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return repr(value)
    return json.dumps(str(value), ensure_ascii=False)


def _top_level(lines: list[str]) -> tuple[dict[str, int], int]:
    """Where each top-level key is written, by lower-cased key, and the line
    the first table starts on (the end of the top level)."""
    found: dict[str, int] = {}
    for number, line in enumerate(lines):
        if line.lstrip().startswith("["):
            return found, number
        match = _KEY_LINE.match(line)
        if match:
            name = match.group(1) or match.group(2) or match.group(3)
            found.setdefault(name.lower(), number)
    return found, len(lines)


def _edited(text: str, key: str, value: Any, remove: bool) -> str:
    """``text`` with one top-level key set or removed, all else untouched.

    The edit is made on the key's own line, so comments and layout survive.
    The result is parsed and compared with what the change should give;
    anything else (a value spread over several lines, a key written in a
    way this does not recognise) raises ``ValueError`` and nothing is lost.
    """
    try:
        before = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ValueError(
            f"The file is not valid TOML, so it was left alone: {e}"
        ) from e
    lines = text.splitlines()
    where, end = _top_level(lines)
    existing = next((name for name in before if name.lower() == key.lower()), None)
    expected = dict(before)
    if remove:
        if existing is None:
            return text
        expected.pop(existing)
        if key.lower() in where:
            del lines[where[key.lower()]]
    else:
        expected[existing or key] = value
        written = f"{existing or key} = {_toml_value(value)}"
        if key.lower() in where:
            lines[where[key.lower()]] = written
        else:
            # after the last top-level line that says something
            at = end
            while at > 0 and not lines[at - 1].strip():
                at -= 1
            lines.insert(at, written)
    result = "\n".join(lines) + "\n"
    try:
        ok = tomllib.loads(result) == expected
    except tomllib.TOMLDecodeError:
        ok = False
    if not ok:
        raise ValueError(
            f"{key} is written in the file in a way that cannot be changed "
            "from here. Edit the file by hand."
        )
    return result


def set_in_text(text: str, key: str, value: Any) -> str:
    """The configuration ``text`` with ``key = value`` at its top level."""
    return _edited(text, key, value, remove=False)


def remove_from_text(text: str, key: str) -> str:
    """The configuration ``text`` without the top-level ``key``."""
    return _edited(text, key, None, remove=True)


def _rewrite(path: str | Path, key: str, value: Any, remove: bool) -> None:
    target = Path(path).expanduser()
    try:
        text = target.read_text(encoding="utf-8")
    except FileNotFoundError:
        if remove:
            return
        # it may come to hold passwords and keys: readable by its owner only
        handle = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(handle, "w", encoding="utf-8") as f:
            f.write(_edited("", key, value, remove))
    else:
        target.write_text(_edited(text, key, value, remove), encoding="utf-8")
    reset_config()


def save_to_file(key: str, value: Any, path: str | Path = CONFIG_PATH) -> None:
    """Write ``key = value`` to the configuration file, creating it if need
    be. Raises ``ValueError`` or ``OSError``, leaving the file as it was."""
    if setting_for(key).variable:
        raise ValueError(f"{key} is read from the environment only.")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", key):
        raise ValueError(
            f"'{key}' cannot be the name of a setting: use letters, digits and _, "
            "starting with a letter, so that a step can read it as $name."
        )
    _rewrite(path, key, value, remove=False)


def remove_from_file(key: str, path: str | Path = CONFIG_PATH) -> None:
    _rewrite(path, key, None, remove=True)


# -- the session -------------------------------------------------------------


def set_for_session(key: str, value: str) -> str:
    """Set the environment variable for ``key`` in this process, which the
    workflows it runs inherit. Returns the variable's name."""
    name = variable_name(key)
    os.environ[name] = value
    reset_config()
    return name


def clear_for_session(key: str) -> None:
    os.environ.pop(variable_name(key), None)
    reset_config()


# -- what to show --------------------------------------------------------------


@dataclass(frozen=True)
class Row:
    """One setting as the pane lists it."""

    setting: Setting
    group: str
    in_file: Any = None
    in_session: str | None = None

    @property
    def value(self) -> Any:
        """The value in effect: the environment wins over the file."""
        return self.in_file if self.in_session is None else self.in_session

    @property
    def origin(self) -> str:
        if self.in_session is not None:
            return "session, over the file" if self.in_file is not None else "session"
        return "file" if self.in_file is not None else ""


def rows(
    file_values: Mapping[str, Any],
    environ: Mapping[str, str],
    used: Iterable[str] = (),
) -> list[Row]:
    """Every setting to list: those the workflow refers to, those talkpipe
    documents, then whatever else is set in the file or the environment."""
    in_file = {
        name.lower(): value
        for name, value in file_values.items()
        if not isinstance(value, dict)  # a table is not a setting
    }
    in_session = {
        name[len(PREFIX) :].lower(): value
        for name, value in environ.items()
        if name.upper().startswith(PREFIX)
    }
    listed: dict[str, Row] = {}

    def add(key: str, group: str) -> None:
        setting = setting_for(key)
        if setting.key.lower() in listed:
            return
        if setting.variable:
            row = Row(setting, group, None, environ.get(setting.variable))
        else:
            lower = setting.key.lower()
            row = Row(setting, group, in_file.get(lower), in_session.get(lower))
        listed[setting.key.lower()] = row

    for key in used:
        add(key, USED)
    for setting in SETTINGS:
        add(setting.key, setting.group)
    for key in sorted({*in_file, *in_session}):
        add(key, OTHER)
    return list(listed.values())


def shown(key: str, value: Any) -> str:
    """A value as the list shows it: a secret only as being set."""
    if value is None:
        return ""
    return "•••• (set)" if is_secret(key) and str(value) else str(value)


def described(row: Row) -> str:
    """A row's value and where it comes from, as the list shows them."""
    if row.value is None:
        # a key the workflow reads and nothing sets is worth pointing out
        return "not set" if row.group == USED else ""
    return f"{shown(row.setting.key, row.value)}  ({row.origin})"


class EnvironmentPage(QWidget):
    """The settings in effect, and the form that changes the chosen one.

    ``used`` are the configuration keys the open workflow reads, listed
    first. A change takes effect at once; ``say`` is told what was done.
    """

    def __init__(
        self,
        used: Iterable[str] = (),
        path: str | Path | None = None,
        say: Callable[[str], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.path = CONFIG_PATH if path is None else path
        self._used = list(used)
        self._say = say

        self.where = QLabel()
        self.where.setWordWrap(True)
        self.where.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.tree = QTreeWidget()
        # two columns: the pane is a narrow one
        self.tree.setHeaderLabels(["Setting", "In effect"])
        header = self.tree.header()
        header.setStretchLastSection(True)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        self.about = QLabel()
        self.about.setWordWrap(True)
        self.key = QLineEdit()
        self.key.setPlaceholderText("a setting, or a $key of your own")
        self.value = QComboBox()
        self.value.setEditable(True)
        self.session_button = QPushButton("Set for this session")
        self.session_button.setToolTip(
            "Set the environment variable in the composer and what it runs, "
            "until the composer closes"
        )
        self.file_button = QPushButton("Save to file")
        self.file_button.setToolTip("Write it to the configuration file, for good")
        self.unset_button = QPushButton("Clear session value")
        self.remove_button = QPushButton("Remove from file")
        self.message = QLabel()
        self.message.setWordWrap(True)

        form = QGridLayout()
        form.addWidget(QLabel("Setting"), 0, 0)
        form.addWidget(self.key, 0, 1, 1, 2)
        form.addWidget(QLabel("Value"), 1, 0)
        form.addWidget(self.value, 1, 1, 1, 2)
        form.addWidget(self.session_button, 2, 1)
        form.addWidget(self.file_button, 2, 2)
        form.addWidget(self.unset_button, 3, 1)
        form.addWidget(self.remove_button, 3, 2)
        layout = QVBoxLayout(self)
        layout.addWidget(self.where)
        layout.addWidget(self.tree, 1)
        layout.addWidget(self.about)
        layout.addLayout(form)
        layout.addWidget(self.message)

        self.tree.currentItemChanged.connect(self._on_row)
        self.key.textEdited.connect(self._on_key_typed)
        self.session_button.clicked.connect(self.set_for_session)
        self.file_button.clicked.connect(self.save_to_file)
        self.unset_button.clicked.connect(self.clear_for_session)
        self.remove_button.clicked.connect(self.remove_from_file)
        self.reload()

    # -- showing -----------------------------------------------------------

    def rows(self) -> list[Row]:
        values, _problem = read_file(self.path)
        return rows(values, os.environ, self._used)

    def reload(self) -> None:
        """Read the file and the environment again and list what they say."""
        from talkpipe import __version__

        chosen = self.key.text()
        values, problem = read_file(self.path)
        target = Path(self.path).expanduser()
        state = "" if target.exists() else " (not there yet: saving creates it)"
        self.where.setText(
            f"talkpipe {__version__}. File: {target}{state}. Environment "
            f"variables ({PREFIX}…) win over the file."
            + (f"\n{problem}" if problem else "")
        )
        self.tree.clear()
        group_item: QTreeWidgetItem | None = None
        for row in rows(values, os.environ, self._used):
            if group_item is None or group_item.text(0) != row.group:
                group_item = QTreeWidgetItem(self.tree, [row.group])
                group_item.setFirstColumnSpanned(True)
                group_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
                font = group_item.font(0)
                font.setBold(True)
                group_item.setFont(0, font)
            key = row.setting.key
            item = QTreeWidgetItem(group_item, [key, described(row)])
            item.setData(0, Qt.ItemDataRole.UserRole, key)
            item.setToolTip(0, row.setting.about)
            item.setToolTip(1, item.text(1))
            if key.lower() == chosen.lower():
                self.tree.setCurrentItem(item)
        self.tree.expandAll()
        self._show(self.key.text())

    def _on_row(self, item: QTreeWidgetItem | None) -> None:
        key = item.data(0, Qt.ItemDataRole.UserRole) if item is not None else None
        if key:
            self.key.setText(key)
            self._show(key)

    def _on_key_typed(self, text: str) -> None:
        self._show(text.strip())

    def _show(self, key: str) -> None:
        """Fill the form for ``key``: what it is, what it could be set to."""
        setting = setting_for(key)
        row = next(
            (r for r in self.rows() if r.setting.key.lower() == key.lower()), None
        )
        secret = is_secret(key)
        variable = variable_name(key) if key else ""
        about = setting.about or (
            f"Not a setting talkpipe documents. A step can read it as ${key}."
            if key
            else ""
        )
        if key:
            about += f" Environment variable: {variable}."
        self.about.setText(about)
        self.value.clear()
        self.value.addItems(setting.suggestions)
        editor = self.value.lineEdit()
        if editor is not None:
            editor.setEchoMode(
                QLineEdit.EchoMode.PasswordEchoOnEdit
                if secret
                else QLineEdit.EchoMode.Normal
            )
        # a secret that is set is never put on screen: type a new one over it
        hidden = secret or row is None or row.value is None
        self.value.setEditText("" if hidden or row is None else str(row.value))
        self.session_button.setEnabled(bool(key))
        self.file_button.setEnabled(bool(key) and not setting.variable)
        self.unset_button.setEnabled(row is not None and row.in_session is not None)
        self.remove_button.setEnabled(row is not None and row.in_file is not None)

    # -- changing ----------------------------------------------------------

    def _done(self, text: str) -> None:
        self.message.setText(text)
        if self._say is not None:
            self._say(text)
        self.reload()

    def _key(self) -> str:
        return self.key.text().strip()

    def set_for_session(self) -> None:
        key = self._key()
        if not key:
            return
        name = set_for_session(key, self.value.currentText())
        self._done(f"{name} is set until the composer closes.")

    def clear_for_session(self) -> None:
        key = self._key()
        if key:
            clear_for_session(key)
            self._done(f"{variable_name(key)} is no longer set in this session.")

    def save_to_file(self) -> None:
        key = self._key()
        if not key:
            return
        try:
            save_to_file(key, coerce(key, self.value.currentText()), self.path)
        except (ValueError, OSError) as e:
            self.message.setText(str(e))
            return
        self._done(f"Saved {key} to {Path(self.path).expanduser()}.")

    def remove_from_file(self) -> None:
        key = self._key()
        if not key:
            return
        try:
            remove_from_file(key, self.path)
        except (ValueError, OSError) as e:
            self.message.setText(str(e))
            return
        self._done(f"Removed {key} from {Path(self.path).expanduser()}.")
