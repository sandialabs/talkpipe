"""The picture shown while the composer starts."""

from __future__ import annotations

from importlib.resources import as_file, files

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPen,
    QPixmap,
    QShowEvent,
)
from PySide6.QtWidgets import QSplashScreen, QWidget

HAIKU = (
    "Raw data rushes,",
    "reborn in digital veins,",
    "insight blooms downstream.",
)
WIDTH, HEIGHT = 640, 320
#: The splash stays at least this long, so the haiku can be read.
MINIMUM_MS = 2500

_BACKGROUND = ("#06222f", "#031018")
_ACCENT = "#22c3ee"
_TEXT = "#e6f6fb"
_MUTED = "#7fb2c4"
#: Where the text beside the logo starts, and how wide it may be.
_LEFT = 28 + 232 + 26
_TEXT_WIDTH = WIDTH - _LEFT - 28


def logo() -> QPixmap:
    """talkpipe's logo; a null pixmap if the file is not installed."""
    with as_file(files("talkpipe.app") / "static" / "talkpipe_logo.png") as path:
        return QPixmap(str(path))


def _write(
    painter: QPainter,
    box: QRectF,
    text: str,
    pixels: int,
    colour: str,
    italic: bool = False,
    weight: QFont.Weight | None = None,
) -> None:
    """Draw ``text`` in ``box``, at its left and in its middle."""
    font = QFont()
    font.setPixelSize(pixels)
    if italic:
        font.setItalic(True)
    if weight is not None:
        font.setWeight(weight)
    painter.setFont(font)
    painter.setPen(QColor(colour))
    painter.drawText(
        box, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, text
    )


def splash_pixmap(version: str = "", ratio: float = 1.0) -> QPixmap:
    """The splash picture: the logo, the application's name and the haiku.

    ``ratio`` is the screen's device pixel ratio, so it is sharp on a
    high-density display.
    """
    pixmap = QPixmap(round(WIDTH * ratio), round(HEIGHT * ratio))
    pixmap.setDevicePixelRatio(ratio)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

    shade = QLinearGradient(0, 0, WIDTH, HEIGHT)
    shade.setColorAt(0.0, QColor(_BACKGROUND[0]))
    shade.setColorAt(1.0, QColor(_BACKGROUND[1]))
    painter.fillRect(QRectF(0, 0, WIDTH, HEIGHT), shade)
    painter.setPen(QPen(QColor(_ACCENT), 2))
    painter.drawRect(QRectF(1, 1, WIDTH - 2, HEIGHT - 2))

    picture = logo()
    side = 232.0
    if not picture.isNull():
        painter.drawPixmap(
            QRectF(28, (HEIGHT - side) / 2, side, side), picture, QRectF(picture.rect())
        )

    title = QRectF(_LEFT, 56, _TEXT_WIDTH, 36)
    _write(
        painter, title, "ChatterLang Composer", 27, _TEXT, weight=QFont.Weight.DemiBold
    )
    painter.setPen(QPen(QColor(_ACCENT), 2))
    painter.drawLine(_LEFT, 102, _LEFT + 64, 102)
    for number, line in enumerate(HAIKU):
        box = QRectF(_LEFT, 126 + number * 30, _TEXT_WIDTH, 28)
        _write(painter, box, line, 18, _TEXT, italic=True)
    name = f"talkpipe {version}" if version else "talkpipe"
    _write(painter, QRectF(_LEFT, HEIGHT - 52, _TEXT_WIDTH, 20), name, 12, _MUTED)
    painter.end()
    return pixmap


class Splash(QSplashScreen):
    """The splash screen. A click dismisses it, once the components are
    read."""

    def __init__(self, version: str = "") -> None:
        super().__init__()
        #: How many of the sources and segments are read (``set_progress``).
        self.progress = (0, 0)
        # in front of whatever else is open, the terminal it was started from
        # included, and of the composer's own window once that shows
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.setPixmap(splash_pixmap(version, self.devicePixelRatioF()))

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.raise_()

    def set_progress(self, done: int, total: int) -> None:
        """Show that ``done`` of the ``total`` sources and segments are read:
        a bar along the bottom and a line of text."""
        if (done, total) != self.progress:
            self.progress = (done, total)
            self.repaint()

    @property
    def reading(self) -> bool:
        done, total = self.progress
        return done < total

    def progress_text(self) -> str:
        done, total = self.progress
        if not total:
            return ""
        return f"Loading sources and segments: {done} of {total}"

    def drawContents(self, painter: QPainter) -> None:
        super().drawContents(painter)
        done, total = self.progress
        if not total:
            return
        box = QRectF(_LEFT, HEIGHT - 34, _TEXT_WIDTH, 18)
        _write(painter, box, self.progress_text(), 12, _MUTED)
        bar = QRectF(28, HEIGHT - 13, WIDTH - 56, 4)
        track = QColor(_MUTED)
        track.setAlpha(70)
        painter.fillRect(bar, track)
        bar.setWidth(bar.width() * done / total)
        painter.fillRect(bar, QColor(_ACCENT))

    def mousePressEvent(self, event: QMouseEvent) -> None:
        # dismissed while the components are read, nothing would be on screen
        if not self.reading:
            super().mousePressEvent(event)

    def finish_after(self, window: QWidget, minimum_ms: int = MINIMUM_MS) -> None:
        """Close once ``window`` is up, but not before ``minimum_ms`` from
        now, so the splash does not just flash by on a fast start."""
        QTimer.singleShot(minimum_ms, lambda: self.finish(window))
