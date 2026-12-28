"""The canvas: steps as boxes, links as curves, drag and drop to build.

Dropping a segment on or near a step attaches it after that step. While a
segment is dragged, the step it would attach to is outlined in the colour of
its fit, so a step that cannot take it shows red before the drop.

A fork is a step with a link out per branch; a variable is a step drawn as a
capsule; a loop is a frame, and the pipelines that start inside it are its
body.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any, cast

from PySide6.QtCore import QEvent, QLineF, QPoint, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import (
    QAction,
    QBrush,
    QColor,
    QFont,
    QFontDatabase,
    QFontMetricsF,
    QKeyEvent,
    QNativeGestureEvent,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPen,
    QPolygonF,
    QResizeEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsItem,
    QGraphicsLineItem,
    QGraphicsObject,
    QGraphicsPathItem,
    QGraphicsScene,
    QGraphicsSceneContextMenuEvent,
    QGraphicsSceneDragDropEvent,
    QGraphicsSceneMouseEvent,
    QGraphicsView,
    QHBoxLayout,
    QStyleOptionGraphicsItem,
    QToolButton,
    QWidget,
)

from talkpipe.app.composer.components import FLOW_NAMES, CheckState, FitStatus
from talkpipe.app.composer.model import (
    COLUMN_WIDTH,
    FRAME_MIN_HEIGHT,
    FRAME_MIN_WIDTH,
    FRAME_PAD,
    FRAME_TITLE,
    NODE_HEIGHT,
    NODE_WIDTH,
    ROW_HEIGHT,
    Kind,
    Loop,
    Node,
    Workflow,
)
from talkpipe.app.composer.purposes import settings_text, title_of
from talkpipe.app.composer.script import node_text
from talkpipe.app.composer.ui import theme
from talkpipe.app.composer.ui.palette import MIME_TYPE, decode

HEADER_HEIGHT = 42.0
PORT_RADIUS = 6.0
BADGE_SIZE = 16.0
GAP = COLUMN_WIDTH - NODE_WIDTH
#: What a variable or a fork is called when it comes from the component list.
_NEW_NAMES = {"variable": "x", "fork": "fork", "loop": "LOOP"}
#: How close to a step a drop must land to attach to it.
ATTACH_DISTANCE = 150.0

FitLookup = Callable[[str, str], FitStatus | None]
#: Arrow keys move the selection: (along the pipeline, across pipelines).
_ARROWS = {
    Qt.Key.Key_Left: (-1, 0),
    Qt.Key.Key_Right: (1, 0),
    Qt.Key.Key_Up: (0, -1),
    Qt.Key.Key_Down: (0, 1),
}
#: Where a step's input and output ports are, on the step.
_IN_PORT = QPointF(0, NODE_HEIGHT / 2)
_OUT_PORT = QPointF(NODE_WIDTH, NODE_HEIGHT / 2)
#: Steps and loop frames are dragged and selected, and follow their moves.
_DRAGGABLE = (
    QGraphicsItem.GraphicsItemFlag.ItemIsMovable
    | QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
    | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
)


def _polygon(points: Iterable[tuple[float, float]]) -> QPolygonF:
    return QPolygonF([QPointF(x, y) for x, y in points])


def _draw_elided(painter: QPainter, rect: QRectF, text: str) -> None:
    """Draw ``text`` in ``rect``, left-aligned and cut short to fit."""
    elided = QFontMetricsF(painter.font()).elidedText(
        text, Qt.TextElideMode.ElideRight, rect.width()
    )
    painter.drawText(
        rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided
    )


class NodeItem(QGraphicsObject):
    """One step of the workflow."""

    def __init__(self, node: Node) -> None:
        super().__init__()
        self.node = node
        self.emits = ""
        self.severity: str | None = None
        #: required parameters that have no value yet
        self.missing: tuple[str, ...] = ()
        #: where the test of the service the step relies on stands; None
        #: for a step that has no such test, or cannot be tested yet
        self.check: CheckState | None = None
        #: what the last run left here ("3 rows"), and whether that was before
        #: a change; empty when it has not run
        self.rows = ""
        self.stale = False
        #: a step the user kept: a card with others behind it
        self.kept = False
        self.drop_hint: FitStatus | None = None
        self.setPos(node.x, node.y)
        self.setFlags(_DRAGGABLE)
        self.setZValue(1)

    # -- geometry ----------------------------------------------------------

    def boundingRect(self) -> QRectF:
        margin = PORT_RADIUS + 5
        return self.body().adjusted(-margin, -margin, margin, margin)

    def body(self) -> QRectF:
        return QRectF(0, 0, NODE_WIDTH, NODE_HEIGHT)

    def in_port(self) -> QPointF:
        return self.mapToScene(_IN_PORT)

    def out_port(self) -> QPointF:
        return self.mapToScene(_OUT_PORT)

    def badge(self) -> QRectF:
        """The mark on the step's corner."""
        return QRectF(NODE_WIDTH - BADGE_SIZE + 3, -3, BADGE_SIZE, BADGE_SIZE)

    def on_test_mark(self, scene_pos: QPointF) -> bool:
        """``scene_pos`` is on a mark that a click tests the step from."""
        if self.missing or self.check in (None, "testing"):
            return False
        return (
            self.badge().adjusted(-3, -3, 3, 3).contains(self.mapFromScene(scene_pos))
        )

    def on_out_port(self, scene_pos: QPointF, zoom: float = 1.0) -> bool:
        # the same catch area on screen when the view is zoomed out
        reach = (PORT_RADIUS + 5) / min(zoom, 1.0)
        return QLineF(scene_pos, self.out_port()).length() <= reach

    # -- state -------------------------------------------------------------

    def set_analysis(
        self,
        emits: str,
        severity: str | None,
        messages: list[str],
        missing: Iterable[str] = (),
        check: CheckState | None = None,
    ) -> None:
        self.emits = emits
        self.severity = severity
        self.missing = tuple(missing)
        self.check = check
        tip = ["fork(...)" if self.node.kind == "fork" else node_text(self.node)]
        if emits:
            tip.append(f"Emits: {emits}")
        tip.extend(messages)
        self.setToolTip("\n".join(tip))
        self.update()

    def set_rows(self, text: str, stale: bool = False, kept: bool = False) -> None:
        if (text, stale, kept) != (self.rows, self.stale, self.kept):
            self.rows, self.stale, self.kept = text, stale, kept
            self.update()

    def set_drop_hint(self, status: FitStatus | None) -> None:
        if status != self.drop_hint:
            self.drop_hint = status
            self.update()

    def itemChange(self, change: QGraphicsItem.GraphicsItemChange, value: Any) -> Any:
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            self.node.x, self.node.y = self.pos().x(), self.pos().y()
            scene = self.scene()
            if isinstance(scene, CanvasScene):
                scene.refresh_links(self)
        return super().itemChange(change, value)

    # -- painting ----------------------------------------------------------

    def title(self) -> str:
        if self.node.kind == "variable":
            return f"@{self.node.name}"
        return title_of(self.node.name, self.node.kind)

    def real_name(self) -> str:
        """What scripts call the step, where the title says something else."""
        name = self.node.name
        steps = self.node.kind in ("source", "segment")
        return name if steps and name != self.title() else ""

    def detail(self) -> str:
        """The line under the title of a step with no parameters set."""
        scene = self.scene()
        if not isinstance(scene, CanvasScene) or self.node.kind in (
            "source",
            "segment",
        ):
            # not "default settings" when the defaults are not enough to run
            return "settings needed" if self.missing else "default settings"
        if self.node.kind == "variable":
            if scene.workflow.inputs_of(self.node.id):
                return "keeps what passes through"
            return "emits what it holds"
        count = len(scene.workflow.outputs_of(self.node.id))
        if not count:
            return "no branches yet: link it to steps"
        return f"{count} branch{'es' if count > 1 else ''}"

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: QWidget | None = None,
    ) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        body = self.body()
        kind = self.node.kind
        accent = QColor(theme.KIND_COLOURS[kind])
        # a variable is a capsule and a fork has cut corners, so the three
        # kinds of step differ in shape as well as in colour
        inset = 22.0 if kind == "variable" else 10.0
        wide = NODE_WIDTH - 2 * inset

        if self.drop_hint is not None:
            painter.setPen(QPen(theme.fit_colour(self.drop_hint), 5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(body.adjusted(-4, -4, 4, 4), 11, 11)

        border = QColor(theme.NEUTRAL_COLOUR)
        width = 1.2
        if self.severity in ("mismatch", "error"):
            border, width = QColor(theme.FIT_COLOURS["no"]), 2.4
        elif self.missing or self.check == "failed":
            border, width = QColor(theme.MISSING_COLOUR), 2.4
        elif self.severity == "possible":
            border, width = QColor(theme.FIT_COLOURS["possible"]), 2.0
        if self.isSelected():
            border, width = QColor(theme.SELECTION_COLOUR), 2.6

        shape = QPainterPath()
        if kind == "variable":
            shape.addRoundedRect(body, NODE_HEIGHT / 2, NODE_HEIGHT / 2)
        elif kind == "fork":
            cut, w, h = 16.0, NODE_WIDTH, NODE_HEIGHT
            corners = [(cut, 0), (w - cut, 0), (w, cut), (w, h - cut)]
            corners += [(w - cut, h), (cut, h), (0, h - cut), (0, cut)]
            shape.addPolygon(_polygon(corners))
            shape.closeSubpath()
        else:
            shape.addRoundedRect(body, 8, 8)
        if self.kept:
            painter.setPen(QPen(border, 1.0))
            painter.setBrush(QColor("#ffffff"))
            for back in (6.0, 3.0):
                painter.drawRoundedRect(body.translated(back, back), 8, 8)
        painter.fillPath(shape, QBrush(QColor("#ffffff")))
        clip = QPainterPath()
        clip.addRect(QRectF(0, 0, NODE_WIDTH, HEADER_HEIGHT))
        painter.fillPath(shape.intersected(clip), QBrush(accent))
        painter.setPen(QPen(border, width))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(shape)

        title = QFont()
        title.setBold(True)
        painter.setFont(title)
        painter.setPen(QColor("#ffffff"))
        name = self.real_name()
        _draw_elided(
            painter,
            QRectF(inset, 3 if name else 0, wide, 20 if name else HEADER_HEIGHT),
            self.title(),
        )
        if name:
            mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
            painter.setFont(mono)
            _draw_elided(painter, QRectF(inset, 21, wide, 18), name)

        small = QFont()
        small.setPointSizeF(max(small.pointSizeF() - 1.0, 7.0))
        painter.setFont(small)
        params = settings_text(self.node.name, self.node.params)
        painter.setPen(QColor(theme.TEXT_COLOUR if params else theme.MUTED_COLOUR))
        _draw_elided(
            painter, QRectF(inset, HEADER_HEIGHT + 3, wide, 20), params or self.detail()
        )
        emits, tone = self.rows, theme.MUTED_COLOUR
        if self.rows and self.stale:
            emits += " · before your change"
        elif self.rows.endswith("stopped"):
            tone = theme.FIT_COLOURS["no"]
        elif self.rows:
            tone = theme.FIT_COLOURS["yes"]
        if self.severity == "error":
            emits, tone = "⚠ not known to this talkpipe", theme.FIT_COLOURS["no"]
        elif self.severity == "mismatch":
            emits, tone = "⚠ does not fit what it receives", theme.FIT_COLOURS["no"]
        elif self.missing:
            emits, tone = f"! needs {', '.join(self.missing)}", theme.FIT_COLOURS["no"]
        painter.setPen(QColor(tone))
        _draw_elided(painter, QRectF(inset, HEADER_HEIGHT + 24, wide, 20), emits)
        # a mark on the corner, seen even when the step is selected: red for
        # a step that cannot run (or whose test failed), amber for one whose
        # outside service is untested, green for one whose test passed
        mark_state = "failed" if self.missing else self.check
        if mark_state is not None:
            badge = self.badge()
            left, right = badge.left(), badge.right()
            top, bottom = badge.top(), badge.bottom()
            centre = badge.center().x()
            mark = QPen(QColor("#ffffff"), 2.2)
            mark.setCapStyle(Qt.PenCapStyle.RoundCap)
            mark.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(QPen(QColor("#ffffff"), 1.4))
            painter.setBrush(QBrush(QColor(theme.CHECK_COLOURS[mark_state])))
            if mark_state == "untested":
                # a caution sign: a triangle, so it differs in shape too
                painter.drawPolygon(
                    _polygon(
                        [(centre, top - 1), (right + 1.5, bottom), (left - 1.5, bottom)]
                    )
                )
                mark.setColor(QColor(theme.TEXT_COLOUR))
                mark.setWidthF(1.9)
            else:
                painter.drawEllipse(badge)
            painter.setPen(mark)
            if mark_state in ("untested", "failed"):
                # an exclamation mark, not a cross: a cross reads as "close"
                y0, y1, dot = (6, 10, 13) if mark_state == "untested" else (4, 9, 12.2)
                painter.drawLine(QPointF(centre, top + y0), QPointF(centre, top + y1))
                painter.drawPoint(QPointF(centre, top + dot))
            elif mark_state == "passed":
                tick = [(4.2, 8.4), (7.0, 11.2), (11.8, 5.2)]
                painter.drawPolyline(_polygon(tick).translated(badge.topLeft()))
            else:  # testing
                for dx in (-3.5, 0.0, 3.5):
                    painter.drawPoint(QPointF(centre + dx, badge.center().y()))

        painter.setPen(QPen(accent, 1.5))
        painter.setBrush(QColor("#ffffff"))
        if self.node.kind != "source":
            painter.drawEllipse(_IN_PORT, PORT_RADIUS, PORT_RADIUS)
        painter.setBrush(accent)
        painter.drawEllipse(_OUT_PORT, PORT_RADIUS, PORT_RADIUS)


class LinkItem(QGraphicsPathItem):
    """The curve from one step to the next."""

    def __init__(self, upstream: NodeItem, downstream: NodeItem) -> None:
        super().__init__()
        self.upstream = upstream
        self.downstream = downstream
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.setZValue(0)
        self.refresh()

    #: How far beside a step a link that goes round runs, and how round its
    #: corners are.
    ASIDE = 24.0
    CORNER = 14.0

    def goes_round(self) -> bool:
        """Whether the next step is on a row below and not to the right, as
        where a long pipeline goes on under itself: the link then runs out
        of this step, between the rows and into the next from its left."""
        up, down = self.upstream.pos(), self.downstream.pos()
        between = down.y() - (up.y() + NODE_HEIGHT)
        return down.x() < up.x() + NODE_WIDTH and between >= 2 * self.CORNER

    def _round_path(self, start: QPointF, end: QPointF) -> QPainterPath:
        r = self.CORNER
        out, back = start.x() + self.ASIDE, end.x() - self.ASIDE
        # in the gap just above the next row: after a fork there are the
        # cards of its lower branches between this step and that row
        down_top = self.downstream.pos().y()
        between = down_top - (self.upstream.pos().y() + NODE_HEIGHT)
        middle = down_top - min(between, ROW_HEIGHT - NODE_HEIGHT) / 2
        path = QPainterPath(start)
        path.lineTo(out - r, start.y())
        path.quadTo(out, start.y(), out, start.y() + r)  # down beside the step
        path.lineTo(out, middle - r)
        path.quadTo(out, middle, out - r, middle)  # back between the rows
        path.lineTo(back + r, middle)
        path.quadTo(back, middle, back, middle + r)  # down beside the next
        path.lineTo(back, end.y() - r)
        path.quadTo(back, end.y(), back + r, end.y())  # and into it
        path.lineTo(end)
        return path

    def refresh(self) -> None:
        start, end = self.upstream.out_port(), self.downstream.in_port()
        if self.goes_round():
            path = self._round_path(start, end)
        else:
            reach = max(abs(end.x() - start.x()) / 2, 40.0)
            path = QPainterPath(start)
            path.cubicTo(start + QPointF(reach, 0), end - QPointF(reach, 0), end)
        self.setPath(path)
        colour = QColor("#7b8494")
        if self.downstream.severity in ("mismatch", "error"):
            colour = QColor(theme.FIT_COLOURS["no"])
        elif self.downstream.severity == "possible":
            colour = QColor(theme.FIT_COLOURS["possible"])
        if self.isSelected():
            colour = QColor(theme.SELECTION_COLOUR)
        self.setPen(QPen(colour, 2.4))

    def itemChange(self, change: QGraphicsItem.GraphicsItemChange, value: Any) -> Any:
        if change == QGraphicsItem.GraphicsItemChange.ItemSelectedHasChanged:
            self.refresh()  # the selection colour
        return super().itemChange(change, value)

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: QWidget | None = None,
    ) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(self.pen())
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(self.path())


class FrameItem(QGraphicsObject):
    """A loop: a titled frame. Only its title bar, border and corner handle
    take the mouse, so what is inside can be reached."""

    HANDLE = 16.0

    def __init__(self, loop: Loop) -> None:
        super().__init__()
        self.node = loop
        #: What moves with the frame while it is dragged: its contents.
        self.carried: list[QGraphicsItem] = []
        self._resizing = False
        self.setPos(loop.x, loop.y)
        self.setFlags(_DRAGGABLE)
        self.setToolTip(
            "A loop: the pipelines whose first step is inside this frame run "
            "the number of times set in the Selected step panel. Drag the "
            "title to move it with what is inside, the corner to resize it."
        )
        self.restack()

    def restack(self) -> None:
        # under the steps and links; a frame inside another is the smaller
        # one and goes on top of it
        area = self.node.width * self.node.height
        self.setZValue(-1.0 - min(area / 1e9, 0.9))

    def title(self) -> str:
        times = self.node.times
        return f"LOOP {'?' if times is None else times} TIMES"

    def body(self) -> QRectF:
        return QRectF(0, 0, self.node.width, self.node.height)

    def boundingRect(self) -> QRectF:
        return self.body().adjusted(-4, -4, 4, 4)

    def handle(self) -> QRectF:
        size = self.HANDLE
        return QRectF(self.node.width - size, self.node.height - size, size, size)

    def shape(self) -> QPainterPath:
        outline = QPainterPath()
        outline.addRect(self.body())
        stroker = QPainterPathStroker()
        stroker.setWidth(10)
        path = stroker.createStroke(outline)
        path.addRect(QRectF(0, 0, self.node.width, FRAME_TITLE))
        path.addRect(self.handle())
        return path.simplified()

    def set_size(self, width: float, height: float) -> None:
        self.prepareGeometryChange()
        self.node.width = max(width, FRAME_MIN_WIDTH)
        self.node.height = max(height, FRAME_MIN_HEIGHT)
        self.restack()
        self.update()

    def itemChange(self, change: QGraphicsItem.GraphicsItemChange, value: Any) -> Any:
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange:
            delta = value - self.pos()
            for item in self.carried:
                item.moveBy(delta.x(), delta.y())
        elif change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            self.node.x, self.node.y = self.pos().x(), self.pos().y()
        return super().itemChange(change, value)

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        scene = self.scene()
        if self.handle().contains(event.pos()):
            self._resizing = True
            event.accept()
            return
        super().mousePressEvent(event)
        if isinstance(scene, CanvasScene):
            # Qt itself moves whatever is selected along with the frame
            self.carried = [
                item
                for item in scene.carried_by(self.node.id)
                if not (item.isSelected() and self.isSelected())
            ]

    def mouseMoveEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if self._resizing:
            self.set_size(event.pos().x(), event.pos().y())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        self._resizing = False
        self.carried = []
        super().mouseReleaseEvent(event)

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: QWidget | None = None,
    ) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        accent = QColor(theme.LOOP_COLOUR)
        body = self.body()
        tint = QColor(accent)
        tint.setAlpha(18)
        painter.fillRect(body, tint)
        painter.fillRect(QRectF(0, 0, self.node.width, FRAME_TITLE), accent)
        border = QColor(theme.SELECTION_COLOUR) if self.isSelected() else accent
        pen = QPen(border, 2.6 if self.isSelected() else 1.6)
        pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(body)
        title = QFont()
        title.setBold(True)
        painter.setFont(title)
        painter.setPen(QColor("#ffffff"))
        _draw_elided(
            painter,
            QRectF(10, 0, self.node.width - 20, FRAME_TITLE),
            f"⟳ {self.title()}",
        )
        painter.setPen(QPen(border, 1.6))
        corner = body.bottomRight()
        for inset in (5.0, 10.0, 15.0):
            painter.drawLine(corner - QPointF(inset, 2), corner - QPointF(2, inset))


class CanvasScene(QGraphicsScene):
    """Holds the workflow and keeps the picture of it in step."""

    #: The workflow's structure or a parameter changed.
    workflow_changed = Signal()
    #: A link was made by hand: the id of the step it leads into.
    node_linked = Signal(str)
    #: The user clicked a step or a loop frame: its id. Not sent when a
    #: step is selected any other way (the keyboard, a script, a plugin).
    node_clicked = Signal(str)
    #: The user clicked a step's test mark: its id.
    check_requested = Signal(str)
    #: Something the user should be told (a refused link, for instance).
    message = Signal(str)
    #: A node was added by a drop or a double click: its id.
    node_added = Signal(str)
    #: A step was double-clicked: its id.
    node_opened = Signal(str)
    #: A menu was asked for on a step: its id and where on the screen.
    menu_requested = Signal(str, QPoint)

    def __init__(self, workflow: Workflow | None = None) -> None:
        super().__init__()
        self.workflow = workflow or Workflow()
        self.items_by_id: dict[str, NodeItem] = {}
        self.frames: dict[str, FrameItem] = {}
        self.links: dict[tuple[str, str], LinkItem] = {}
        self._geometry_before: Any = None
        #: How a named segment fits after a given node; set by the window.
        self.fit_lookup: FitLookup = lambda _node_id, _name: None
        self._pending: QGraphicsLineItem | None = None
        self._pending_from: NodeItem | None = None
        self._hinted: NodeItem | None = None
        #: What the outline shows, so a drag that stays put looks nothing up.
        self._hint_key: tuple[Any, ...] | None = None
        self.setBackgroundBrush(QColor(theme.CANVAS_COLOUR))
        self.rebuild()

    # -- building the picture ----------------------------------------------

    def set_workflow(self, workflow: Workflow) -> None:
        self.workflow = workflow
        self.rebuild()
        self.workflow_changed.emit()

    def rebuild(self) -> None:
        # clearing tells who listens that the selection changed: by then
        # nothing may still name an item that is gone
        self.links, self.frames, self.items_by_id = {}, {}, {}
        self.clear()
        self._pending = None
        self._hinted = self._hint_key = None
        self.frames = {
            loop.id: FrameItem(loop) for loop in self.workflow.loops.values()
        }
        self.items_by_id = {n.id: NodeItem(n) for n in self.workflow.nodes.values()}
        for item in [*self.frames.values(), *self.items_by_id.values()]:
            self.addItem(item)
        self._rebuild_links()

    def _rebuild_links(self) -> None:
        for link in self.links.values():
            self.removeItem(link)
        self.links = {}
        items = self.items_by_id
        for upstream, downstream in self.workflow.links:
            if upstream in items and downstream in items:
                link = LinkItem(items[upstream], items[downstream])
                self.addItem(link)
                self.links[(upstream, downstream)] = link

    def refresh_links(self, moved: NodeItem | None = None) -> None:
        """Redraw the links, or only those of the step that ``moved``."""
        for link in self.links.values():
            if moved is None or moved in (link.upstream, link.downstream):
                link.refresh()

    def selected_node(self) -> Node | None:
        """The one selected step or loop frame (a ``Loop``), if there is one."""
        chosen = [
            i for i in self.selectedItems() if isinstance(i, NodeItem | FrameItem)
        ]
        return chosen[0].node if len(chosen) == 1 else None

    def selected_ids(self) -> list[str]:
        """The ids of every selected step."""
        return [i.node.id for i in self.selectedItems() if isinstance(i, NodeItem)]

    def select(self, node_id: str | None) -> None:
        self.clearSelection()
        if node_id in self.items_by_id:
            self.items_by_id[node_id].setSelected(True)
        elif node_id in self.frames:
            self.frames[node_id].setSelected(True)

    # -- loop frames -------------------------------------------------------

    def carried_by(self, loop_id: str) -> list[QGraphicsItem]:
        """The items of everything inside a loop frame."""
        items = {**self.items_by_id, **self.frames}
        return [items[i.id] for i in self.workflow.contents(loop_id) if i.id in items]

    def move_frame(self, loop_id: str, dx: float, dy: float) -> None:
        """Move a loop frame, and what is inside it, as dragging its title does."""
        frame = self.frames[loop_id]
        frame.carried = self.carried_by(loop_id)
        frame.moveBy(dx, dy)
        frame.carried = []
        self.workflow_changed.emit()

    def resize_frame(self, loop_id: str, width: float, height: float) -> None:
        """Resize a loop frame, as dragging its corner does."""
        self.frames[loop_id].set_size(width, height)
        self.workflow_changed.emit()

    def _geometry(self) -> list[tuple[float, ...]]:
        placed = [(n.x, n.y) for n in self.workflow.nodes.values()]
        frames = [(f.x, f.y, f.width, f.height) for f in self.workflow.loops.values()]
        return [*placed, *frames]

    def _place_in_frame(
        self, loop: Loop, width: float = NODE_WIDTH, height: float = NODE_HEIGHT
    ) -> QPointF:
        """Where the next thing put in a loop frame goes: under what is
        there. The frame grows to hold something of this size."""
        y = loop.y + FRAME_TITLE + FRAME_PAD
        for inside in self.workflow.contents(loop.id):
            below = inside.y + ROW_HEIGHT
            if isinstance(inside, Loop):
                below = inside.y + inside.height + FRAME_PAD
            y = max(y, below)
        self.frames[loop.id].set_size(
            max(loop.width, width + 2 * FRAME_PAD),
            max(loop.height, y + height + FRAME_PAD - loop.y),
        )
        return QPointF(loop.x + FRAME_PAD, y)

    # -- editing -----------------------------------------------------------

    def add_component(
        self,
        kind: Kind,
        name: str,
        pos: QPointF | None = None,
        after: str | None = None,
        before: str | None = None,
    ) -> Node:
        """Add a step; a segment, variable or fork given ``after`` is linked
        in after that step. ``kind`` "loop" adds a loop frame.

        With ``before`` the step is put in front of that one instead, which
        moves along to make room: between it and whatever fed it, or, for a
        source, at its head when nothing feeds it yet.

        If the step it follows already fed another one, the new step goes in
        between; after a fork it starts a new branch. With a loop frame as
        ``after`` the step goes inside the frame.
        """
        if name == FLOW_NAMES.get(kind):  # from the component list
            name = _NEW_NAMES[kind]
        after_frame = pos is None and after in self.workflow.loops
        if after_frame and after is not None:
            room = (320.0, 146.0) if kind == "loop" else (NODE_WIDTH, NODE_HEIGHT)
            pos = self._place_in_frame(self.workflow.loops[after], *room)
        if kind in ("source", "loop") or after not in self.workflow.nodes:
            after = None
        if kind == "loop":
            pos = self._free_spot() if pos is None else pos
            loop = self.workflow.add_loop(pos.x(), pos.y())
            if after_frame:  # a loop in a loop starts small enough to fit
                loop.width, loop.height = 320.0, 146.0
            self.frames[loop.id] = FrameItem(loop)
            self.addItem(self.frames[loop.id])
            self.select(loop.id)
            self.node_added.emit(loop.id)
            self.workflow_changed.emit()
            return loop
        if after is not None:
            anchor = self.workflow.nodes[after]
            if pos is None or self._covers(after, pos):
                branches = [
                    self.workflow.nodes[b].y for b in self.workflow.outputs_of(after)
                ]
                if anchor.kind == "fork" and branches:
                    pos = QPointF(anchor.x + COLUMN_WIDTH, max(branches) + ROW_HEIGHT)
                else:
                    pos = QPointF(anchor.x + COLUMN_WIDTH, anchor.y)
        feeder = None
        if before not in self.workflow.nodes or after is not None:
            before = None
        if before is not None:
            feeder = self.workflow.upstream_of(before)
            if kind == "source" and feeder is not None:
                before = feeder = None  # a source cannot go in the middle
        if before is not None and pos is None:
            ahead = self.workflow.nodes[before]
            pos = QPointF(ahead.x, ahead.y)
        pos = self._free_spot() if pos is None else pos
        node = self.workflow.add(name, kind, pos.x(), pos.y())
        self.items_by_id[node.id] = NodeItem(node)
        self.addItem(self.items_by_id[node.id])
        if after is not None:
            following = None
            if self.workflow.nodes[after].kind != "fork":
                following = self.workflow.downstream_of(after)
            self.workflow.connect(after, node.id)
            if following is not None:
                self.workflow.connect(node.id, following)
                self._shift_right(following, NODE_WIDTH + GAP)
        if before is not None:
            self._shift_right(before, NODE_WIDTH + GAP)
            if feeder is not None:
                self.workflow.connect(feeder, node.id)
            self.workflow.connect(node.id, before)
            self.node_linked.emit(before)
        self._rebuild_links()
        self.select(node.id)
        self.node_added.emit(node.id)
        self.workflow_changed.emit()
        return node

    def _covers(self, node_id: str, pos: QPointF) -> bool:
        item = self.items_by_id.get(node_id)
        return item is not None and item.sceneBoundingRect().adjusted(
            -20, -20, 20, 20
        ).contains(pos)

    def _shift_right(self, node_id: str, distance: float) -> None:
        for node in self.workflow.chain_from(node_id):
            item = self.items_by_id.get(node.id)
            if item is not None:
                item.setPos(item.pos().x() + distance, item.pos().y())

    def _free_spot(self) -> QPointF:
        bottom = self.workflow.bottom()
        return QPointF(40, 40 if bottom is None else bottom + 50)

    def connect_nodes(self, upstream: str, downstream: str) -> bool:
        problem = self.workflow.can_connect(upstream, downstream)
        if problem:
            self.message.emit(problem)
            return False
        before = list(self.workflow.links)
        self.workflow.connect(upstream, downstream)
        # outside a fork a step has one input and one output: say which
        # links this replaced
        replaced = [
            f"{self.workflow.label(a)} to {self.workflow.label(b)}"
            for a, b in before
            if (a, b) not in self.workflow.links
        ]
        self._rebuild_links()
        self.node_linked.emit(downstream)
        self.workflow_changed.emit()
        if replaced:
            self.message.emit(
                "A step has one input and one output, so the new link replaced "
                f"the link from {' and from '.join(replaced)}."
            )
        return True

    def delete_selection(self) -> None:
        """Remove the selected links, steps and loop frames.

        A step taken out of the middle leaves its neighbours linked, the
        step where branches rejoin included: the branches then rejoin at the
        step after it. A fork with several branches leaves them as pipelines
        of their own. A loop frame goes alone; what was in it stays.
        """
        selected = self.selectedItems()
        for item in selected:
            if isinstance(item, LinkItem):
                self.workflow.disconnect(item.upstream.node.id, item.downstream.node.id)
            elif isinstance(item, FrameItem):
                self.workflow.remove(item.node.id)
                self.frames.pop(item.node.id, None)
                self.removeItem(item)
        steps = [item for item in selected if isinstance(item, NodeItem)]
        doomed = {item.node.id for item in steps}
        rejoin: list[tuple[str, str]] = []
        for node_id in doomed:
            following = self.workflow.outputs_of(node_id)
            while len(following) == 1 and following[0] in doomed:
                following = self.workflow.outputs_of(following[0])
            if len(following) != 1:
                continue
            others = [
                i for i in self.workflow.inputs_of(following[0]) if i not in doomed
            ]
            for before in self.workflow.inputs_of(node_id):
                # a fork linked straight to where its branches rejoin would
                # be a branch with nothing in it: that branch just goes
                empty = self.workflow.nodes[before].kind == "fork" and others
                if before not in doomed and not empty:
                    rejoin.append((before, following[0]))
        for item in steps:
            self.workflow.remove(item.node.id)
            self.items_by_id.pop(item.node.id, None)
            self.removeItem(item)
        for before, after in rejoin:
            if self.workflow.can_connect(before, after) is None:
                self.workflow.connect(before, after)
        if selected:  # only steps, links and loop frames can be selected
            self._rebuild_links()
            self.workflow_changed.emit()

    def tidy(self, width: float | None = None) -> None:
        """Lay every pipeline out left to right, one under another, with a
        fork's branches stacked and a loop's pipelines inside its frame.
        With ``width``, a pipeline longer than that goes on under itself."""
        self.workflow.tidy(width=width)
        for frame in self.frames.values():
            frame.setPos(frame.node.x, frame.node.y)
            frame.set_size(frame.node.width, frame.node.height)
        for item in self.items_by_id.values():
            item.setPos(item.node.x, item.node.y)  # which redraws its links
        self.workflow_changed.emit()

    # -- where a drop would attach -----------------------------------------

    def attach_target(self, pos: QPointF, kind: str) -> str | None:
        """The step a segment, variable or fork dropped at ``pos`` would be
        linked after."""
        if kind in ("source", "loop"):
            return None
        best: tuple[float, str] | None = None
        for node_id, item in self.items_by_id.items():
            rect = item.sceneBoundingRect()
            dx = max(rect.left() - pos.x(), 0.0, pos.x() - rect.right())
            dy = max(rect.top() - pos.y(), 0.0, pos.y() - rect.bottom())
            distance = (dx * dx + dy * dy) ** 0.5
            if distance <= ATTACH_DISTANCE and (best is None or distance < best[0]):
                best = (distance, node_id)
        return best[1] if best else None

    def _hint(self, item: NodeItem | None, after: str = "", name: str = "") -> None:
        """Outline ``item`` in the colour of how ``name`` fits after the step
        ``after``; no item clears the outline."""
        if (item, after, name) == self._hint_key:
            return
        self._hint_key = (item, after, name)
        if self._hinted is not None and self._hinted is not item:
            self._hinted.set_drop_hint(None)
        self._hinted = item
        if item is not None:
            item.set_drop_hint(self.fit_lookup(after, name) or "unknown")

    def _clear_hint(self) -> None:
        self._hint(None)
        self._hint_key = None  # the workflow may change before the next drag

    # -- drag and drop from the palette ------------------------------------

    def _dragged(self, event: QGraphicsSceneDragDropEvent) -> tuple[str, str] | None:
        data = event.mimeData()
        if not data.hasFormat(MIME_TYPE):
            return None
        return decode(bytes(data.data(MIME_TYPE).data()))

    def dragEnterEvent(self, event: QGraphicsSceneDragDropEvent) -> None:
        if self._dragged(event):
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def drag_over(self, kind: str, name: str, pos: QPointF) -> None:
        """A component is being dragged over ``pos``: outline the step it
        would attach to in the colour of its fit there."""
        target = self.attach_target(pos, kind)
        self._hint(self.items_by_id.get(target) if target else None, target or "", name)

    def drop_component(self, kind: str, name: str, pos: QPointF) -> Node:
        """A component was dropped with its centre at ``pos``."""
        self._clear_hint()
        target = self.attach_target(pos, kind)
        placed = QPointF(pos.x() - NODE_WIDTH / 2, pos.y() - NODE_HEIGHT / 2)
        if kind == "loop":  # held by its title
            placed = QPointF(pos.x() - 40, pos.y() - FRAME_TITLE / 2)
        chosen: Kind = cast("Kind", kind) if kind in theme.KIND_COLOURS else "segment"
        node = self.add_component(chosen, name, placed, target)
        # the dropped step is selected: show its form, as a click on it does
        self.node_clicked.emit(node.id)
        return node

    def dragMoveEvent(self, event: QGraphicsSceneDragDropEvent) -> None:
        if dragged := self._dragged(event):
            self.drag_over(*dragged, event.scenePos())
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dragLeaveEvent(self, event: QGraphicsSceneDragDropEvent) -> None:
        self._clear_hint()
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QGraphicsSceneDragDropEvent) -> None:
        if dragged := self._dragged(event):
            self.drop_component(*dragged, event.scenePos())
            event.acceptProposedAction()
        else:
            self._clear_hint()
            super().dropEvent(event)

    # -- drawing a link by hand --------------------------------------------

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        self._geometry_before = self._geometry()
        pos = event.scenePos()
        if event.button() == Qt.MouseButton.LeftButton:
            zoom = self.views()[0].transform().m11() if self.views() else 1.0
            for item in self.items_by_id.values():
                # the mark tests the step; anywhere else on it selects it
                if item.on_test_mark(pos):
                    self.check_requested.emit(item.node.id)
                    event.accept()
                    return
            for item in self.items_by_id.values():
                if item.on_out_port(pos, zoom):
                    self._pending_from = item
                    self._pending = QGraphicsLineItem(QLineF(item.out_port(), pos))
                    self._pending.setPen(
                        QPen(QColor(theme.SELECTION_COLOUR), 2, Qt.PenStyle.DashLine)
                    )
                    self.addItem(self._pending)
                    event.accept()
                    return
        super().mousePressEvent(event)
        if event.button() == Qt.MouseButton.LeftButton:
            clicked = [
                i for i in self.items(pos) if isinstance(i, NodeItem | FrameItem)
            ]
            if clicked and clicked[0].isSelected():
                self.node_clicked.emit(clicked[0].node.id)

    def mouseDoubleClickEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        under = self._node_at(event.scenePos())
        if under is not None:
            self.node_opened.emit(under.node.id)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event: QGraphicsSceneContextMenuEvent) -> None:
        under = self._node_at(event.scenePos())
        if under is None:
            return
        if not under.isSelected():
            self.select(under.node.id)
        self.menu_requested.emit(under.node.id, event.screenPos())

    def mouseMoveEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if self._pending is not None and self._pending_from is not None:
            origin, pos = self._pending_from, event.scenePos()
            self._pending.setLine(QLineF(origin.out_port(), pos))
            under = self._node_at(pos)
            if under is None or under is origin:
                self._hint(None)
            else:  # outline the step being linked to in the colour of its fit
                self._hint(under, origin.node.id, under.node.name)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if self._pending is not None and self._pending_from is not None:
            self.removeItem(self._pending)
            origin, self._pending, self._pending_from = self._pending_from, None, None
            self._clear_hint()
            target = self._node_at(event.scenePos())
            if target is not None and target is not origin:
                self.connect_nodes(origin.node.id, target.node.id)
            event.accept()
            return
        super().mouseReleaseEvent(event)
        # something was dragged: where a step lies decides the order of the
        # pipelines and which loop frame they are in
        if self._geometry_before not in (None, self._geometry()):
            self.workflow_changed.emit()
        self._geometry_before = None

    def _node_at(self, pos: QPointF) -> NodeItem | None:
        return next((i for i in self.items(pos) if isinstance(i, NodeItem)), None)

    def select_neighbour(self, along: int, across: int) -> None:
        """Move the selection ``along`` its pipeline (-1 back, 1 on; through
        a fork's branches one after another) or ``across`` to the pipeline
        above (-1) or below (1). With nothing selected, the first step is
        selected; from a loop frame, the first step inside it."""
        chains = self.workflow.chains()
        if not chains:
            return
        current = self.selected_node()
        target = chains[0][0]
        if isinstance(current, Loop):
            inside = self.workflow.chains(current.id)
            target = inside[0][0] if inside else target
        elif current is not None:
            row, column = next(
                (r, c)
                for r, chain in enumerate(chains)
                for c, node in enumerate(chain)
                if node.id == current.id
            )
            chain = chains[min(max(row + across, 0), len(chains) - 1)]
            target = chain[min(max(column + along, 0), len(chain) - 1)]
        self.select(target.id)
        for view in self.views():
            view.ensureVisible(self.items_by_id[target.id])

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.delete_selection()
            event.accept()
            return
        if event.key() in _ARROWS and not event.modifiers():
            self.select_neighbour(*_ARROWS[Qt.Key(event.key())])
            event.accept()
            return
        super().keyPressEvent(event)


class CanvasView(QGraphicsView):
    """Scrollable, zoomable view of the canvas."""

    MIN_ZOOM = 0.3
    #: Below this the text on a card is hard to read.
    READABLE = 0.7
    #: The room left around a workflow that is fitted to the view.
    FIT_MARGIN = 30.0
    MAX_ZOOM = 2.5
    ZOOM_STEP = 1.25
    TOOLS_MARGIN = 10
    #: The user zoomed in or out, or back to actual size: the new value.
    zoom_changed = Signal(float)

    def __init__(self, scene: CanvasScene) -> None:
        super().__init__(scene)
        self.tools: QFrame | None = None
        self.cover: QWidget | None = None
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setAcceptDrops(True)
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        self.setSceneRect(QRectF(0, 0, 4000, 3000))
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)

    def drawBackground(self, painter: QPainter, rect: QRectF | QRect) -> None:
        super().drawBackground(painter, rect)
        rect = QRectF(rect)
        painter.setPen(QPen(QColor(theme.GRID_COLOUR), 1))
        step = 40
        left = int(rect.left()) - int(rect.left()) % step
        top = int(rect.top()) - int(rect.top()) % step
        for x in range(left, int(rect.right()) + step, step):
            painter.drawLine(x, int(rect.top()), x, int(rect.bottom()))
        for y in range(top, int(rect.bottom()) + step, step):
            painter.drawLine(int(rect.left()), y, int(rect.right()), y)

    def set_cover(self, cover: QWidget) -> None:
        """Lay ``cover`` over the whole canvas: the page an empty one shows."""
        self.cover = cover
        cover.setParent(self)
        self._place_cover()

    def show_cover(self, on: bool) -> None:
        if self.cover is not None:
            self.cover.setVisible(on)
        # the canvas's own scroll bars would lie over the page
        bars = Qt.ScrollBarPolicy
        policy = bars.ScrollBarAlwaysOff if on else bars.ScrollBarAsNeeded
        self.setHorizontalScrollBarPolicy(policy)
        self.setVerticalScrollBarPolicy(policy)

    def _place_cover(self) -> None:
        if self.cover is not None:
            self.cover.setGeometry(self.rect())
            self.cover.raise_()

    def set_tools(self, actions: list[QAction]) -> None:
        """Show buttons for ``actions`` in the bottom right corner of the
        canvas, over it: what arranges and zooms the drawing sits on it."""
        if self.tools is not None:
            self.tools.deleteLater()
        self.tools = QFrame(self)
        self.tools.setObjectName("canvasTools")
        row = QHBoxLayout(self.tools)
        row.setContentsMargins(4, 4, 4, 4)
        row.setSpacing(2)
        for action in actions:
            button = QToolButton(self.tools)
            button.setDefaultAction(action)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
            button.setCursor(Qt.CursorShape.ArrowCursor)
            row.addWidget(button)
        self.tools.show()
        self._place_tools()

    def _place_tools(self) -> None:
        if self.tools is None:
            return
        # sized here, not when made: the window's style sheet, which pads
        # the buttons, may have been set since
        self.tools.adjustSize()
        # inside the scroll bars: the corner of what is drawn
        shown = self.viewport().geometry()
        self.tools.move(
            shown.x() + shown.width() - self.tools.width() - self.TOOLS_MARGIN,
            shown.y() + shown.height() - self.tools.height() - self.TOOLS_MARGIN,
        )

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._place_tools()
        self._place_cover()

    def zoom(self) -> float:
        """How large the canvas is drawn: 1.0 is actual size."""
        return self.transform().m11()

    def zoom_by(self, factor: float, under_mouse: bool = False) -> None:
        """Enlarge (or with a factor below 1, shrink) the canvas, within
        ``MIN_ZOOM`` and ``MAX_ZOOM``. What stays in place is the middle of
        the view, or with ``under_mouse`` what the pointer is over."""
        target = min(max(self.zoom() * factor, self.MIN_ZOOM), self.MAX_ZOOM)
        factor = target / self.zoom()
        if abs(factor - 1.0) < 1e-6:
            return
        Anchor = QGraphicsView.ViewportAnchor
        self.setTransformationAnchor(
            Anchor.AnchorUnderMouse if under_mouse else Anchor.AnchorViewCenter
        )
        self.scale(factor, factor)
        self.zoom_changed.emit(self.zoom())

    def zoom_in(self) -> None:
        self.zoom_by(self.ZOOM_STEP)

    def zoom_out(self) -> None:
        self.zoom_by(1 / self.ZOOM_STEP)

    def wheelEvent(self, event: QWheelEvent) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            # Ctrl (Cmd on a Mac) and the wheel; a touchpad pinch arrives
            # this way on Linux and Windows
            if event.angleDelta().y():
                up = event.angleDelta().y() > 0
                self.zoom_by(1.15 if up else 1 / 1.15, under_mouse=True)
            event.accept()
            return
        super().wheelEvent(event)

    def viewportEvent(self, event: QEvent) -> bool:
        # a pinch on a Mac's trackpad
        if (
            isinstance(event, QNativeGestureEvent)
            and event.gestureType() == Qt.NativeGestureType.ZoomNativeGesture
        ):
            self.zoom_by(1.0 + event.value(), under_mouse=True)
            return True
        return super().viewportEvent(event)

    def reset_zoom(self) -> None:
        self.resetTransform()
        self.zoom_changed.emit(self.zoom())

    def reveal(self, item: QGraphicsItem) -> None:
        """Bring a new step into view without losing the rest: scroll when
        everything fits at this zoom, otherwise zoom out to fit, as long as
        the cards can be read, and scroll to the new one after that."""
        bounds = self.scene().itemsBoundingRect().adjusted(-30, -30, 30, 30)
        shown = self.mapToScene(self.viewport().rect()).boundingRect()
        if bounds.width() <= shown.width() and bounds.height() <= shown.height():
            if not shown.contains(bounds):
                self.centerOn(bounds.center())
        elif not shown.contains(item.sceneBoundingRect()) or not shown.contains(bounds):
            self.zoom_to_fit(self.READABLE)
            self.ensureVisible(item.sceneBoundingRect(), 30, 30)

    def zoom_to_read(self) -> None:
        """Show every step if they can be read then, else from the first on."""
        self.zoom_to_fit(self.READABLE)
        items = self.scene().items() if self.scene() is not None else []
        shown = self.mapToScene(self.viewport().rect()).boundingRect()
        bounds = self.scene().itemsBoundingRect() if items else shown
        if bounds.width() > shown.width():
            bar = self.horizontalScrollBar()
            bar.setValue(
                bar.value() + round(self.zoom() * (bounds.left() - 30 - shown.left()))
            )

    def fit(self) -> None:
        """Show every step at once. A workflow wider than the view at full
        size is first laid out again within its width, a long pipeline
        going on under itself, so that it does not run off the edge or
        shrink until it cannot be read; then the view is fitted to it."""
        scene = self.scene()
        if isinstance(scene, CanvasScene) and scene.items():
            margin = 2 * self.FIT_MARGIN
            wide = self.viewport().width() - margin
            high = self.viewport().height() - margin
            if scene.itemsBoundingRect().width() > wide and wide > 0 and high > 0:
                # rows as long as the view is wide at full size make a long
                # workflow tall, and it shrinks to fit after all: longer
                # rows, shown smaller, can leave it larger. Take the zoom
                # that shows it largest, the fuller size when two tie.
                flow = scene.workflow
                best, best_zoom = wide, 0.0
                for zoom in (1.0, 0.9, 0.8, 0.7, 0.6, 0.5, 0.4, self.MIN_ZOOM):
                    flow.tidy(width=wide / zoom)
                    right, bottom = flow.extent()
                    fits = min(wide / right, high / bottom, 1.0)
                    if fits > best_zoom + 1e-9:
                        best, best_zoom = wide / zoom, fits
                scene.tidy(width=best)
        self.zoom_to_fit()

    def zoom_to_fit(self, least: float = 0.0) -> None:
        """Show every step, shrinking the view if needed (never enlarging),
        and not below ``least``."""
        scene = self.scene()
        if scene is None or not scene.items():
            return
        self.resetTransform()
        bounds = scene.itemsBoundingRect().adjusted(-30, -30, 30, 30)
        visible = self.viewport().rect()
        factor = min(
            visible.width() / bounds.width(), visible.height() / bounds.height(), 1.0
        )
        factor = max(factor, self.MIN_ZOOM, least)
        self.scale(factor, factor)
        self.centerOn(bounds.center())
