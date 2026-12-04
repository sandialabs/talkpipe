"""The list of components to drag onto the canvas.

Under "Flow" are ChatterLang's own constructs: a variable, a fork and a loop.

When a step on the canvas is selected, every segment is marked by how well
it fits after that step: fits, may fit, cannot tell, does not fit.
"""

from __future__ import annotations

import html
from collections.abc import Sequence

from PySide6.QtCore import QEvent, QMimeData, QObject, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QKeyEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QGridLayout,
    QLabel,
    QLineEdit,
    QSplitter,
    QTextBrowser,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from talkpipe.app.composer.components import Component, Fit
from talkpipe.app.composer.script import format_value
from talkpipe.app.composer.ui import theme

MIME_TYPE = "application/x-talkpipe-component"
_COMPONENT_ROLE = Qt.ItemDataRole.UserRole


def encode(component: Component) -> bytes:
    return f"{component.kind}\n{component.name}".encode()


def decode(data: bytes) -> tuple[str, str] | None:
    kind, _, name = data.decode("utf-8", "replace").partition("\n")
    return (kind, name) if kind in theme.KIND_COLOURS and name else None


def suggestion_text(params: dict[str, object]) -> str:
    return ", ".join(f"{k}={format_value(v)}" for k, v in params.items())


_SORT_ROLE = Qt.ItemDataRole.UserRole + 1
#: Shown in the help pane until a component is clicked. Real text rather
#: than a placeholder, which Qt cuts off after its first line.
HELP_HINT = (
    "Click a component to read what it does and the parameters it takes. "
    "Drag it onto the canvas, or double-click it (or press Enter) to add it "
    "after the selected step."
)


class _Item(QTreeWidgetItem):
    """Sorts by fit first, then by name."""

    def __lt__(self, other: QTreeWidgetItem) -> bool:
        return str(self.data(0, _SORT_ROLE)) < str(other.data(0, _SORT_ROLE))


class _Tree(QTreeWidget):
    #: Enter was pressed on the current item.
    entered = Signal()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.entered.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def mimeData(self, items: Sequence[QTreeWidgetItem]) -> QMimeData:
        data = QMimeData()
        for item in items:
            component = item.data(0, _COMPONENT_ROLE)
            if isinstance(component, Component):
                data.setData(MIME_TYPE, encode(component))
                break
        return data


class Palette(QWidget):
    """Searchable tree of flow constructs, sources and segments, coloured
    by fit."""

    #: A component was double-clicked (or Enter pressed on it): add it after
    #: the selected step.
    activated = Signal(str, str)

    def __init__(self, components: Sequence[Component]) -> None:
        super().__init__()
        self._components = list(components)
        self._fits: dict[str, Fit] | None = None
        self._after: str | None = None
        self._items: dict[tuple[str, str], QTreeWidgetItem] = {}

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search components")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._apply_filter)
        # Enter or Down in the search box goes on to the matches
        self.search.returnPressed.connect(self.focus_first_match)
        self.search.installEventFilter(self)

        self.context = QLabel()
        self.context.setObjectName("muted")
        self.context.setWordWrap(True)

        self.only_fitting = QCheckBox("Hide what does not fit")
        self.only_fitting.toggled.connect(self._apply_filter)

        self.tree = _Tree()
        self.tree.setHeaderHidden(True)
        self.tree.setDragEnabled(True)
        self.tree.setRootIsDecorated(True)
        self.tree.setUniformRowHeights(True)
        self.tree.itemDoubleClicked.connect(self._on_double_click)
        self.tree.entered.connect(self.add_current)
        self.tree.currentItemChanged.connect(lambda *_: self._show_help())

        self.help = QTextBrowser()
        self.help.setObjectName("help")
        self.help.setOpenLinks(False)

        bold = QFont()
        bold.setBold(True)
        self._groups: dict[str, QTreeWidgetItem] = {}
        for kinds, title in (
            (("variable", "fork", "loop"), "Flow"),
            (("source",), "Sources"),
            (("segment",), "Segments"),
        ):
            group = QTreeWidgetItem([title])
            group.setFont(0, bold)
            group.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.tree.addTopLevelItem(group)
            self._groups.update(dict.fromkeys(kinds, group))
        for component in self._components:
            item = _Item([component.name])
            item.setData(0, _COMPONENT_ROLE, component)
            item.setFlags(
                Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsSelectable
                | Qt.ItemFlag.ItemIsDragEnabled
            )
            self._groups[component.kind].addChild(item)
            self._items[(component.kind, component.name)] = item
        self.tree.expandAll()

        # two rows: five entries in one would set the pane's minimum width
        legend = QGridLayout()
        legend.setContentsMargins(0, 0, 0, 0)
        legend.setHorizontalSpacing(10)
        legend.setVerticalSpacing(2)
        for at, status in enumerate(("yes", "any", "possible", "unknown", "no")):
            entry = QLabel(
                f'<span style="color:{theme.FIT_COLOURS[status]}">&#9679;</span> '
                f"{theme.FIT_LABELS[status]}"
            )
            entry.setToolTip(theme.FIT_HELP[status])
            legend.addWidget(entry, at // 3, at % 3)
        legend.setColumnStretch(3, 1)
        self.legend = QWidget()
        self.legend.setLayout(legend)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.addWidget(self.search)
        layout.addWidget(self.context)
        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(self.tree)
        split.addWidget(self.help)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        split.setChildrenCollapsible(False)
        layout.addWidget(split, 1)
        layout.addWidget(self.only_fitting)
        layout.addWidget(self.legend)
        self.set_context(None, None)

    # -- fit context -------------------------------------------------------

    def set_context(self, fits: dict[str, Fit] | None, after: str | None) -> None:
        """Mark every component for the step named ``after`` (None: no step).

        ``fits`` maps segment names to how they fit after that step; ``None``
        when nothing is selected or no type information is available.
        """
        self._fits = fits
        self._after = after
        if after is None:
            self.context.setText(
                "Drag a source onto the canvas to start a pipeline, then "
                "select a step to see what can follow it."
            )
        elif fits is None:
            self.context.setText(f"After <b>{html.escape(after)}</b>")
        else:
            counts = dict.fromkeys(theme.FIT_ORDER, 0)
            for component in self._components:
                if component.kind == "segment" and component.name in fits:
                    counts[fits[component.name].shade] += 1
            if sum(counts[s] for s in ("yes", "any", "possible", "no")) == 0:
                self.context.setText(
                    f"After <b>{html.escape(after)}</b>: what it emits is not "
                    "known, so nothing can be ruled in or out."
                )
            else:
                self.context.setText(
                    f"After <b>{html.escape(after)}</b>: {counts['yes']} made "
                    f"for it, {counts['any']} take anything, "
                    f"{counts['possible']} may fit, {counts['no']} do not"
                )
        self.only_fitting.setEnabled(fits is not None)
        self.legend.setVisible(fits is not None)
        for component in self._components:
            self._decorate(component)
        self._groups["segment"].sortChildren(0, Qt.SortOrder.AscendingOrder)
        # with a step selected only segments can follow: fold the sources away
        self._groups["source"].setExpanded(after is None)
        self._apply_filter()
        self._show_help()

    def fit_of(self, component: Component) -> Fit | None:
        if component.kind != "segment" or self._fits is None:
            return None
        return self._fits.get(component.name)

    def _decorate(self, component: Component) -> None:
        item = self._items[(component.kind, component.name)]
        fit = self.fit_of(component)
        font = QFont()
        colour = QColor(theme.TEXT_COLOUR)
        if component.kind == "source":
            icon = theme.dot_icon(theme.SOURCE_COLOUR, hollow=self._after is not None)
            if self._after is not None:
                colour = QColor(theme.MUTED_COLOUR)
        elif component.kind != "segment":
            icon = theme.dot_icon(theme.KIND_COLOURS[component.kind])
        elif fit is None:
            icon = theme.dot_icon(theme.SEGMENT_COLOUR, hollow=True)
        else:
            icon = theme.dot_icon(theme.FIT_COLOURS[fit.shade])
            if fit.shade == "yes":
                font.setBold(True)
            elif fit.status == "no":
                font.setStrikeOut(True)
                colour = QColor(theme.MUTED_COLOUR)
            elif fit.status == "unknown":
                colour = QColor(theme.MUTED_COLOUR)
        item.setIcon(0, icon)
        item.setFont(0, font)
        item.setForeground(0, QBrush(colour))
        item.setToolTip(0, self._tooltip(component, fit))
        # sort key: fitting first, then by name
        rank = theme.FIT_ORDER[fit.shade] if fit else 0
        item.setData(0, _SORT_ROLE, f"{rank}{component.name.lower()}")

    def _tooltip(self, component: Component, fit: Fit | None) -> str:
        lines = [f"<b>{html.escape(component.name)}</b>"]
        if component.summary:
            lines.append(html.escape(component.summary))
        if component.declared:
            if component.kind == "segment":
                lines.append(f"<i>Needs:</i> {html.escape(component.requires)}")
            lines.append(f"<i>Emits:</i> {html.escape(component.emits)}")
        elif component.kind in ("source", "segment"):
            lines.append("<i>Does not declare its input or output types.</i>")
        if fit is not None:
            tone = theme.FIT_COLOURS[fit.shade]
            verdict = f'<span style="color:{tone}"><b>{theme.FIT_LABELS[fit.shade]}</b></span>'
            if self._after:
                verdict += f" after {html.escape(self._after)}"
            lines.append(verdict)
            if fit.params:
                lines.append(
                    f"Suggested: <code>{html.escape(suggestion_text(fit.params))}</code>"
                )
            if fit.status != "no" and fit.emits:
                lines.append(f"Would then emit: {html.escape(fit.emits)}")
            if fit.note:
                lines.append(html.escape(fit.note))
        return "<br>".join(lines)

    # -- help --------------------------------------------------------------

    def current_component(self) -> Component | None:
        item = self.tree.currentItem()
        component = item.data(0, _COMPONENT_ROLE) if item is not None else None
        return component if isinstance(component, Component) else None

    def show_component(self, kind: str, name: str) -> None:
        """Make a component the current one, as a click on it does."""
        self.tree.setCurrentItem(self._items[(kind, name)])

    def help_html(self, component: Component) -> str:
        """Everything known about a component, for reading before using it."""
        fit = self.fit_of(component)
        parts = [self._tooltip(component, fit)]
        # the docstring opens with the summary, which the header already shows
        detail = component.doc.strip().removeprefix(component.summary).strip()
        if detail:
            parts.append(
                '<p style="white-space:pre-wrap">' + html.escape(detail) + "</p>"
            )
        if component.params:
            rows = []
            for param in component.params:
                meta = " · ".join(
                    part
                    for part in (
                        "required" if param.required else "",
                        html.escape(param.annotation),
                        f"default {html.escape(param.default)}"
                        if param.default not in ("", "None")
                        else "",
                    )
                    if part
                )
                rows.append(
                    f"<li><b>{html.escape(param.name)}</b>"
                    + (
                        f' <span style="color:{theme.MUTED_COLOUR}">{meta}</span>'
                        if meta
                        else ""
                    )
                    + (
                        f"<br>{html.escape(param.description)}"
                        if param.description
                        else ""
                    )
                    + "</li>"
                )
            parts.append("<p><b>Parameters</b></p><ul>" + "".join(rows) + "</ul>")
        else:
            parts.append("<p>No parameters.</p>")
        return "".join(parts)

    def _show_help(self) -> None:
        component = self.current_component()
        if component is None:
            self.help.setHtml(
                f'<p style="color:{theme.MUTED_COLOUR}">{html.escape(HELP_HINT)}</p>'
            )
        else:
            self.help.setHtml(self.help_html(component))

    # -- filtering ---------------------------------------------------------

    def _apply_filter(self) -> None:
        needle = self.search.text().strip().lower()
        hide_unfit = self.only_fitting.isChecked() and self._fits is not None
        for component in self._components:
            item = self._items[(component.kind, component.name)]
            matches = (
                not needle
                or needle in component.name.lower()
                or needle in component.summary.lower()
            )
            fit = self.fit_of(component)
            unfit = hide_unfit and fit is not None and fit.status == "no"
            item.setHidden(not matches or unfit)

    def _on_double_click(self, item: QTreeWidgetItem) -> None:
        component = item.data(0, _COMPONENT_ROLE)
        if isinstance(component, Component):
            self.activated.emit(component.kind, component.name)

    def add_current(self) -> None:
        """Add the highlighted component, as a double click on it does."""
        component = self.current_component()
        if component is not None:
            self.activated.emit(component.kind, component.name)

    def focus_first_match(self) -> None:
        """Move from the search box to the list, onto the first component
        shown (or the highlighted one, if it is still shown)."""
        current = self.tree.currentItem()
        if self.current_component() is None or current is None or current.isHidden():
            for group in (self._groups[k] for k in ("loop", "source", "segment")):
                shown = [
                    child
                    for i in range(group.childCount())
                    if (child := group.child(i)) is not None and not child.isHidden()
                ]
                if shown and group.isExpanded():
                    self.tree.setCurrentItem(shown[0])
                    break
        self.tree.setFocus()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if (
            watched is self.search
            and isinstance(event, QKeyEvent)
            and event.type() == QEvent.Type.KeyPress
            and event.key() == Qt.Key.Key_Down
        ):
            self.focus_first_match()
            return True
        return super().eventFilter(watched, event)

    def visible_names(self, kind: str) -> list[str]:
        """Names currently shown under one group, in display order."""
        group = self._groups[kind]
        children = [group.child(i) for i in range(group.childCount())]
        return [c.text(0) for c in children if c is not None and not c.isHidden()]
