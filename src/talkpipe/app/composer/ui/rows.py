"""The rows at the selected step: before it and after it."""

from __future__ import annotations

import html
from collections.abc import Iterable, Sequence
from typing import Any

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QPersistentModelIndex,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from talkpipe.app.composer.rows import (
    Row,
    StepRows,
    emptied,
    how_many,
    numbers_as_text,
    some_not_numbers,
)
from talkpipe.app.composer.ui import theme
from talkpipe.pipe.tables import is_number, result_columns

NOT_RUN = (
    "Press <b>▶ Run</b> to see the items before and after each step here. "
    "Click a step to look at it."
)
_Index = QModelIndex | QPersistentModelIndex
_NOTHING = QModelIndex()
_BLANK = QColor("#fff4d6")


class _Table(QAbstractTableModel):
    """Rows as a table: an empty cell shows as empty, a number stands to the
    right, and text that looks like a number to the left."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: Sequence[Row] = ()
        self.columns: list[str] = []
        self.new: frozenset[str] = frozenset()

    def show(
        self,
        rows: Sequence[Row],
        new: Iterable[str] = (),
    ) -> None:
        self.beginResetModel()
        self.rows, self.columns = rows, result_columns(rows)
        self.new = frozenset(new)
        self.endResetModel()

    def rowCount(self, parent: _Index = _NOTHING) -> int:
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent: _Index = _NOTHING) -> int:
        return 0 if parent.isValid() else len(self.columns)

    def value(self, index: _Index) -> Any:
        return self.rows[index.row()].get(self.columns[index.column()])

    def data(self, index: _Index, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        value = self.value(index)
        if role == Qt.ItemDataRole.DisplayRole:
            if value is None:
                return ""
            if isinstance(value, float):
                return f"{value:.6g}"
            return " ".join(str(value)[:300].split())
        if role == Qt.ItemDataRole.TextAlignmentRole and not isinstance(value, str):
            return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        if role == Qt.ItemDataRole.BackgroundRole:
            return _BLANK if value is None else None
        if role == Qt.ItemDataRole.ToolTipRole:
            if value is None:
                return "Empty"
            if isinstance(value, str) and len(value) > 30:
                return (
                    f'<p style="white-space:pre-wrap">{html.escape(value[:600])}</p>'
                    "Double-click to read it all."
                )
        return None

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if orientation == Qt.Orientation.Vertical:
            if role == Qt.ItemDataRole.DisplayRole:
                return section + 1
            return None
        name = self.columns[section]
        if role == Qt.ItemDataRole.DisplayRole:
            return f"{name}  (new)" if name in self.new else name
        if role == Qt.ItemDataRole.ForegroundRole and name in self.new:
            return QColor(theme.FIT_COLOURS["yes"])
        return None


class RowsTable(QTableView):
    def __init__(self) -> None:
        super().__init__()
        self.table = _Table()
        self.setModel(self.table)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.verticalHeader().setDefaultSectionSize(22)
        self.doubleClicked.connect(self._open)

    def show_rows(self, rows: Sequence[Row], **how: Any) -> None:
        self.table.show(rows, **how)
        self.resizeColumnsToContents()
        for column in range(len(self.table.columns)):
            self.setColumnWidth(column, min(self.columnWidth(column) + 6, 320))

    def _open(self, index: QModelIndex) -> None:
        name = self.table.columns[index.column()]
        dialog = QDialog(self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.setWindowTitle(f"{name}, item {index.row() + 1}")
        value = self.table.value(index)
        text = QPlainTextEdit("" if value is None else str(value))
        text.setReadOnly(True)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        layout = QVBoxLayout(dialog)
        layout.addWidget(text)
        layout.addWidget(buttons)
        dialog.resize(640, 420)
        dialog.open()


class RowsPane(QWidget):
    """Before and After for the selected step."""

    #: Numbers written as text were asked to be read as numbers: the column.
    numbers_wanted = Signal(str)
    #: Run again from the selected step, with the rows already there.
    run_from_here = Signal()
    #: The line under the column names was said to be units: leave it out.
    units_found = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._column = ""
        self.step = QLabel()
        self.step.setTextFormat(Qt.TextFormat.RichText)
        self.buttons: dict[str, QPushButton] = {}
        group = QButtonGroup(self)
        top = QHBoxLayout()
        top.setSpacing(0)
        for name, tip in (
            ("Before", "The items this step was given"),
            ("After", "The items this step passed on"),
        ):
            button = QPushButton(name)
            button.setCheckable(True)
            button.setToolTip(tip)
            button.clicked.connect(lambda _=False, n=name: self.show_view(n))
            group.addButton(button)
            top.addWidget(button)
            self.buttons[name] = button
        top.addSpacing(10)
        top.addWidget(self.step, 1)
        self.again = QPushButton("▶ Run from this step")
        self.again.setToolTip(
            "Use the items already read before this step, and run only this step "
            "and the ones after it (F8)"
        )
        self.again.clicked.connect(self.run_from_here)
        top.addWidget(self.again)

        self.note = QLabel()
        self.note.setObjectName("warning")
        self.note.setWordWrap(True)
        self.fix = QPushButton()
        self.fix.setObjectName("suggest")
        self.fix.clicked.connect(self._mend)
        noted = QHBoxLayout()
        noted.addWidget(self.note, 1)
        noted.addWidget(self.fix)
        self.before = RowsTable()
        self.after = RowsTable()
        self.empty = QLabel(NOT_RUN)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setWordWrap(True)
        self.pages = QStackedWidget()
        for page in (self.empty, self.before, self.after):
            self.pages.addWidget(page)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.addLayout(top)
        layout.addLayout(noted)
        layout.addWidget(self.pages, 1)
        self.view = "After"
        #: The step shown reads a table, so a line of units can be left out.
        self.reads_table = False
        self._given: tuple[Any, ...] = ()
        self.show_step("", None, None)

    def show_view(self, name: str) -> None:
        self.view = name
        self._show(*self._given)

    def _mend(self) -> None:
        if self._column:
            self.numbers_wanted.emit(self._column)
        else:
            self.units_found.emit()

    def show_step(
        self,
        title: str,
        came_in: StepRows | None,
        came_out: StepRows | None,
        can_restart: str = "",
        sample: str = "",
    ) -> None:
        """Show a step's rows. ``can_restart`` is why a run cannot start
        here, ``sample`` what to say when the run was of some of the rows only."""
        self._given = (title, came_in, came_out, can_restart, sample)
        self._show(*self._given)

    def _show(
        self,
        title: str,
        came_in: StepRows | None,
        came_out: StepRows | None,
        can_restart: str,
        sample: str,
    ) -> None:
        ran = came_out is not None or came_in is not None
        for name, button in self.buttons.items():
            button.setEnabled(ran)
            button.setChecked(name == self.view)
        self.again.setVisible(ran and not can_restart)
        self.note.setVisible(False)
        self.fix.setVisible(False)
        if not ran:
            self.step.setText("")
            self.empty.setText(NOT_RUN)
            self.pages.setCurrentWidget(self.empty)
            return
        text = f"<b>{html.escape(title)}</b>"
        if came_in is not None and came_out is not None:
            text += f": {how_many(came_in.count)} in, {how_many(came_out.count)} out"
        elif came_out is not None:
            text += f": {how_many(came_out.count)}"
        else:
            text += ": not run yet"
        if sample and came_out is not None:
            text += f' <span style="color:#6b7280">· {sample}</span>'
        if came_out is not None and came_out.stale:
            text += ' <span style="color:#6b7280">· from before your last change</span>'
        self.step.setText(text)
        old = came_in.columns if came_in is not None else None
        now = came_out.columns if came_out is not None else []
        new = [n for n in now if old is not None and n not in old]
        if came_out is not None and came_out.failed:
            self._warn(f"This step stopped: {came_out.failed}", bad=True)
        shown = came_in if self.view == "Before" else came_out
        if shown is None or not shown.count:
            why = "The first step has nothing before it."
            if self.view != "Before" and came_out is None:
                why = "This step has not run yet. Press <b>▶ Run</b>."
            elif shown is not None or self.view != "Before":
                why = "No items came out of this step."
            self.empty.setText(why)
            self.pages.setCurrentWidget(self.empty)
            return
        table = self.before if shown is came_in else self.after
        # a step that makes new rows (a summary) has only new columns
        marks = new if shown is came_out and set(now) & set(old or ()) else []
        table.show_rows(shown.rows, new=marks)
        self.pages.setCurrentWidget(table)
        if came_out is None or not came_out.failed:
            self._look_for_trouble(shown, came_in)

    def _warn(self, text: str, bad: bool = False) -> None:
        self.note.setObjectName("issue" if bad else "warning")
        self.note.setStyleSheet("")  # the style follows the name again
        self.note.setText(text)
        self.note.setVisible(True)

    def _look_for_trouble(self, shown: StepRows, came_in: StepRows | None) -> None:
        self._column = ""
        if came_in is not None and shown is not came_in:
            column, gone = emptied(came_in.rows, shown.rows)
            if gone:
                self._warn(
                    f"This step emptied '{column}' in {how_many(len(gone))}, where "
                    "it was not a number: "
                    + ", ".join(f"'{g[:40]}'" for g in dict.fromkeys(gone[:5]))
                    + ". Those items are left out of averages."
                )
                return
        texts = numbers_as_text(shown.rows)
        # an identifier is a number too: say it, do not insist
        if texts:
            self._column = texts[0]
            self._warn(
                f"'{texts[0]}' holds numbers written as text, so it cannot be "
                "compared or averaged yet."
            )
            self.fix.setText(f"Read '{texts[0]}' as numbers")
            self.fix.setVisible(True)
            return
        for name in shown.columns:
            odd = some_not_numbers(shown.rows, name)
            if odd:
                first = shown.rows[0].get(name)
                if self.reads_table and len(odd) == 1 and str(first) == odd[0]:
                    self._warn(
                        f"'{name}' has '{odd[0][:40]}' in the first item, which looks "
                        "like a unit, so the whole field stayed text."
                    )
                    self.fix.setText("Leave out that line")
                    self.fix.setVisible(True)
                    return
                self._warn(
                    f"'{name}' is nearly all numbers, but {how_many(len(odd))} "
                    f"hold something else, such as '{odd[0][:40]}', so the whole "
                    "field stayed text."
                )
                return
        blank = {
            name: sum(row.get(name) is None for row in shown.rows)
            for name in shown.columns
        }
        most = max(blank, key=lambda n: blank[n], default="")
        if most and 0 < blank[most] < len(shown.rows):
            numbers = any(is_number(row.get(most)) for row in shown.rows)
            self._warn(
                f"'{most}' is empty in {how_many(blank[most])}."
                + (
                    " Empty values are left out of averages, not counted as zero."
                    if numbers
                    else ""
                )
            )
