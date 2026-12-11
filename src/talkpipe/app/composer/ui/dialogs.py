"""The settings windows: talkpipe's configuration, extra modules and the
served form."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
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
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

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


def _note(text: str) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setObjectName("muted")
    return label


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
        add = QPushButton("Add")
        add.clicked.connect(self.add_typed)
        browse = QPushButton("Browse…")
        browse.clicked.connect(self.browse)
        remove = QPushButton("Remove")
        remove.clicked.connect(self.remove_selected)
        row = QHBoxLayout()
        row.addWidget(self.path_edit, 1)
        row.addWidget(add)
        row.addWidget(browse)
        row.addWidget(remove)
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


class SettingsDialog(QDialog):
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
        page.addWidget(QLabel("<b>Extra modules for every workflow</b>"))
        page.addWidget(
            _note(
                MODULE_HELP + " The components they register appear in the "
                "component list for every workflow you open."
            )
        )
        self.modules = ModuleList(modules)
        page.addWidget(self.modules, 1)
        self.pages.addTab(extra, "Extra modules")
        layout.addWidget(_buttons(self))

    def accept(self) -> None:
        self.modules.add_typed()  # a path typed but not yet added counts
        super().accept()


class RunConfigDialog(QDialog):
    """Run with config: the extra modules this workflow needs."""

    def __init__(
        self,
        modules: list[str],
        everywhere: list[str],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Run with Config")
        self.resize(620, 400)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("<b>Extra modules for this workflow</b>"))
        layout.addWidget(
            _note(
                MODULE_HELP + " The list is saved with the workflow and used "
                "by Run and Serve from now on."
            )
        )
        self.modules = ModuleList(modules)
        layout.addWidget(self.modules, 1)
        if everywhere:
            layout.addWidget(
                _note(
                    "Also loaded, from Edit ▸ Settings (every workflow): "
                    + ", ".join(everywhere)
                )
            )
        layout.addWidget(_buttons(self, "Run"))

    def accept(self) -> None:
        self.modules.add_typed()
        super().accept()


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
        self.table.setColumnWidth(0, 120)
        self.table.setColumnWidth(1, 140)
        self.table.setColumnWidth(4, 160)
        layout.addWidget(self.table, 1)
        for raw in settings.get("fields", []):
            if isinstance(raw, dict):
                self.add_field(raw)

        row = QHBoxLayout()
        add = QPushButton("Add field")
        add.clicked.connect(lambda: self.add_field({}))
        remove = QPushButton("Remove field")
        remove.clicked.connect(self.remove_field)
        self.suggest = QPushButton("Use the fields the workflow reads")
        self.suggest.setEnabled(bool(suggested_fields))
        self.suggest.setToolTip(
            ", ".join(suggested_fields)
            if suggested_fields
            else "The first step does not name a field to read"
        )
        self.suggest.clicked.connect(self.use_suggested)
        row.addWidget(add)
        row.addWidget(remove)
        row.addWidget(self.suggest)
        row.addStretch(1)
        layout.addLayout(row)
        self.problem = QLabel()
        self.problem.setObjectName("issue")
        self.problem.setWordWrap(True)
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
            name, label, kind, required, placeholder, options = cells
            assert isinstance(name, QLineEdit)  # nosec B101
            assert isinstance(label, QLineEdit)  # nosec B101
            assert isinstance(kind, QComboBox)  # nosec B101
            assert isinstance(required, QCheckBox)  # nosec B101
            assert isinstance(placeholder, QLineEdit)  # nosec B101
            assert isinstance(options, QLineEdit)  # nosec B101
            if not name.text().strip():
                continue
            field: dict[str, Any] = {
                "name": name.text().strip(),
                "type": kind.currentText(),
                "required": required.isChecked(),
            }
            if label.text().strip():
                field["label"] = label.text().strip()
            if placeholder.text().strip():
                field["placeholder"] = placeholder.text().strip()
            choices = [o.strip() for o in options.text().split(",") if o.strip()]
            if choices:
                field["options"] = choices
            out.append(field)
        return out

    def settings(self) -> dict[str, Any]:
        """What was entered, with nothing for what was left empty."""
        out: dict[str, Any] = {}
        if self.title.text().strip():
            out["title"] = self.title.text().strip()
        if self.display.text().strip():
            out["display_property"] = self.display.text().strip()
        fields = self.fields()
        if fields:
            out["fields"] = fields
        return out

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
