"""Colours and wording shared by the palette, the canvas and the inspector."""

from __future__ import annotations

import functools

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPalette, QPixmap

from talkpipe.app.composer.components import FitStatus

FIT_COLOURS: dict[str, str] = {
    "yes": "#1f9d55",
    "any": "#8fcfa8",
    "possible": "#d98e04",
    "unknown": "#8b93a1",
    "no": "#d64545",
}
#: The mark on a step, by where the test of its outside service stands.
CHECK_COLOURS: dict[str, str] = {
    "untested": "#f2b705",
    "testing": FIT_COLOURS["unknown"],
    "passed": FIT_COLOURS["yes"],
    "failed": FIT_COLOURS["no"],
}
FIT_LABELS: dict[str, str] = {
    "yes": "Made for this",
    "any": "Takes anything",
    "possible": "May fit",
    "unknown": "Cannot tell",
    "no": "Does not fit",
}
FIT_HELP: dict[str, str] = {
    "yes": (
        "It asks for the kind of item the selected step emits. print, "
        "diagPrint and firstN are always here: they are useful after any step."
    ),
    "any": "It fits because it works on any item (counting, filtering).",
    "possible": "It depends on which kind of item turns up, or it would read a metadata field.",
    "unknown": (
        "Nothing rules it out: this component does not declare its types, "
        "its types depend on a parameter not set yet (cast's cast_type), or "
        "what the selected step emits is not known."
    ),
    "no": "It cannot work with the items the selected step emits.",
}
#: The two greens when the list is about what can come *before* a step.
BEFORE_LABELS: dict[str, str] = {"yes": "Emits this", "any": "Any will do"}
BEFORE_HELP: dict[str, str] = {
    "yes": "It emits the kind of item the step asks for.",
    "any": "The step takes any item, so what this emits will do.",
    "possible": "What it emits may be what the step needs: a plain string that may be a path, or one kind of item among several.",
    "unknown": (
        "Nothing rules it out: what it emits depends on what it is given or "
        "on a parameter not set yet, or one of the two does not declare its "
        "types."
    ),
    "no": "The step cannot work with the items this emits.",
}
FIT_ORDER: dict[str, int] = {"yes": 0, "any": 1, "possible": 2, "unknown": 3, "no": 4}

SOURCE_COLOUR = "#0f7b8a"
SEGMENT_COLOUR = "#4453b8"
LOOP_COLOUR = "#2f7d5b"
KIND_COLOURS: dict[str, str] = {
    "source": SOURCE_COLOUR,
    "segment": SEGMENT_COLOUR,
    "variable": "#9a3f8c",
    "fork": "#b0561a",
    "loop": LOOP_COLOUR,
}
SELECTION_COLOUR = "#1a73e8"
NEUTRAL_COLOUR = "#c3c8d1"
#: the border of a step with a required parameter still to set (a light red)
MISSING_COLOUR = "#ee9a9a"
CANVAS_COLOUR = "#f5f6f8"
GRID_COLOUR = "#e4e7ec"
TEXT_COLOUR = "#1f2430"
MUTED_COLOUR = "#6b7280"


def light_palette() -> QPalette:
    """The colours the composer is drawn in, whatever the desktop's theme.

    The style sheet and the canvas are light. Text that followed a dark
    desktop theme would be white on those backgrounds.
    """
    palette = QPalette()
    Role = QPalette.ColorRole
    for role, colour in (
        (Role.Window, "#eef0f3"),
        (Role.WindowText, TEXT_COLOUR),
        (Role.Base, "#ffffff"),
        (Role.AlternateBase, CANVAS_COLOUR),
        (Role.Text, TEXT_COLOUR),
        (Role.Button, "#e3e6eb"),
        (Role.ButtonText, TEXT_COLOUR),
        (Role.BrightText, "#ffffff"),
        (Role.ToolTipBase, "#ffffff"),
        (Role.ToolTipText, TEXT_COLOUR),
        (Role.PlaceholderText, MUTED_COLOUR),
        (Role.Highlight, SELECTION_COLOUR),
        (Role.HighlightedText, "#ffffff"),
        (Role.Link, SELECTION_COLOUR),
    ):
        palette.setColor(role, QColor(colour))
    for role in (Role.WindowText, Role.Text, Role.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor("#9aa1ad"))
    return palette


def use_light_colours() -> None:
    """Draw the whole application light: the native controls (on macOS and
    Windows a dark desktop would otherwise draw them dark) and the palette
    every window, dialog and floating panel starts from."""
    QGuiApplication.styleHints().setColorScheme(Qt.ColorScheme.Light)
    QGuiApplication.setPalette(light_palette())


STYLE = """
QMainWindow, QDockWidget { background: #eef0f3; }
QDockWidget::title { padding: 6px 8px; background: #e3e6eb; font-weight: 600; }
QTreeWidget, QPlainTextEdit, QListWidget, QLineEdit, QComboBox {
    background: #ffffff; border: 1px solid #cfd4dc; border-radius: 4px;
}
QLineEdit, QComboBox { padding: 3px 6px; }
QLabel#stray { color: #9b1c1c; }
QTreeWidget::item { padding: 3px 2px; }
QToolBar { spacing: 6px; padding: 4px; background: #e3e6eb; border: none; }
QToolButton { padding: 4px 10px; border-radius: 4px; }
QToolButton:hover { background: #d3d8e0; }
QFrame#canvasTools { background: #ffffff; border: 1px solid #cfd4dc;
    border-radius: 6px; }
QLabel#title { font-size: 15px; font-weight: 600; }
QLabel#realName { font-size: 13px; background: #ffffff; border-radius: 4px; padding: 4px 6px; }
QLabel#muted { color: #6b7280; }
QLabel#issue { color: #9b1c1c; background: #fdecec; border: 1px solid #f5b5b5;
    border-radius: 4px; padding: 6px; }
QLabel#warning { color: #713f12; background: #fef6dc; border: 1px solid #ecd48a;
    border-radius: 4px; padding: 6px; }
QLabel#good { color: #14532d; background: #dcfce7; border: 1px solid #86d9a5;
    border-radius: 4px; padding: 6px; }
QLabel#chain { background: #f5f6f8; border: 1px solid #cfd4dc; border-radius: 4px;
    padding: 8px; }
QFrame#banner { background: #dcfce7; border-bottom: 1px solid #86d9a5; }
QFrame#start { background: #f5f6f8; }
QLabel#question { font-size: 22px; font-weight: 600; }
QPushButton#choice, QPushButton#example { background: #ffffff; text-align: left;
    border: 1px solid #c3c8d1; border-radius: 6px; padding: 10px 16px; }
QPushButton#choice { font-size: 15px; min-width: 300px; }
QPushButton#example { color: #1a73e8; padding: 7px 16px; }
QPushButton#choice:hover, QPushButton#example:hover { border-color: #1a73e8;
    background: #eef4fe; }
QPushButton#link { color: #1a73e8; border: none; background: transparent;
    padding: 2px; text-decoration: underline; }
QToolButton#go { background: #1f9d55; color: #ffffff; font-weight: 600; }
QToolButton#go:disabled { background: #b9c1c9; }
QPushButton#primary { background: #1f9d55; color: #ffffff; font-weight: 600;
    border-radius: 4px; padding: 7px 14px; }
QPushButton#primary:disabled { background: #b9c1c9; }
QPushButton#suggest { color: #14532d; background: #dcfce7; border: 1px solid #86d9a5;
    border-radius: 4px; padding: 5px 8px; text-align: left; }
"""


def fit_colour(status: FitStatus | str | None) -> QColor:
    return QColor(FIT_COLOURS.get(status or "", NEUTRAL_COLOUR))


@functools.cache
def dot_icon(colour: str, hollow: bool = False, size: int = 14) -> QIcon:
    """A small filled (or outlined) circle, used as a status marker. Made
    once per look: the palette asks for one per component on every change."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    tone = QColor(colour)
    painter.setPen(tone)
    painter.setBrush(Qt.BrushStyle.NoBrush if hollow else tone)
    painter.drawEllipse(2, 2, size - 5, size - 5)
    painter.end()
    return QIcon(pixmap)
