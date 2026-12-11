"""What a running workflow asks and shows, in the composer's window.

A run reaches the user through ``talkpipe.pipe.interact``: a question
becomes a dialog here (:func:`answer`), a display a widget on the tab's
:class:`Dashboard`. Both are told what to draw as data, a widget's name and
its properties; nothing a run sends is executed.
"""

from __future__ import annotations

import base64
import contextlib
import re
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QProgressBar,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

#: A value typed for a path or web address parameter that means "ask when
#: the workflow is run": a configuration key whose name says what to ask.
ASK_EACH_RUN = re.compile(r"\$(ask_(open|save|folder|url)_[A-Za-z0-9_]+)")
#: The question each kind of "ask each run" value puts.
ASK_WIDGETS = {
    "open": "open_file",
    "save": "save_file",
    "folder": "directory",
    "url": "text",
}
#: Rows a table keeps; older ones scroll away.
TABLE_ROWS = 1000

#: Draws a question and returns the answer, or None when the user declines.
Question = Callable[[dict[str, Any], QWidget], Any]


def ask_key(kind: str, param: str, step_id: str) -> str:
    """The "ask each run" value for a parameter of a step."""
    return f"$ask_{kind}_{param}_{step_id}"


def _filters(patterns: Any) -> str:
    return f"Files ({patterns});;All files (*)" if patterns else ""


def is_url(text: str) -> bool:
    url = QUrl(text.strip(), QUrl.ParsingMode.StrictMode)
    return url.isValid() and bool(url.scheme()) and bool(url.host())


def answer(
    parent: QWidget, title: str, widget: str, props: dict[str, Any]
) -> tuple[bool, Any]:
    """Put a question to the user: whether they answered, and the answer."""
    label = str(props.get("label") or title)
    default = props.get("default")
    start = "" if default is None else str(default)
    if widget in ("open_file", "save_file"):
        dialog = (
            QFileDialog.getOpenFileName
            if widget == "open_file"
            else QFileDialog.getSaveFileName
        )
        path, _ = dialog(parent, label, start, _filters(props.get("patterns")))
        return bool(path), path
    if widget == "directory":
        path = QFileDialog.getExistingDirectory(parent, label, start)
        return bool(path), path
    if widget == "choice":
        options = [str(option) for option in props.get("options", ())]
        current = options.index(start) if start in options else 0
        picked, accepted = QInputDialog.getItem(
            parent, title, label, options, current, False
        )
        return accepted, picked
    if widget == "confirm":
        pressed = QMessageBox.question(parent, title, label)
        return True, pressed == QMessageBox.StandardButton.Yes
    if widget == "text":
        url = props.get("format") == "url"
        while True:
            text, accepted = QInputDialog.getText(parent, title, label, text=start)
            if not accepted:
                return False, None
            if not url:
                return True, text
            if is_url(text):
                return True, text.strip()
            start = text
            QMessageBox.information(
                parent, title, f"{text!r} is not a web address (https://…)."
            )
    return False, None


# --------------------------------------------------------------------------
# Displays
# --------------------------------------------------------------------------


class GaugeDisplay(QProgressBar):
    """A number between two ends, as a bar that carries the number."""

    def __init__(self) -> None:
        super().__init__()
        self.setRange(0, 1000)

    def show_props(self, props: dict[str, Any]) -> None:
        value = props.get("value")
        try:
            low, high = float(props.get("low", 0)), float(props.get("high", 1))
            share = (float(value) - low) / (high - low)  # type: ignore[arg-type]  # caught below
        except (TypeError, ValueError, ZeroDivisionError):
            share = 0.0
        self.setValue(round(1000 * min(1.0, max(0.0, share))))
        self.setFormat(str(value))


class ProgressDisplay(QWidget):
    """How many items have passed: a bar when the total is known."""

    def __init__(self) -> None:
        super().__init__()
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.count = QLabel()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.bar, 1)
        row.addWidget(self.count)

    def show_props(self, props: dict[str, Any]) -> None:
        done, total = int(props.get("done") or 0), props.get("total")
        if total:
            self.bar.setRange(0, int(total))
            self.bar.setValue(min(done, int(total)))
            self.count.setText(f"{done} of {total}")
        else:
            self.bar.setRange(0, 0)  # busy: nobody knows how many
            self.count.setText(f"{done} item{'' if done == 1 else 's'}")


class TextDisplay(QLabel):
    """A value or some text; also how a widget the composer does not know
    is shown."""

    def __init__(self) -> None:
        super().__init__()
        self.setWordWrap(True)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

    def show_props(self, props: dict[str, Any]) -> None:
        self.setText(str(props["value"] if "value" in props else props.get("text", "")))


class TableDisplay(QTableWidget):
    """Rows as they arrive, the newest at the bottom."""

    def __init__(self) -> None:
        super().__init__()
        self.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.setMinimumHeight(140)

    def show_props(self, props: dict[str, Any]) -> None:
        columns = props.get("columns")
        if columns and not self.columnCount():
            self.setColumnCount(len(columns))
            self.setHorizontalHeaderLabels([str(c) for c in columns])
        # a redraw may bring many rows: only the last TABLE_ROWS can stay
        rows = list(props.get("add", ()))[-TABLE_ROWS:]
        if rows:
            start = self.rowCount()
            self.setColumnCount(max(self.columnCount(), *map(len, rows)))
            self.setRowCount(start + len(rows))
            for row, cells in enumerate(rows, start):
                for column, cell in enumerate(cells):
                    self.setItem(row, column, QTableWidgetItem(str(cell)))
        if self.rowCount() > TABLE_ROWS:
            self.model().removeRows(0, self.rowCount() - TABLE_ROWS)
        self.scrollToBottom()


class ImageDisplay(QLabel):
    """The latest image, from a file on this computer or the bytes sent."""

    def show_props(self, props: dict[str, Any]) -> None:
        picture = QPixmap()
        if props.get("data"):
            with contextlib.suppress(ValueError):
                picture.loadFromData(base64.b64decode(str(props["data"])))
        elif props.get("path"):
            picture.load(str(props["path"]))
        if picture.isNull():
            self.setText(f"No image to show ({props.get('path') or 'the data sent'}).")
            return
        if picture.height() > 320:
            picture = picture.scaledToHeight(
                320, Qt.TransformationMode.SmoothTransformation
            )
        self.setPixmap(picture)


#: The displays the composer comes with, by widget name.
DISPLAYS: dict[str, Callable[[], QWidget]] = {
    "gauge": GaugeDisplay,
    "progress": ProgressDisplay,
    "value": TextDisplay,
    "text": TextDisplay,
    "table": TableDisplay,
    "image": ImageDisplay,
}


class Dashboard(QScrollArea):
    """Everything one tab's run shows, each display under its title.

    Updates are gathered and drawn a few times a second, so a workflow that
    shows something for every item cannot hold the window up: the latest
    value of a display wins, and rows to add are all kept.
    """

    #: Milliseconds between two redraws.
    INTERVAL = 100

    def __init__(self, displays: dict[str, Callable[[], QWidget]]) -> None:
        super().__init__()
        #: Shared with the window, so a plugin's display is known at once.
        self.displays = displays
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        body = QWidget()
        self._layout = QVBoxLayout(body)
        self._layout.setContentsMargins(8, 8, 8, 8)
        self.empty = QLabel(
            "What a running workflow shows (a gauge, a progress bar, a table, "
            "an image) appears here."
        )
        self.empty.setWordWrap(True)
        self.empty.setEnabled(False)
        self._layout.addWidget(self.empty)
        self._layout.addStretch(1)
        self.setWidget(body)
        #: The display of each key, and the widget name it was made for.
        self.shown: dict[str, tuple[str, QWidget]] = {}
        self._pending: dict[str, tuple[str, dict[str, Any]]] = {}
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.flush)

    def show_update(self, key: str, widget: str, props: dict[str, Any]) -> None:
        """Take an update; it is drawn at the next redraw."""
        props = dict(props)
        if "add" in props:
            props["add"] = list(props["add"])  # ours to extend
        waiting = self._pending.get(key)
        if waiting is not None and waiting[0] == widget:
            kept = waiting[1]
            added = kept.get("add", [])
            added.extend(props.pop("add", ()))
            kept.update(props)
            if added:
                kept["add"] = added
        else:
            self._pending[key] = (widget, props)
        if not self._timer.isActive():
            self._timer.start(self.INTERVAL)

    def flush(self) -> None:
        """Draw what has been gathered."""
        pending, self._pending = self._pending, {}
        for key, (widget, props) in pending.items():
            found = self.shown.get(key)
            if found is None or found[0] != widget:
                if found is not None:
                    self._remove(key)
                display = self.displays.get(widget, TextDisplay)()
                title = QLabel(str(props.get("title") or key))
                title.setObjectName("displayTitle")
                font = title.font()
                font.setBold(True)
                title.setFont(font)
                display.setProperty("title", title)
                at = self._layout.count() - 1  # above the stretch
                self._layout.insertWidget(at, title)
                self._layout.insertWidget(at + 1, display)
                self.shown[key] = (widget, display)
                self.empty.hide()
            try:
                self.shown[key][1].show_props(props)  # type: ignore[attr-defined]  # every display has it
            except Exception as e:  # a display of a plugin's, or odd data
                self.shown[key][1].setToolTip(f"Could not be drawn: {e}")

    def _remove(self, key: str) -> None:
        _, display = self.shown.pop(key)
        for gone in (display.property("title"), display):
            self._layout.removeWidget(gone)
            gone.deleteLater()

    def clear(self) -> None:
        """Forget every display, as a new run starts."""
        self._pending = {}
        self._timer.stop()
        for key in list(self.shown):
            self._remove(key)
        self.empty.show()
