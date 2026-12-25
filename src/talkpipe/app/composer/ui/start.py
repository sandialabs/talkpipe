"""What an empty canvas shows: the question of what there is to work on.

Everybody starts from data they have, so that is what is asked. Opening a
table shows it first, with the line the column names are on, since that is
where a file from an instrument goes wrong.
"""

from __future__ import annotations

import contextlib
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from talkpipe.app.composer.examples import EXAMPLES
from talkpipe.app.composer.items import Row, how_many, some_not_numbers
from talkpipe.app.composer.ui.items_table import ItemsTable
from talkpipe.pipe.read_table import (
    guess_header_row,
    header_name,
    raw_lines,
    read_table,
    sheets_in,
    table_files,
    units_under,
)
from talkpipe.pipe.values import has_comma, is_blank, is_number, result_columns


class StartPage(QFrame):
    #: What was chosen: "table", "folder", "text", "prompt", "file" or
    #: "blank".
    chosen = Signal(str)
    example_chosen = Signal(int)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("start")
        question = QLabel("What do you have?")
        question.setObjectName("question")
        column = QVBoxLayout()
        column.setSpacing(5)
        column.addWidget(question)
        self.buttons: dict[str, QPushButton] = {}
        for name, text in (
            ("table", "A table, or several alike  (CSV or Excel)"),
            ("folder", "A folder of papers or reports"),
            ("text", "Text to paste"),
            ("prompt", "Questions or text I type while it runs"),
            ("file", "A step or analysis someone sent me"),
        ):
            button = QPushButton(text)
            button.setObjectName("choice")
            button.clicked.connect(lambda _=False, n=name: self.chosen.emit(n))
            column.addWidget(button)
            self.buttons[name] = button
        nothing = QLabel("Nothing yet, show me one:")
        nothing.setObjectName("muted")
        column.addSpacing(3)
        column.addWidget(nothing)
        self.examples = []
        for index, example in enumerate(EXAMPLES):
            button = QPushButton(example.title)
            button.setObjectName("example")
            button.setToolTip(example.about)
            button.clicked.connect(
                lambda _=False, at=index: self.example_chosen.emit(at)
            )
            column.addWidget(button)
            self.examples.append(button)
        self.blank = QPushButton("Start with an empty canvas")
        self.blank.setObjectName("link")
        self.blank.clicked.connect(lambda: self.chosen.emit("blank"))
        column.addSpacing(8)
        column.addWidget(self.blank, 0, Qt.AlignmentFlag.AlignLeft)

        self.about = QLabel(
            "<b>1. Build it here.</b> Add steps one at a time and look at your own "
            "items before and after each.<br><br>"
            "<b>2. Keep the steps that work.</b> A few steps become one step with a "
            "name. It is a small Python file, so you, a colleague or an AI "
            "assistant can put it to work in the next analysis.<br><br>"
            "<b>3. Export the workflow and use it elsewhere.</b> This window is only "
            "the workbench. You leave with code for your own application:"
            "<ul style='margin-left:-22px'>"
            "<li>the <b>script</b>, a few lines of text that talkpipe runs anywhere</li>"
            "<li>a <b>Python function</b> for your program or Jupyter notebook</li>"
            "<li>a <b>command</b>, a container, or a small window for the next "
            "file</li></ul>"
            "Only the result? <b>Save as CSV…</b> above the items is for Excel."
        )
        self.about.setWordWrap(True)
        self.about.setMinimumWidth(200)
        self.about.setMaximumWidth(360)
        self.about.setTextFormat(Qt.TextFormat.RichText)
        inner = QHBoxLayout()
        inner.setSpacing(24)
        inner.addStretch(1)
        inner.addLayout(column)
        inner.addWidget(self.about, 0, Qt.AlignmentFlag.AlignVCenter)
        inner.addStretch(1)
        page, scroll, whole = QWidget(), QScrollArea(), QVBoxLayout(self)
        page.setObjectName("start")
        layout = QVBoxLayout(page)
        layout.addStretch(1)
        layout.addLayout(inner)
        layout.addStretch(2)
        # a low window scrolls: squeezed, the buttons would cut their text
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(page)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.addWidget(scroll)


class TextToPaste(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Text to work on")
        self.edit = QPlainTextEdit()
        self.edit.setPlaceholderText("Paste or type the text here.")
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Use this text")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.edit)
        layout.addWidget(self.buttons)
        self.resize(560, 380)


_USED = QColor("#dcfce7")
_ABOVE = QColor("#f1f2f4")


class OpenTable(QDialog):
    """A table before it is used: which line has the column names, and what
    each column was read as."""

    def __init__(self, path: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        #: One table, or a folder or pattern of several, and the first of them.
        self.all, self.path = path, path
        with contextlib.suppress(OSError):
            self.path = str(table_files(path)[0])
        self.setWindowTitle(f"Open {Path(path).name}")
        #: Why the file cannot be read; empty when it can.
        self.problem = ""
        self.rows: list[Row] = []
        self.header = QSpinBox()
        self.header.setRange(1, 200)
        #: The sheets of an Excel file with more than one.
        self.sheets = QComboBox()
        self.lines = QTableWidget()
        self.lines.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.lines.verticalHeader().setDefaultSectionSize(20)
        self.lines.horizontalHeader().hide()
        self.lines.cellClicked.connect(lambda row, _c: self.header.setValue(row + 1))
        which = QHBoxLayout()
        which.addWidget(QLabel("The table is on the sheet"))
        which.addWidget(self.sheets)
        which.addStretch(1)
        self.which = QWidget()
        self.which.setLayout(which)
        self.which.hide()
        ask = QHBoxLayout()
        ask.addWidget(QLabel("The column names are on line"))
        ask.addWidget(self.header)
        ask.addWidget(QLabel("(click the line below if that is not right)"))
        ask.addStretch(1)
        self.ask = QWidget()
        self.ask.setLayout(ask)
        self.units = QCheckBox()
        self.units.setChecked(True)
        self.units.toggled.connect(lambda _: self._read())
        self.said = QLabel()
        self.said.setWordWrap(True)
        self.said.setTextFormat(Qt.TextFormat.PlainText)
        self.table = ItemsTable()
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.use = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.use.setText("Use this table")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.which)
        layout.addWidget(self.ask)
        layout.addWidget(self.lines, 2)
        layout.addWidget(self.units)
        layout.addWidget(
            QLabel(
                "<b>It will be read like this:</b> each row becomes an item, and each "
                "column a field."
            )
        )
        layout.addWidget(self.table, 3)
        layout.addWidget(self.said)
        layout.addWidget(self.buttons)
        self.resize(820, 640)
        try:
            self._list_sheets()
            self._show_lines()
            self.header.setValue(guess_header_row(self.path, self._sheet()))
        except (OSError, ValueError, ImportError) as e:
            self.problem = str(e)
        self.header.valueChanged.connect(lambda _: self._read())
        self.sheets.currentIndexChanged.connect(lambda _: self._other_sheet())
        self._read()

    def _list_sheets(self) -> None:
        """Offer the sheets, beginning at the first that holds a table."""
        names = sheets_in(self.path)
        self.sheets.addItems(names)
        self.which.setVisible(len(names) > 1)
        for at, name in enumerate(names):
            lines = raw_lines(self.path, name)
            if sum(sum(not is_blank(c) for c in line) > 1 for line in lines) > 1:
                self.sheets.setCurrentIndex(at)
                return

    def _sheet(self) -> str:
        """The sheet chosen; empty for the first, which is read unasked."""
        return self.sheets.currentText() if self.sheets.currentIndex() > 0 else ""

    def _other_sheet(self) -> None:
        self._show_lines()
        self.header.blockSignals(True)
        self.header.setValue(guess_header_row(self.path, self._sheet()))
        self.header.blockSignals(False)
        self._read()

    def _show_lines(self) -> None:
        lines = raw_lines(self.path, self._sheet())[:30]
        self.ask.setVisible(bool(lines))
        self.lines.setVisible(bool(lines))
        self.lines.setRowCount(len(lines))
        self.lines.setColumnCount(max((len(line) for line in lines), default=0))
        for at, line in enumerate(lines):
            for column, value in enumerate(line):
                text = "" if value is None else str(value)
                self.lines.setItem(at, column, QTableWidgetItem(text))

    def settings(self) -> dict[str, Any]:
        """The settings of the step that reads the table like this. Column
        names below the first line are found by one of them, so that another
        file with a line more above them is read as well."""
        at, found = self.header.value(), dict[str, Any]()
        if self._sheet():
            found["sheet"] = self._sheet()
        if at > 1:
            found["header_row"] = self._names_at(at)
        if self._skip():
            found["skip"] = 1
        return found

    def _names_at(self, at: int) -> int | str:
        return (header_name(self.path, at, self._sheet()) or at) if at > 1 else at

    def _skip(self) -> int:
        return int(self.units.isVisibleTo(self) and self.units.isChecked())

    def _read(self) -> None:
        self.rows = []
        at = self.header.value()
        try:
            self.units.setVisible(units_under(self.path, at, self._sheet()))
            self.units.setText(
                f"Line {at + 1} looks like units, not data: leave it out"
            )
            self.rows = read_table(
                self.all, self._names_at(at), self._sheet(), self._skip()
            )
            self.problem = ""
        except (OSError, ValueError, ImportError) as e:
            self.problem = str(e)
            self.units.setVisible(bool(self.units.text()))
        for at in range(self.lines.rowCount()):
            for column in range(self.lines.columnCount()):
                cell = self.lines.item(at, column)
                if cell is not None:
                    names, above = self.header.value() - 1, at < self.header.value() - 1
                    cell.setBackground(
                        _USED if at == names else _ABOVE if above else QColor("white")
                    )
        self.table.show_rows(self.rows[:200])
        self.said.setText(self.problem or self.reading())
        self.use.setEnabled(not self.problem and bool(self.rows))

    def reading(self) -> str:
        """What was found: how many rows, and what each column holds."""
        kinds: dict[str, list[str]] = {"numbers": [], "text": []}
        notes = []
        for name in result_columns(self.rows):
            full = [r[name] for r in self.rows if not is_blank(r.get(name))]
            numbers = bool(full) and all(is_number(v) for v in full)
            kinds["numbers" if numbers else "text"].append(name)
            odd = some_not_numbers(self.rows, name)
            if odd:
                notes.append(
                    f"'{name}' is nearly all numbers but was read as text because of "
                    f"'{odd[0][:40]}'."
                )
            comma = next((v for v in full if has_comma(v)), None)
            if comma is not None:
                notes.append(
                    f"'{name}' has numbers with a comma ({comma}): Read as "
                    "numbers asks what it means."
                )
            blank = len(self.rows) - len(full)
            if blank and full:
                notes.append(f"'{name}' is empty in {how_many(blank)}.")
        said = [how_many(len(self.rows)) + "."]
        if self.all != self.path:
            files = table_files(self.all)
            said[0] = f"{how_many(len(self.rows))} from {len(files)} files."
        said += [f"Read as {k}: {', '.join(v)}." for k, v in kinds.items() if v]
        rows = [repr(row) for row in self.rows]
        if again := len(rows) - len(set(rows)):
            notes.append(f"{how_many(again)} repeat another exactly: see Drop repeats.")
        return " ".join([*said, *notes])
