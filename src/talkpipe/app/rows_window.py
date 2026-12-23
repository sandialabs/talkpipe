"""The small window of a function of a table: choose files, run, see the
rows, save them. See ``talkpipe.app.rows_app``."""

from __future__ import annotations

import argparse
import inspect
import logging
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from talkpipe.app.rows_app import (
    RowsFunction,
    rows_of_files,
    settings_of,
    value_like,
    write_rows,
)
from talkpipe.pipe.core import describe_error
from talkpipe.pipe.tables import left_out

try:
    from PySide6.QtCore import QThread, Signal
    from PySide6.QtWidgets import (
        QApplication,
        QFileDialog,
        QFormLayout,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QPushButton,
        QVBoxLayout,
        QWidget,
    )
except ImportError:
    raise SystemExit(
        "The window needs PySide6, which comes with talkpipe's composer extra. "
        "Without it, name the file to work on instead of --window."
    ) from None

from talkpipe.app.composer.rows import how_many
from talkpipe.app.composer.ui import theme
from talkpipe.app.composer.ui.rows import RowsTable
from talkpipe.app.composer.watch import shown_row


class _Notes(logging.Handler):
    """What the steps warn about, for the person at the window."""

    def __init__(self) -> None:
        super().__init__(logging.INFO)
        left_out.setLevel(logging.INFO)
        self.said: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        if record.levelno >= logging.WARNING or record.name == left_out.name:
            self.said.append(record.getMessage())


class _Work(QThread):
    #: The rows, why it stopped, and what the steps warned about.
    done = Signal(object, str, str)

    def __init__(
        self, function: RowsFunction, files: Sequence[str], options: dict[str, Any]
    ) -> None:
        super().__init__()
        self._work = (function, files, options)

    def run(self) -> None:
        notes = _Notes()
        logging.getLogger("talkpipe").addHandler(notes)
        rows, problem = [], ""
        try:
            rows = rows_of_files(*self._work)
        except Exception as e:  # whatever a step raises is shown in the window
            problem = describe_error(e)
        finally:
            logging.getLogger("talkpipe").removeHandler(notes)
        self.done.emit(rows, problem, ". ".join(notes.said))


class RowsWindow(QWidget):
    def __init__(
        self, function: RowsFunction, files: Sequence[str] = (), folder: bool = False
    ) -> None:
        super().__init__()
        self.folder = folder
        self.function = function
        self.files = list(files)
        self.result: list[dict[str, Any]] = []
        name = function.__name__.replace("_", " ").capitalize()
        self.setWindowTitle(name)
        title = QLabel(name)
        title.setObjectName("title")
        # the rest of the text is for whoever calls it from Python
        said = (inspect.getdoc(function) or "").split("\n\n")[0]
        about = QLabel("" if said.rstrip(".") == name else said)
        about.setWordWrap(True)
        about.setVisible(bool(about.text()))

        self.choose = QPushButton("Choose a folder…" if folder else "Choose files…")
        self.choose.clicked.connect(self._choose)
        self.chosen = QLabel()
        self.chosen.setWordWrap(True)
        self.go = QPushButton("▶ Run")
        self.go.clicked.connect(self.run)
        top = QHBoxLayout()
        top.addWidget(self.choose)
        top.addWidget(self.chosen, 1)
        top.addWidget(self.go)
        form = QFormLayout()
        self.settings: dict[str, tuple[QLineEdit, Any]] = {}
        for setting in settings_of(function):
            box = QLineEdit(str(setting.default))
            form.addRow(setting.name.replace("_", " "), box)
            self.settings[setting.name] = (box, setting.default)

        self.said = QLabel()
        self.said.setWordWrap(True)
        self.table = RowsTable()
        self.save = QPushButton("Save as CSV…")
        self.save.clicked.connect(self._save)
        self.save.setEnabled(False)
        bottom = QHBoxLayout()
        bottom.addWidget(self.said, 1)
        bottom.addWidget(self.save)
        layout = QVBoxLayout(self)
        layout.addWidget(title)
        layout.addWidget(about)
        layout.addLayout(top)
        layout.addLayout(form)
        layout.addWidget(self.table, 1)
        layout.addLayout(bottom)
        self.setStyleSheet(theme.STYLE)
        self.setPalette(theme.light_palette())
        self.resize(760, 560)
        self._work: _Work | None = None
        self._show_files()

    def _show_files(self) -> None:
        names = ", ".join(Path(f).name for f in self.files)
        self.chosen.setText(
            names or f"No {'folder' if self.folder else 'file'} chosen yet"
        )
        self.go.setEnabled(bool(self.files))

    def _choose(self) -> None:
        if self.folder:
            files = [QFileDialog.getExistingDirectory(self, "Choose a folder")]
        else:
            files, _ = QFileDialog.getOpenFileNames(self, "Choose files")
        files = [f for f in files if f]
        if files:
            self.files = files
            self._show_files()

    def run(self) -> None:
        options = {}
        for name, (box, default) in self.settings.items():
            try:
                options[name] = value_like(box.text(), default)
            except argparse.ArgumentTypeError as e:
                self.said.setText(f"{name.replace('_', ' ')}: {e}")
                return
        self.go.setEnabled(False)
        self.said.setText("Working…")
        self._work = _Work(self.function, self.files, options)
        self._work.done.connect(self._done)
        self._work.start()

    def _done(self, rows: list[dict[str, Any]], problem: str, notes: str) -> None:
        self.result = rows
        self.go.setEnabled(True)
        self.save.setEnabled(bool(rows))
        self.table.show_rows([shown_row(row) for row in rows])
        said = f"Stopped: {problem}" if problem else how_many(len(rows))
        self.said.setText(f"{said}. {notes}" if notes else said)
        # what is missing in the result must not look like a footnote
        self.said.setStyleSheet(
            "background:#fef9e7; color:#7c4a03; padding:6px" if notes or problem else ""
        )

    def save_to(self, path: str) -> None:
        with open(path, "w", newline="", encoding="utf-8") as f:
            write_rows(self.result, f)
        self.said.setText(f"Saved {Path(path).name}")

    def _save(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Save the result", "result.csv", "CSV (*.csv)"
        )
        if path:
            self.save_to(path)


def open_window(
    function: RowsFunction, files: Sequence[str] = (), folder: bool = False
) -> int:
    """Show the window and wait until it is closed."""
    app = QApplication.instance() or QApplication(sys.argv[:1])
    window = RowsWindow(function, files, folder)
    window.show()
    return app.exec()
