"""The panel for the selected step: what it takes and emits, and its settings."""

from __future__ import annotations

import html
from collections.abc import Callable, Iterable
from functools import partial
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from talkpipe.app.composer.components import HIDDEN_PARAMS, Component, Param
from talkpipe.app.composer.model import Node
from talkpipe.app.composer.purposes import title_of
from talkpipe.app.composer.script import parse_value, value_text
from talkpipe.app.composer.ui.dialogs import TextDialog
from talkpipe.app.composer.ui.environment import shown
from talkpipe.app.composer.ui.interaction import ask_key
from talkpipe.app.composer.ui.model_choices import MODEL_LISTS, ROLES, sources
from talkpipe.app.composer.ui.palette import suggestion_text
from talkpipe.util.config import get_config


def _is_bool(param: Param) -> bool:
    kinds = {part.strip() for part in param.annotation.split("|")}
    return "bool" in kinds and not kinds & {"str", "int", "float"}


#: Parameters that usually hold several lines get a taller editor.
_LONG_NAMES = ("prompt", "template", "instructions", "message", "expression")


#: What talkpipe's shared parameters mean, for a component whose own
#: documentation does not say.
_USUAL = {
    "field": "Which part of each item this step reads: a field name, or a "
    "path such as rating.score. Empty, or _, means the whole item.",
    "set_as": "Store the result in this field of the incoming item and pass "
    "the whole item on. Empty: the step emits its result alone.",
}


def configured_value(param: Param) -> str | None:
    """What the configuration gives a parameter left empty, as text to
    show (a secret only as being set); None when it gives nothing."""
    if not param.configured_by:
        return None
    # shown() gives "" for a value that is missing or empty
    return shown(param.configured_by, get_config().get(param.configured_by)) or None


def configured_note(params: Iterable[Param]) -> str:
    """One line on the parameters the configuration fills in, or lacks."""
    values = [(p, configured_value(p)) for p in params]
    filled = [p.name for p, value in values if value is not None]
    empty = [
        f"{p.name} ({p.configured_by})"
        for p, value in values
        if p.configured_by and value is None and not p.configured_default
    ]
    parts = []
    if filled:
        parts.append(
            f"{', '.join(filled)}: already set in your settings. "
            "Leave empty to use that, or type a value for this step only."
        )
    if empty:
        parts.append(
            f"{', '.join(empty)}: can be set once for every workflow in "
            "Edit ▸ Settings instead of here."
        )
    return " ".join(parts)


def param_hint(param: Param, note: str = "") -> str:
    """What hovering over a parameter shows: its help, type and default.

    Rich text, so a long description wraps instead of making one wide line.
    """
    about = param.description or _USUAL.get(param.name, "")
    about = html.escape(about or "talkpipe has no description of this parameter.")
    facts = []
    if param.annotation:
        facts.append(f"Type: {html.escape(param.annotation)}")
    if param.default not in ("", "None"):
        facts.append(f"Default: {html.escape(param.default)}")
    if param.required:
        facts.append("Required: the step cannot run without it.")
    if param.configured_by:
        value = configured_value(param)
        if value is not None:
            state = f"now {html.escape(value)}."
        elif param.configured_default:
            state = (
                f"which is not set, so {html.escape(param.configured_default)} is used."
            )
        else:
            state = "which is not set (Edit ▸ Settings)."
        key = html.escape(param.configured_by)
        facts.append(f"Left empty, it is read from the setting {key}, {state}")
    if note:
        facts.append(html.escape(note))
    hint = f"<p><b>{html.escape(param.name)}</b><br>{about}</p>"
    if facts:
        hint += "<p>" + "<br>".join(facts) + "</p>"
    return f"<qt>{hint}</qt>"


def source_first(params: Iterable[Param]) -> list[Param]:
    """``params`` with each source just ahead of its model: which models can
    be chosen depends on the source, so the source is set first."""
    ordered = list(params)
    for source in [
        p for p in ordered if ROLES.get(p.configured_by, ("",))[0] == "source"
    ]:
        key = ROLES[source.configured_by][2]
        model = next((p for p in ordered if p.configured_by == key), None)
        if model is not None and ordered.index(model) < ordered.index(source):
            ordered.remove(source)
            ordered.insert(ordered.index(model), source)
    return ordered


def _names_fields(param: Param) -> bool:
    """The parameter says which field, or fields, of an item to read."""
    return param.name in ("field", "field_list") or (
        param.name != "set_as"
        and param.description.startswith(("The field", "The column"))
    )


def _several(param: Param) -> bool:
    return param.name == "field_list" or "separated by commas" in param.description


def _choices_of_several(param: Param) -> list[str]:
    """What a parameter that takes several of a few words can be, when its
    description lists them: "..., separated by commas: count, sum, sd (sample)"."""
    _, found, listed = param.description.partition("separated by commas: ")
    names = [name.split(" (")[0].strip() for name in listed.split(",")]
    return names if found and all(n.isidentifier() for n in names) else []


def _is_long(param: Param) -> bool:
    return any(word in param.name.lower() for word in _LONG_NAMES)


class ParamText(QWidget):
    """A text parameter: one line or several, with a button to edit it large.

    ``changed`` fires on every keystroke, ``finished`` when the field is left
    or Enter is pressed in a one-line field.
    """

    changed = Signal()
    finished = Signal()

    def __init__(
        self,
        name: str,
        text: str,
        placeholder: str,
        long: bool,
        format: str = "",
        step_id: str = "",
    ) -> None:
        super().__init__()
        self.name = name
        self.step_id = step_id
        self.edit: QLineEdit | QPlainTextEdit
        if long or "\n" in text:
            box = QPlainTextEdit()
            box.setPlainText(text)
            box.setTabChangesFocus(True)
            box.setFixedHeight(84)
            box.textChanged.connect(self.changed)
            self.edit = box
        else:
            line = QLineEdit(text)
            line.textChanged.connect(lambda _text: self.changed.emit())
            line.editingFinished.connect(self.finished)
            self.edit = line
        self.edit.setPlaceholderText(placeholder)
        self.expand = QToolButton()
        self.expand.setText("⤢")
        self.expand.setToolTip("Edit this value in a large window")
        self.expand.clicked.connect(self.edit_large)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        row.addWidget(self.edit, 1)
        #: What a path or a web address can be set to without typing it.
        self.choices: dict[str, QAction] = {}
        if format in ("path", "url"):
            row.addWidget(self._chooser(format), 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(self.expand, 0, Qt.AlignmentFlag.AlignTop)
        self._row = row
        self.setFocusProxy(self.edit)

    def _chooser(self, format: str) -> QToolButton:
        button = QToolButton()
        button.setText("…")
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(button)
        if format == "path":
            button.setToolTip("Choose a file or folder, or have it asked at each run")
            self.choices["file"] = menu.addAction("Choose a file…", self.choose_file)
            self.choices["folder"] = menu.addAction(
                "Choose a folder…", self.choose_folder
            )
            menu.addSeparator()
            entries = [
                ("open", "Ask each run: a file to open"),
                ("save", "Ask each run: where to save"),
                ("folder", "Ask each run: a folder"),
            ]
        else:
            button.setToolTip("Have the address asked at each run")
            entries = [("url", "Ask each run")]
        for kind, text in entries:
            action = menu.addAction(text)
            action.triggered.connect(
                lambda _checked=False, kind=kind: self._set(
                    ask_key(kind, self.name, self.step_id)
                )
            )
            self.choices[f"ask_{kind}"] = action
        button.setMenu(menu)
        return button

    def add_list(self, tip: str) -> QMenu:
        """A button beside the field that opens a list to choose from; the
        caller fills the menu returned."""
        button = QToolButton()
        button.setText("▾")
        # the text is the arrow: Qt would draw a second one for the menu
        button.setStyleSheet("QToolButton::menu-indicator { image: none; }")
        button.setToolTip(tip)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(button)
        button.setMenu(menu)
        self._row.insertWidget(1, button, 0, Qt.AlignmentFlag.AlignTop)
        return menu

    def _set(self, text: str) -> None:
        if text:
            self.setText(text)
            self.finished.emit()

    def choose_file(self) -> None:
        # any name will do: the step may be the one that writes the file
        path, _ = QFileDialog.getSaveFileName(
            self.window(),
            f"A file for {self.name}",
            self.text(),
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        self._set(path)

    def choose_folder(self) -> None:
        self._set(
            QFileDialog.getExistingDirectory(
                self.window(), f"A folder for {self.name}", self.text()
            )
        )

    def text(self) -> str:
        if isinstance(self.edit, QPlainTextEdit):
            return self.edit.toPlainText()
        return self.edit.text()

    def setText(self, text: str) -> None:
        if isinstance(self.edit, QPlainTextEdit):
            self.edit.setPlainText(text)
        else:
            # a one-line field cannot show line breaks: keep them anyway
            self.edit.setText(text)

    def edit_large(self) -> None:
        self.dialog = dialog = TextDialog(self.name, self.text(), self.window())
        dialog.accepted.connect(lambda: self._take(dialog.text()))
        dialog.open()

    def _take(self, text: str) -> None:
        if "\n" in text and isinstance(self.edit, QLineEdit):
            # the value outgrew its one-line field
            self.grow.emit(text)
            return
        self.setText(text)
        self.finished.emit()

    #: A one-line field was given several lines: the form must rebuild it.
    grow = Signal(str)


class Inspector(QWidget):
    """Shows one step or loop frame. Editing a field updates it and says so.

    A variable's one field is its name and a loop's is its count; a fork has
    the parameters the installed talkpipe acts on, if any.
    """

    #: A parameter of the shown node changed.
    params_changed = Signal()
    #: The field being typed in was left: the next change is a new edit.
    editing_finished = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.node: Node | None = None
        self.component: Component | None = None
        self.editors: dict[str, QWidget] = {}
        #: (step, parameter) being typed into when ``params_changed`` fires,
        #: so a run of keystrokes can be undone as one change; else None.
        self.typing: tuple[str, str] | None = None
        #: The columns of the rows a step receives, by its id; set by the window.
        self.columns_of: Callable[[str], list[str]] = lambda _node_id: []
        self._annotations: dict[str, str] = {}
        self._suggestion: dict[str, Any] = {}
        #: The lists of sources and models in the form, by parameter name.
        self.lists: dict[str, QMenu] = {}
        self.lists_of_columns: dict[str, QMenu] = {}
        MODEL_LISTS.listed.connect(self._fill_lists)

        self.title = QLabel()
        self.title.setObjectName("title")
        #: The name scripts have for the step, under what it is called here.
        self.real_name = QLabel()
        self.real_name.setObjectName("realName")
        self.real_name.setWordWrap(True)
        self.real_name.setTextFormat(Qt.TextFormat.RichText)
        self.real_name.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.real_name.setToolTip("Scripts, Python and the documentation use this name")
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setObjectName("muted")
        self.types = QLabel()
        self.types.setWordWrap(True)
        self.types.setTextFormat(Qt.TextFormat.RichText)
        self.types.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.issues = QLabel()
        self.issues.setObjectName("issue")
        self.issues.setWordWrap(True)
        self.suggest = QPushButton()
        self.suggest.setObjectName("suggest")
        self.suggest.clicked.connect(self.apply_suggestion)

        self.form_host = QWidget()
        self.form = QFormLayout(self.form_host)
        self.form.setContentsMargins(0, 0, 0, 0)
        self.form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow
        )
        # each field under its name: beside it, a long parameter name pushed
        # the field past the edge of the panel, where it was cut off
        self.form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)

        inner = QWidget()
        column = QVBoxLayout(inner)
        column.setContentsMargins(8, 8, 8, 8)
        for widget in (
            self.title,
            self.real_name,
            self.summary,
            self.types,
            self.issues,
            self.suggest,
        ):
            column.addWidget(widget)
        rule = QFrame()
        rule.setFrameShape(QFrame.Shape.HLine)
        column.addWidget(rule)
        self.params_title = QLabel("<b>Parameters</b>")
        column.addWidget(self.params_title)
        self.configured = QLabel()
        self.configured.setObjectName("muted")
        self.configured.setWordWrap(True)
        column.addWidget(self.configured)
        column.addWidget(self.form_host)
        column.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(inner)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(scroll)
        self.show_node(None, None)

    # -- showing -----------------------------------------------------------

    def show_node(self, node: Node | None, component: Component | None) -> None:
        """Rebuild the form for ``node`` (or the empty state for None)."""
        self.node, self.component = node, component
        while self.form.rowCount():
            self.form.removeRow(0)
        self.editors = {}
        self.lists = {}
        self._annotations = {}
        for widget in (self.types, self.params_title, self.form_host):
            widget.setVisible(node is not None)
        for widget in (self.issues, self.suggest, self.configured):
            widget.setVisible(False)
        named = node is not None and node.kind in ("source", "segment")
        self.real_name.setVisible(named)
        if node is None:
            self.title.setText("Nothing selected")
            self.summary.setText(
                "Click a step on the canvas to set its parameters and see "
                "what it receives and emits."
            )
            return
        self.title.setText(
            {
                "variable": f"@{node.name}  ·  variable",
                "fork": "fork",
                "loop": "Loop",
            }.get(node.kind, title_of(node.name, node.kind))
        )
        self.real_name.setText(
            f"<code><b>{html.escape(node.name)}</b></code> &nbsp;is this "
            f"{node.kind}'s name in scripts"
        )
        if component is None:
            self.summary.setText(
                "There is no step of this name here, so the workflow will not run. If "
                "it was one of My steps and you deleted it, put its file back from the "
                "trash. If someone sent you the workflow, ask them to export it as a "
                "Python module: its .zip has their steps too. If a plugin has it, "
                "install that."
            )
            self.params_title.setVisible(False)
            return
        self.summary.setText(component.summary or "No description.")
        # a parameter the step carries but the component does not take (a
        # typo in a pasted script, say) gets a row too, so it can be cleared
        strays = [
            Param(name)
            for name in node.params
            if component.param(name) is None and name not in HIDDEN_PARAMS
        ]
        self.params_title.setVisible(bool(component.params or strays))
        # what the user need not type: the settings already say it
        note = configured_note(p for p in component.params if p.name not in node.params)
        self.configured.setText(note)
        self.configured.setVisible(bool(note))
        for param in (*source_first(component.params), *strays):
            editor = self._editor_for(param, self._value(param.name))
            label = QLabel(param.name)
            tip = param_hint(param)
            # a component that takes **kwargs accepts any name
            if param.required:
                label.setText(f"{param.name}  (required)")
            if param in strays and not component.accepts_extra:
                label.setText(f"{param.name}  (not a parameter of {node.name})")
                label.setObjectName("stray")
                tip = (
                    f"{node.name} does not take a parameter called "
                    f"{param.name}. Clear the field to remove it."
                )
            self._annotations[param.name] = param.annotation
            label.setToolTip(tip)
            editor.setToolTip(tip)
            # the hint shows wherever the pointer rests on the row: Qt asks
            # the field itself, not the widget around it, on some platforms
            for inner in editor.findChildren(QWidget):
                if not inner.toolTip():
                    inner.setToolTip(tip)
            # a floor, so a long form scrolls instead of squeezing its rows
            editor.setMinimumHeight(28)
            self.form.addRow(label, editor)
            self.editors[param.name] = editor

    def _editor_for(self, param: Param, value: Any) -> QWidget:
        default = param.default if param.default not in ("", "None") else ""
        if _is_bool(param):
            box = QComboBox()
            box.addItem(f"default ({default})" if default else "default", None)
            box.addItem("True", True)
            box.addItem("False", False)
            box.setCurrentIndex(0 if value is None else (1 if value else 2))
            box.currentIndexChanged.connect(
                lambda _i, name=param.name, b=box: self._store(name, b.currentData())
            )
            return box
        configured = configured_value(param)
        if configured is not None:
            placeholder = f"{configured}  (from settings)"
        elif default or param.configured_default:
            placeholder = f"default: {default or param.configured_default}"
        else:
            placeholder = "required" if param.required else "not set"
        field = ParamText(
            param.name,
            value_text(value),
            placeholder,
            _is_long(param),
            param.format,
            self.node.id if self.node is not None else "",
        )
        field.changed.connect(lambda p=param, f=field: self._typed(p, f))
        field.finished.connect(self.editing_finished)
        field.grow.connect(lambda text, p=param: self._grow(p, text))
        if several := _choices_of_several(param):
            menu = field.add_list("Choose from what it can be")
            menu.aboutToShow.connect(
                lambda p=param, m=menu, c=several: self._fill_several(p, m, c)
            )
            self.lists_of_columns[param.name] = menu
        elif param.choices:
            menu = field.add_list("Choose from what it can be")
            for choice in param.choices:
                menu.addAction(choice, partial(self.set_value, param.name, choice))
        elif _names_fields(param) and self.node is not None:
            menu = field.add_list("Choose a field")
            menu.aboutToShow.connect(lambda p=param, m=menu: self._fill_columns(p, m))
            self.lists_of_columns[param.name] = menu
        if param.configured_by in ROLES and not _is_long(param):
            what = ROLES[param.configured_by][0]
            menu = field.add_list(f"Choose a {what} from a list")
            menu.aboutToShow.connect(lambda p=param: self._fill_list(p))
            self.lists[param.name] = menu
        return field

    def _fill_columns(self, param: Param, menu: QMenu) -> None:
        """The columns there are, a tick on the ones chosen; where a step
        takes several, choosing one adds it to or takes it out of the list."""
        menu.clear()
        node = self.node
        columns = self.columns_of(node.id) if node is not None else []
        if not columns:
            menu.addAction("Run the steps before it once to see the fields")
            menu.actions()[0].setEnabled(False)
            return
        self._fill_several(param, menu, columns)

    def _fill_several(self, param: Param, menu: QMenu, columns: list[str]) -> None:
        menu.clear()
        name = param.name
        now = self._value(name)
        if now is None and not _names_fields(param):
            now = param.default.strip("'\"")
        chosen = [c.strip() for c in str(now or "").split(",")]
        for column in columns:
            action = menu.addAction(column)
            action.setCheckable(True)
            action.setChecked(column in chosen)
            wanted = column
            if _several(param):
                kept = [c for c in chosen if c and c != column]
                wanted = ",".join(kept if column in chosen else [*kept, column])
            action.triggered.connect(
                lambda _=False, text=wanted: self.set_value(name, text)
            )

    # -- choosing a source or a model from a list --------------------------

    def _partner(self, param: Param) -> Param | None:
        """The source parameter of a model parameter, and the reverse."""
        key = ROLES[param.configured_by][2]
        params = self.component.params if self.component is not None else ()
        return next((p for p in params if p.configured_by == key), None)

    def _source_of(self, param: Param) -> str:
        """The source a model parameter's step will use: the one set on the
        step, else the one in the settings, else none."""
        partner = self._partner(param)
        if partner is None:
            return ""
        value = self._value(partner.name) or get_config().get(partner.configured_by)
        return str(value) if value else ""

    def _fill_lists(self, *_listed: str) -> None:
        for name in self.lists:
            param = self.component.param(name) if self.component else None
            if param is not None:
                self._fill_list(param)

    def _fill_list(self, param: Param) -> None:
        """Fill a parameter's list with what can be chosen now. A list of
        models that cannot be had says why; the field still takes any name."""
        menu = self.lists[param.name]
        menu.clear()
        what, kind, _partner = ROLES[param.configured_by]
        if what == "source":
            for name in sources(kind):
                menu.addAction(name, partial(self._choose, param, name))
            return
        source = self._source_of(param)
        of = f"of {source}" if source else "of every source"
        models = MODEL_LISTS.get(source, kind)
        if models is None:
            note = f"Looking for the models {of}…"
        elif isinstance(models, str):
            note = f"Could not list the models {of}: {models}"
        elif not models:
            note = f"No list of the models {of} is available."
        else:
            note = ""
            for owner, model in models:
                menu.addAction(
                    model if source else f"{model}  ({owner})",
                    partial(self._choose, param, model, owner),
                )
        if note:
            if len(note) > 150:
                note = note[:150] + "…"
            menu.addAction(note).setEnabled(False)
            menu.addAction("Type the name in the field instead.").setEnabled(False)
        if models is not None:
            menu.addSeparator()
            menu.addAction("Look again", lambda: self._look_again(param))

    def _look_again(self, param: Param) -> None:
        # the list is filled afresh the next time it opens: clearing it now
        # would delete the entry that was just clicked
        MODEL_LISTS.forget(self._source_of(param), ROLES[param.configured_by][1])

    def _choose(self, param: Param, value: str, source: str = "") -> None:
        """Set a parameter from its list. A model chosen while no source is
        set anywhere brings its source with it."""
        partner = self._partner(param)
        if source and partner is not None and not self._source_of(param):
            self.set_value(partner.name, source)
        self.set_value(param.name, value)

    def _typed(self, param: Param, field: ParamText) -> None:
        """Every keystroke is stored, so the script follows what is typed."""
        if self.node is None:
            return
        self.typing = (self.node.id, param.name)
        try:
            self._store(param.name, parse_value(field.text(), param.annotation))
        finally:
            self.typing = None

    def _grow(self, param: Param, text: str) -> None:
        self._store(param.name, parse_value(text, param.annotation))
        self.show_node(self.node, self.component)
        self.editing_finished.emit()

    def _value(self, name: str) -> Any:
        if self.node is None:
            return None
        if self.node.kind == "variable" and name == "name":
            return self.node.name or None
        return self.node.params.get(name)

    def _store(self, name: str, value: Any) -> None:
        if self.node is None:
            return
        if self.node.kind == "variable" and name == "name":
            # typed with or without its @
            written = "" if value is None else str(value).lstrip("@")
            if written != self.node.name:
                self.node.name = written
                self.title.setText(f"@{written}  ·  variable")
                self.params_changed.emit()
            return
        before = self.node.params.get(name)
        if value is None:
            self.node.params.pop(name, None)
        else:
            self.node.params[name] = value
        if before != value or type(before) is not type(value):
            self.params_changed.emit()

    def commit(self) -> None:
        """Store what has been typed but not yet confirmed.

        A text field stores its value when it loses focus or Enter is
        pressed; toolbar buttons and shortcuts do neither.
        """
        for name, editor in list(self.editors.items()):
            if isinstance(editor, ParamText):
                self._store(name, parse_value(editor.text(), self._annotations[name]))
        self.editing_finished.emit()

    def set_value(self, name: str, text: str) -> None:
        """Type ``text`` into a parameter's editor, as a user would."""
        editor = self.editors[name]
        if isinstance(editor, QComboBox):
            editor.setCurrentIndex(max(editor.findText(text), 0))
        elif isinstance(editor, ParamText):
            editor.setText(text)
            editor.finished.emit()

    # -- types, problems and suggestions -----------------------------------

    def show_types(
        self,
        receives: str,
        emits: str,
        issues: list[str],
        suggestion: dict[str, Any] | None = None,
    ) -> None:
        """Fill in what flows in and out of the shown node."""
        if self.node is None:
            return
        rows = []
        kind = self.node.kind
        # a variable that starts a pipeline receives nothing
        if kind in ("segment", "fork") or (kind == "variable" and receives):
            rows.append(("Receives", receives or "not known"))
            if self.component is not None and self.component.declared:
                rows.append(("Needs", self.component.requires))
        if kind != "loop":
            rows.append(("Emits", emits or "not known"))
        self.types.setVisible(bool(rows))
        self.types.setText(
            "<table>"
            + "".join(
                f'<tr><td style="color:#6b7280;padding-right:8px">{label}</td>'
                f"<td>{html.escape(text)}</td></tr>"
                for label, text in rows
            )
            + "</table>"
        )
        self.issues.setVisible(bool(issues))
        self.issues.setText("\n\n".join(issues))
        self._suggestion = pending = {
            name: value
            for name, value in (suggestion or {}).items()
            if self.node.params.get(name) != value
        }
        self.suggest.setVisible(bool(pending))
        if pending:
            self.suggest.setText(f"Use {suggestion_text(pending)}")
            self.suggest.setToolTip(
                "talkpipe suggests this so the step reads the right part of "
                "what it receives."
            )

    def apply_suggestion(self) -> None:
        if self.node is None or not self._suggestion:
            return
        self.node.params.update(self._suggestion)
        self._suggestion = {}
        self.show_node(self.node, self.component)
        self.params_changed.emit()
