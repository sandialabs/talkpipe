"""Items as a table: a widget for any window."""

from __future__ import annotations

import html
import io
import re
from collections.abc import Iterable, Sequence
from typing import Any

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QPersistentModelIndex,
    Qt,
)
from PySide6.QtGui import QAction, QColor, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QDialogButtonBox,
    QPlainTextEdit,
    QTableView,
    QVBoxLayout,
)

from talkpipe.app.composer.items import (
    Row,
)
from talkpipe.app.composer.ui import theme
from talkpipe.app.items_app import write_rows
from talkpipe.pipe.values import result_columns

_Index = QModelIndex | QPersistentModelIndex
_NOTHING = QModelIndex()
_BLANK = QColor("#fff4d6")
#: The folders before the last one, in the path of a file.
_FOLDERS = re.compile(r"^(?:/|[A-Za-z]:\\)\S*[/\\](?=[^/\\\s]+[/\\][^/\\\s]+$)")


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
                # cents count in a large sum; the tooltip has every digit
                large = 1000 <= abs(value) < 1e15
                return f"{value:.2f}" if large else f"{value:.6g}"
            # of a long path, the end is what tells one file from another
            return " ".join(_FOLDERS.sub("…/", str(value)[:300]).split())
        if role == Qt.ItemDataRole.TextAlignmentRole and not isinstance(value, str):
            return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        if role == Qt.ItemDataRole.BackgroundRole:
            return _BLANK if value is None else None
        if role == Qt.ItemDataRole.ToolTipRole:
            if value is None:
                return "Empty"
            if isinstance(value, float):
                return str(value)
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


class ItemsTable(QTableView):
    def __init__(self) -> None:
        super().__init__()
        self.table = _Table()
        self.setModel(self.table)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.verticalHeader().setDefaultSectionSize(22)
        self.doubleClicked.connect(self._open)
        copy = QAction("Copy", self)
        copy.setShortcut(QKeySequence.StandardKey.Copy)
        copy.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
        copy.triggered.connect(lambda _=False: self.copy())
        self.addAction(copy)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.ActionsContextMenu)

    def copy(self) -> None:
        """Copy the chosen items, or all of them, as a spreadsheet pastes them."""
        chosen = sorted(i.row() for i in self.selectionModel().selectedRows())
        rows = [self.table.rows[i] for i in chosen] or self.table.rows
        text = io.StringIO()
        write_rows(rows, text, "excel-tab")
        QApplication.clipboard().setText(text.getvalue())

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
