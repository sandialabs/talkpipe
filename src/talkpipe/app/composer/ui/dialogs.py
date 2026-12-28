"""The settings windows: talkpipe's configuration, extra modules and the
served form."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from talkpipe.app.composer.settings import suggest_export
from talkpipe.app.composer.ui.environment import EnvironmentPage

MODULE_FILTER = "Python files (*.py);;All files (*)"
MODULE_HELP = (
    "A module is a Python file that registers its own sources and segments "
    "with talkpipe (the same file you would pass to --load-module). It is "
    "run as code, here and in every Run and Serve."
)
FIELD_TYPES = ("text", "textarea", "number", "select", "checkbox", "date", "email")
_COLUMNS = ("Name", "Label", "Type", "Required", "Placeholder", "Options")


def _buttons(dialog: QDialog, ok_text: str = "") -> QDialogButtonBox:
    box = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
    )
    if ok_text:
        box.button(QDialogButtonBox.StandardButton.Ok).setText(ok_text)
    box.accepted.connect(dialog.accept)
    box.rejected.connect(dialog.reject)
    return box


def _note(text: str, style: str = "muted") -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setObjectName(style)
    return label


def _button(text: str, slot: Callable[[], object]) -> QPushButton:
    button = QPushButton(text)
    button.clicked.connect(slot)
    return button


def _non_empty(values: dict[str, Any]) -> dict[str, Any]:
    """``values`` without the empty ones."""
    return {key: value for key, value in values.items() if value}


def with_ending(parent: QWidget, chosen: str, ending: str) -> str:
    """The path chosen in a Save window, with ``ending`` when the name typed
    has none. The window asked about the name as typed, so this asks before a
    file of the whole name is replaced. Empty when the user cancels."""
    if not chosen or "." in Path(chosen).name:
        return chosen
    whole = chosen + ending
    if Path(whole).exists():
        answer = QMessageBox.question(
            parent,
            "Replace it?",
            f"{Path(whole).name} already exists. Do you want to replace it?",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return ""
    return whole


class ModuleList(QWidget):
    """A list of module files with Add and Remove."""

    def __init__(self, paths: list[str] | None = None) -> None:
        super().__init__()
        self.list = QListWidget()
        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText(
            "Path to a module file, e.g. ~/my_segments.py"
        )
        self.path_edit.returnPressed.connect(self.add_typed)
        row = QHBoxLayout()
        row.addWidget(self.path_edit, 1)
        row.addWidget(_button("Add", self.add_typed))
        row.addWidget(_button("Browse…", self.browse))
        row.addWidget(_button("Remove", self.remove_selected))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.list, 1)
        layout.addLayout(row)
        self.set_paths(paths or [])

    def paths(self) -> list[str]:
        return [self.list.item(i).text() for i in range(self.list.count())]

    def set_paths(self, paths: list[str]) -> None:
        self.list.clear()
        for path in paths:
            self.add(path)

    def add(self, path: str) -> None:
        path = path.strip()
        if path and path not in self.paths():
            self.list.addItem(path)

    def add_typed(self) -> None:
        self.add(self.path_edit.text())
        self.path_edit.clear()

    def browse(self) -> None:
        chosen, _ = QFileDialog.getOpenFileNames(
            self, "Choose module files", "", MODULE_FILTER
        )
        for path in chosen:
            self.add(path)

    def remove_selected(self) -> None:
        for item in self.list.selectedItems():
            self.list.takeItem(self.list.row(item))


class _ModulesDialog(QDialog):
    """A dialog with a module list, where a path typed but not yet added
    counts."""

    modules: ModuleList

    def accept(self) -> None:
        self.modules.add_typed()
        super().accept()


class SettingsDialog(_ModulesDialog):
    """Settings that apply to every workflow: talkpipe's configuration, and
    the extra modules the composer loads."""

    def __init__(
        self,
        modules: list[str],
        parent: QWidget | None = None,
        used_keys: Iterable[str] = (),
        config_path: str | Path | None = None,
        say: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.resize(760, 620)
        layout = QVBoxLayout(self)
        self.pages = QTabWidget()
        layout.addWidget(self.pages, 1)

        configuration = QWidget()
        page = QVBoxLayout(configuration)
        page.addWidget(
            _note(
                "What talkpipe runs with: which models, where they are, "
                "timeouts, logging, and any key a workflow reads as $key. "
                "A change here takes effect at once, whether or not this "
                "window is then cancelled."
            )
        )
        self.environment = EnvironmentPage(used_keys, config_path, say)
        page.addWidget(self.environment, 1)
        self.pages.addTab(configuration, "TalkPipe configuration")

        extra = QWidget()
        page = QVBoxLayout(extra)
        page.addWidget(QLabel("<b>Global extra modules</b>"))
        page.addWidget(
            _note(
                MODULE_HELP + " The ones listed here are global: their "
                "components appear in the component list whatever project "
                "is open. A project's own are in the Modules panel."
            )
        )
        self.modules = ModuleList(modules)
        page.addWidget(self.modules, 1)
        self.pages.addTab(extra, "Extra modules")

        composer = QWidget()
        page = QVBoxLayout(composer)
        self.suggest_export = QCheckBox("After a run, suggest exporting the workflow")
        self.suggest_export.setChecked(suggest_export())
        page.addWidget(self.suggest_export)
        page.addWidget(
            _note(
                "The bar above the canvas. Export… at the top right is there "
                "either way."
            )
        )
        page.addStretch(1)
        self.pages.addTab(composer, "Composer")
        layout.addWidget(_buttons(self))

    def accept(self) -> None:
        """OK with a value typed and not saved asks what to do with it."""
        page = self.environment
        if key := page.unsaved():
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Question)
            box.setWindowTitle("Save what you typed?")
            box.setText(f"The value you typed for {key} is not saved yet.")
            save = box.addButton("Save it", QMessageBox.ButtonRole.AcceptRole)
            leave = box.addButton("Do not save", QMessageBox.ButtonRole.DestructiveRole)
            box.addButton(QMessageBox.StandardButton.Cancel)
            box.setDefaultButton(save)
            box.exec()
            if box.clickedButton() is save:
                if page.file_button.isEnabled():
                    page.save_to_file()
                else:  # a key that only the environment can hold
                    page.set_for_session()
                if page.unsaved():  # it says why under the form
                    return
            elif box.clickedButton() is not leave:
                return
        super().accept()


class RunConfigDialog(_ModulesDialog):
    """Run with config: the extra modules this project needs."""

    def __init__(
        self, modules: list[str], everywhere: list[str], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Run with Config")
        self.resize(620, 400)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("<b>Extra modules for this project</b>"))
        layout.addWidget(
            _note(
                MODULE_HELP + " The list is saved with the project (File ▸ "
                "Save Project) and used by every open workflow from now on."
            )
        )
        self.modules = ModuleList(modules)
        layout.addWidget(self.modules, 1)
        if everywhere:
            layout.addWidget(
                _note(
                    "Also loaded, from Edit ▸ Settings (global): "
                    + ", ".join(everywhere)
                )
            )
        layout.addWidget(_buttons(self, "Run"))


class ServeSettingsDialog(QDialog):
    """The form a served workflow shows, and what it displays back."""

    def __init__(
        self,
        settings: dict[str, Any],
        suggested_fields: list[str],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Serve Settings")
        self.resize(780, 460)
        self._suggested = suggested_fields
        layout = QVBoxLayout(self)
        layout.addWidget(
            _note(
                "Each submitted form reaches the workflow as one item with a "
                "value per field, so the first step reads a field by its Name "
                '(for example field="query"). With no fields listed here the '
                "form has the fields the first step reads, or a single "
                '"prompt" field.'
            )
        )
        top = QFormLayout()
        self.title = QLineEdit(str(settings.get("title", "")))
        self.title.setPlaceholderText("Page title (optional)")
        self.display = QLineEdit(str(settings.get("display_property", "")))
        self.display.setPlaceholderText(
            "Field shown as the user's message in the page (optional)"
        )
        top.addRow("Title", self.title)
        top.addRow("Display field", self.display)
        layout.addLayout(top)

        self.table = QTableWidget(0, len(_COLUMNS))
        self.table.setHorizontalHeaderLabels(list(_COLUMNS))
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().setVisible(False)
        for column, width in ((0, 120), (1, 140), (4, 160)):
            self.table.setColumnWidth(column, width)
        layout.addWidget(self.table, 1)
        for raw in settings.get("fields", []):
            if isinstance(raw, dict):
                self.add_field(raw)

        row = QHBoxLayout()
        row.addWidget(_button("Add field", lambda: self.add_field({})))
        row.addWidget(_button("Remove field", self.remove_field))
        self.suggest = _button("Use the fields the workflow reads", self.use_suggested)
        self.suggest.setEnabled(bool(suggested_fields))
        self.suggest.setToolTip(
            ", ".join(suggested_fields)
            if suggested_fields
            else "The first step does not name a field to read"
        )
        row.addWidget(self.suggest)
        row.addStretch(1)
        layout.addLayout(row)
        self.problem = _note("", "issue")
        self.problem.setVisible(False)
        layout.addWidget(self.problem)
        layout.addWidget(_buttons(self))

    def add_field(self, field: dict[str, Any]) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        name = QLineEdit(str(field.get("name", "")))
        label = QLineEdit(str(field.get("label") or ""))
        kind = QComboBox()
        kind.addItems(list(FIELD_TYPES))
        kind.setCurrentText(str(field.get("type", "text")))
        required = QCheckBox()
        required.setChecked(bool(field.get("required", False)))
        placeholder = QLineEdit(str(field.get("placeholder") or ""))
        options = QLineEdit(", ".join(str(o) for o in field.get("options") or []))
        options.setPlaceholderText("for select: a, b, c")
        for column, widget in enumerate(
            (name, label, kind, required, placeholder, options)
        ):
            self.table.setCellWidget(row, column, widget)
        self.table.setCurrentCell(row, 0)
        name.setFocus()

    def remove_field(self) -> None:
        row = self.table.currentRow()
        if row >= 0:
            self.table.removeRow(row)

    def use_suggested(self) -> None:
        present = {f["name"] for f in self.fields()}
        for name in self._suggested:
            if name not in present:
                self.add_field({"name": name, "label": name.title(), "required": True})

    def fields(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for row in range(self.table.rowCount()):
            cells = [self.table.cellWidget(row, c) for c in range(len(_COLUMNS))]
            kind, required = cells[2], cells[3]
            assert isinstance(kind, QComboBox) and isinstance(required, QCheckBox)  # nosec B101
            # the texts of the other columns, in order
            name, label, placeholder, options = (
                cell.text().strip() for cell in cells if isinstance(cell, QLineEdit)
            )
            if not name:
                continue
            choices = [o.strip() for o in options.split(",") if o.strip()]
            extras = {"label": label, "placeholder": placeholder, "options": choices}
            field = {
                "name": name,
                "type": kind.currentText(),
                "required": required.isChecked(),
            }
            out.append(field | _non_empty(extras))
        return out

    def settings(self) -> dict[str, Any]:
        """What was entered, with nothing for what was left empty."""
        return _non_empty(
            {
                "title": self.title.text().strip(),
                "display_property": self.display.text().strip(),
                "fields": self.fields(),
            }
        )

    def accept(self) -> None:
        fields = self.fields()
        counts = Counter(f["name"] for f in fields)
        repeated = sorted(n for n, count in counts.items() if count > 1)
        missing = [
            f["name"] for f in fields if f["type"] == "select" and not f.get("options")
        ]
        if repeated:
            self.problem.setText(f"Two fields share the name {repeated[0]}.")
        elif missing:
            self.problem.setText(
                f"The select field {missing[0]} needs options, separated by commas."
            )
        else:
            super().accept()
            return
        self.problem.setVisible(True)


class TextDialog(QDialog):
    """A large editor for one long parameter value."""

    def __init__(self, name: str, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(name)
        self.resize(680, 440)
        layout = QVBoxLayout(self)
        self.editor = QPlainTextEdit()
        self.editor.setPlainText(text)
        self.editor.setTabChangesFocus(True)
        layout.addWidget(self.editor, 1)
        layout.addWidget(_buttons(self))
        self.setWindowModality(Qt.WindowModality.WindowModal)

    def text(self) -> str:
        return self.editor.toPlainText()


class AddStepDialog(QDialog):
    """Asks whether to add a step someone else wrote (an AI assistant, an
    agent) to My steps, with its code to read: it is a program, and the
    user has not seen it. *Do not add* is the default."""

    def __init__(
        self,
        author: str,
        name: str,
        file: str,
        code: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add this step?")
        self.resize(760, 560)
        layout = QVBoxLayout(self)
        self.message = _note(
            f"{author} wrote a step called {name}, to add to My steps as "
            f"{file}. It is a program, and it will run on this computer "
            "whenever the step is used. Read it before you add it.",
            "",
        )
        layout.addWidget(self.message)
        self.code = QPlainTextEdit()
        self.code.setPlainText(code)
        self.code.setReadOnly(True)
        self.code.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        font = QFont("monospace")
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.code.setFont(font)
        layout.addWidget(self.code, 1)
        box = QDialogButtonBox()
        self.add = box.addButton("Add it", QDialogButtonBox.ButtonRole.AcceptRole)
        self.leave = box.addButton("Do not add", QDialogButtonBox.ButtonRole.RejectRole)
        self.add.setAutoDefault(False)
        self.leave.setDefault(True)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        layout.addWidget(box)
        self.setWindowModality(Qt.WindowModality.WindowModal)

    def text(self) -> str:
        return self.message.text()
