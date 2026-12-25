"""Keep as a step…: a few steps become one step with a name."""

from __future__ import annotations

import json
from collections.abc import Callable, Collection, Sequence
from dataclasses import replace
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from talkpipe.app.composer.keep import (
    CannotKeep,
    KeptStep,
    Setting,
    python_name,
    step_name,
)
from talkpipe.app.composer.model import Node
from talkpipe.app.composer.purposes import title_of


class SettingsTable(QWidget):
    """Which settings can be changed by whoever uses the result, under what
    name, and what they mean."""

    def __init__(
        self, offered: Sequence[Setting], line: Sequence[Node], ticked: Collection[str]
    ) -> None:
        super().__init__()
        self._offered = list(offered)
        titles = {
            n.id: title_of(n.name, n.kind)
            + (f" ({n.params['field']})" if n.params.get("field") else "")
            for n in line
        }
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        for column, text in enumerate(("", "is now", "call it", "what it means")):
            label = QLabel(text)
            label.setObjectName("muted")
            grid.addWidget(label, 0, column)
        self.rows: list[tuple[QCheckBox, QLineEdit, QLineEdit]] = []
        for at, setting in enumerate(self._offered, 1):
            tick = QCheckBox(f"{titles.get(setting.step, '')}: {setting.param}")
            tick.setChecked(setting.name in ticked)
            name, about = QLineEdit(setting.name), QLineEdit(setting.about)
            about.setPlaceholderText("optional, in a few words")
            about.setCursorPosition(0)
            shown = str(setting.value)
            value = QLabel(shown if len(shown) < 40 else shown[:39] + "…")
            value.setTextFormat(Qt.TextFormat.PlainText)
            for box in (name, about):
                box.setEnabled(tick.isChecked())
                tick.toggled.connect(box.setEnabled)
            for column, widget in enumerate((tick, value, name, about)):
                grid.addWidget(widget, at, column)
            self.rows.append((tick, name, about))
        grid.setColumnStretch(3, 1)

    def on_change(self, call: Callable[[], None]) -> None:
        for tick, name, about in self.rows:
            tick.toggled.connect(lambda _: call())
            name.textChanged.connect(lambda _: call())
            about.textChanged.connect(lambda _: call())

    def chosen(self) -> list[Setting]:
        return [
            replace(
                setting,
                name=python_name(name.text()) or setting.name,
                about=about.text().strip(),
            )
            for setting, (tick, name, about) in zip(
                self._offered, self.rows, strict=True
            )
            if tick.isChecked()
        ]


def scrolled(widget: QWidget, height: int) -> QScrollArea:
    area = QScrollArea()
    area.setWidget(widget)
    area.setWidgetResizable(True)
    area.setFrameShape(QScrollArea.Shape.NoFrame)
    area.setMaximumHeight(height)
    return area


#: Writes the file of the step: name, about, settings, with the examples.
Writer = Callable[[str, str, list[Setting], bool], str]


CODE_HEIGHT = 260


class KeepDialog(QDialog):
    def __init__(
        self,
        line: Sequence[Node],
        offered: Sequence[Setting],
        write: Writer,
        taken: Collection[str],
        examples: Sequence[dict[str, Any]] = (),
        folder: str = "",
        parent: QWidget | None = None,
        mine: Collection[str] = (),
        ticked: Collection[str] = (),
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Keep as a step")
        self._write, self._taken, self._mine = write, taken, mine
        #: The file as it would be written; empty when it cannot be.
        self.text = ""
        about = QLabel(
            "Give these steps a name, and they become <b>one step you can use "
            "again</b>: here, in your own programs, or by a colleague or an AI "
            "assistant working with your code."
        )
        about.setWordWrap(True)
        steps = QLabel("  →  ".join(title_of(n.name, n.kind) for n in line))
        steps.setObjectName("chain")
        steps.setWordWrap(True)
        self.name = QLineEdit()
        self.name.setPlaceholderText("A name, such as: strong specimens")
        self.about = QLineEdit()
        self.about.setPlaceholderText("What it does, in one sentence")
        self.settings = SettingsTable(offered, line, ticked)
        self.examples = QCheckBox(
            f"Put {len(examples)} of your items in the file, as an example of what "
            "it works on"
        )
        self.examples.setVisible(bool(examples))
        self.shown = QLabel("\n".join(json.dumps(r)[:140] for r in examples))
        self.shown.setObjectName("muted")
        self.shown.setTextFormat(Qt.TextFormat.PlainText)
        self.shown.setWordWrap(True)
        self.shown.setVisible(False)
        self.examples.toggled.connect(self.shown.setVisible)
        self.replace_them = QCheckBox(
            "Put the one step in place of these on the canvas"
        )
        self.replace_them.setChecked(True)
        self.code = QPlainTextEdit()
        self.code.setReadOnly(True)
        self.code.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.code.hide()
        self.see_code = QPushButton("See the Python file")
        self.see_code.setCheckable(True)
        self.see_code.toggled.connect(self._show_code)
        self.problem = QLabel()
        self.problem.setObjectName("issue")
        self.problem.setWordWrap(True)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        self.save = self.buttons.button(QDialogButtonBox.StandardButton.Save)
        self.save.setText("Keep it")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        where = QLabel(f"It is saved in {folder}, a Python file of its own.")
        where.setObjectName("muted")
        where.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.setSpacing(9)
        head: tuple[QWidget, ...] = (about, steps, self.name, self.about)
        fewer = QLabel(
            "To keep only some of them, close this and Ctrl+click those first."
        )
        fewer.setObjectName("muted")
        fewer.setVisible(len(line) > 1)
        self.fewer = fewer
        for widget in (*head[:2], fewer, *head[2:]):
            layout.addWidget(widget)
        layout.addWidget(
            QLabel(
                "<b>What may be different the next time?</b> Tick those. A field, if "
                "the next file may call it something else."
            )
        )
        layout.addWidget(scrolled(self.settings, 210))
        for widget in (
            self.examples,
            self.shown,
            self.replace_them,
            where,
            self.problem,
        ):
            layout.addWidget(widget)
        layout.addWidget(self.see_code, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.code, 1)
        layout.addWidget(self.buttons)
        self.resize(720, 560)
        self.name.textChanged.connect(lambda _: self._changed())
        self.about.textChanged.connect(lambda _: self._changed())
        self.examples.toggled.connect(lambda _: self._changed())
        self.settings.on_change(self._changed)
        self._changed()

    def describe(self, step: KeptStep) -> None:
        """Ask again about a step that is there: all but its name."""
        self.setWindowTitle(f"Describe {title_of(step.name)}")
        self.name.setText(title_of(step.name))
        self.name.setEnabled(False)
        self.about.setText(step.about)
        self.about.setCursorPosition(0)
        self.replace_them.hide()
        self.fewer.hide()
        self.save.setText("Save the step")

    def step_name(self) -> str:
        return step_name(self.name.text())

    def _show_code(self, on: bool) -> None:
        """The window grows for the code, so it does not squeeze the rest."""
        self.code.setMinimumHeight(CODE_HEIGHT)
        self.code.setVisible(on)
        room = self.screen().availableGeometry().height()
        height = self.height() + (CODE_HEIGHT if on else -CODE_HEIGHT)
        self.resize(self.width(), min(height, room))

    def _changed(self) -> None:
        name, chosen = self.step_name(), self.settings.chosen()
        names = [s.name for s in chosen]
        problem = ""
        if self.name.text().strip() and not name:
            problem = "The name needs letters from a to z: scripts use it."
        elif name in self._taken:
            problem = (
                f"You have a step called {title_of(name)} already. Double-click its "
                "card on the canvas to change it, or choose another name."
                if name in self._mine
                else f"talkpipe already has a step called {name}. Choose another name."
            )
        elif "items" in names:
            problem = (
                "A setting cannot be called items: that is what the step is given."
            )
        self.text = ""
        if not problem:
            try:
                self.text = self._write(
                    name or "my_step",
                    self.about.text(),
                    chosen,
                    self.examples.isChecked(),
                )
            except CannotKeep as e:
                problem = str(e)
        self.code.setPlainText(self.text)
        self.problem.setText(problem)
        self.problem.setVisible(bool(problem))
        self.save.setEnabled(bool(name and self.text))
