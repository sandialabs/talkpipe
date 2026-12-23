"""The list of components to drag onto the canvas.

Under "Flow" are ChatterLang's own constructs: a variable, a fork and a loop.

When a step on the canvas is selected, every segment is marked by how well
it fits after that step: fits, may fit, cannot tell, does not fit.
"""

from __future__ import annotations

import html
from collections import Counter
from collections.abc import Callable, Collection, Mapping, Sequence
from typing import Any

from PySide6.QtCore import QEvent, QMimeData, QObject, QPoint, Qt, QUrl, Signal
from PySide6.QtGui import QAction, QActionGroup, QBrush, QColor, QFont, QKeyEvent
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSplitter,
    QTextBrowser,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from talkpipe.app.composer import purposes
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
    "next to the step the list is about."
)


class _Item(QTreeWidgetItem):
    """Sorts by fit first, then by name."""

    def __lt__(self, other: QTreeWidgetItem) -> bool:
        return str(self.data(0, _SORT_ROLE)) < str(other.data(0, _SORT_ROLE))


class _Tree(QTreeWidget):
    #: Enter was pressed on the current item.
    entered = Signal()
    delete_pressed = Signal()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.delete_pressed.emit()
            event.accept()
            return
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
    #: The user switched the list: True for what can come before the step.
    direction_changed = Signal(bool)
    #: The module file named in a component's help was clicked: its path.
    module_clicked = Signal(str)
    #: Nothing answers the search: write a step for what was asked, or put a
    #: request for it together for an AI assistant.
    step_wanted = Signal(str)
    request_wanted = Signal(str)
    #: One of the user's own steps is to be deleted: its name.
    delete_wanted = Signal(str)
    #: Open one of the user's own steps, by its name.
    look_wanted = Signal(str)

    def __init__(
        self,
        components: Sequence[Component],
        mine: Collection[str] = (),
        status_of: Callable[[str], str] = lambda _name: "",
    ) -> None:
        super().__init__()
        #: The names of the steps the user has kept.
        self._mine = frozenset(mine)
        self._status_of = status_of
        self._components = list(components)
        self._fits: dict[tuple[str, str], Fit] | None = None
        self._after: str | None = None
        self._before = False
        self._legend: dict[str, QLabel] = {}
        self._items: dict[tuple[str, str], QTreeWidgetItem] = {}

        self.search = QLineEdit()
        self.search.setPlaceholderText("What do you want to do? average, filter, csv…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._apply_filter)
        # Enter or Down in the search box goes on to the matches
        self.search.returnPressed.connect(self.focus_first_match)
        self.search.installEventFilter(self)

        self.context = QLabel()
        self.context.setObjectName("muted")
        self.context.setWordWrap(True)

        # for whoever looks closer: which side of the step the list is about,
        # what the colours mean, and leaving out what does not fit
        self.follows = QAction("Mark what can come after the step", self)
        self.follows.setToolTip(
            "Mark each component by whether it can take what the step emits."
        )
        self.precedes = QAction("Mark what can come before the step", self)
        self.precedes.setToolTip(
            "Mark each component by whether it emits what the step needs. "
            "A source has nothing before it."
        )
        self._direction = QActionGroup(self)
        for action in (self.follows, self.precedes):
            action.setCheckable(True)
            self._direction.addAction(action)
        self.follows.setChecked(True)
        self._direction.triggered.connect(
            lambda action: self.direction_changed.emit(action is self.precedes)
        )
        self.only_fitting = QAction("Hide what does not fit", self)
        self.only_fitting.setCheckable(True)
        self.only_fitting.toggled.connect(self._apply_filter)
        self.explain = QAction("Explain the colours", self)
        self.explain.setCheckable(True)
        self.explain.toggled.connect(lambda _: self._show_legend())
        self.more = QToolButton()
        self.more.setText("⋯")
        self.more.setStyleSheet("QToolButton::menu-indicator { image: none; }")
        self.more.setToolTip("How the list is marked")
        self.more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self.more)
        menu.addActions([self.follows, self.precedes])
        menu.addSeparator()
        menu.addActions([self.only_fitting, self.explain])
        self.more.setMenu(menu)

        self.nothing = QLabel()
        self.nothing.setWordWrap(True)
        self.write_it = QPushButton("Write a step for it…")
        self.write_it.setToolTip(
            "Start a Python file with one step in it. It appears here when you save it."
        )
        self.write_it.clicked.connect(lambda: self.step_wanted.emit(self._asked()))
        self.request_it = QPushButton("Copy a request for your AI assistant…")
        self.request_it.clicked.connect(lambda: self.request_wanted.emit(self._asked()))
        self.none_found = QWidget()
        column = QVBoxLayout(self.none_found)
        column.setContentsMargins(0, 0, 0, 0)
        for widget in (self.nothing, self.write_it, self.request_it):
            column.addWidget(widget)
        self.none_found.hide()

        self.tree = _Tree()
        self.tree.setHeaderHidden(True)
        self.tree.setColumnCount(2)  # what it is called here, and in code
        self.tree.header().setStretchLastSection(True)
        self.tree.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tree.setIndentation(12)
        self.tree.setDragEnabled(True)
        self.tree.setRootIsDecorated(True)
        self.tree.setUniformRowHeights(True)
        self.tree.itemDoubleClicked.connect(self._activate)
        self.tree.entered.connect(self.add_current)
        self.tree.currentItemChanged.connect(lambda *_: self._show_help())
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._show_menu)
        self.tree.delete_pressed.connect(self._delete_current)

        self.help = QTextBrowser()
        self.help.setObjectName("help")
        self.help.setOpenLinks(False)
        self.help.anchorClicked.connect(self._on_link)

        bold = QFont()
        bold.setBold(True)
        self._groups: dict[str, QTreeWidgetItem] = {}
        for title in purposes.groups(self._components):
            group = QTreeWidgetItem([title])
            group.setFont(0, bold)
            group.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.tree.addTopLevelItem(group)
            group.setFirstColumnSpanned(True)
            self._groups[title] = group
        for component in self._components:
            mark = ""
            if component.out_of_sync:
                mark = " (out of sync)"
            elif component.replaces:
                mark = f" (replaces {component.replaces})"
            title = purposes.title_of(component.name, component.kind)
            item = _Item(
                [title + mark, "" if title == component.name else component.name]
            )
            item.setForeground(1, QBrush(QColor(theme.MUTED_COLOUR)))
            item.setData(0, _COMPONENT_ROLE, component)
            item.setFlags(
                Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsSelectable
                | Qt.ItemFlag.ItemIsDragEnabled
            )
            group_name = purposes.group_of(component, component.name in self._mine)
            self._groups[group_name].addChild(item)
            self._items[(component.kind, component.name)] = item
        self._fold()
        self.tree.resizeColumnToContents(0)
        self.tree.setColumnWidth(0, min(self.tree.columnWidth(0), 230))

        # two rows: five entries in one would set the pane's minimum width
        legend = QGridLayout()
        legend.setContentsMargins(0, 0, 0, 0)
        legend.setHorizontalSpacing(10)
        legend.setVerticalSpacing(2)
        for at, status in enumerate(("yes", "any", "possible", "unknown", "no")):
            entry = QLabel()  # its text: set_context
            self._legend[status] = entry
            legend.addWidget(entry, at // 3, at % 3)
        legend.setColumnStretch(3, 1)
        self.legend = QWidget()
        self.legend.setLayout(legend)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        top = QHBoxLayout()
        top.addWidget(self.search, 1)
        top.addWidget(self.more)
        layout.addLayout(top)
        layout.addWidget(self.context)
        layout.addWidget(self.none_found)
        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(self.tree)
        split.addWidget(self.help)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        split.setChildrenCollapsible(False)
        layout.addWidget(split, 1)
        layout.addWidget(self.legend)
        self._context: tuple[Any, ...] | None = None
        self.set_context(None, None)

    # -- fit context -------------------------------------------------------

    def set_direction(self, before: bool, enabled: bool = True) -> None:
        """Show which list is on, and whether it can be switched."""
        (self.precedes if before else self.follows).setChecked(True)
        self.follows.setEnabled(enabled)
        self.precedes.setEnabled(enabled)

    def set_context(
        self,
        fits: Mapping[Any, Fit] | None,
        after: str | None,
        *,
        before: bool = False,
        inferred: bool = False,
        message: str = "",
    ) -> None:
        """Mark every component for the step named ``after`` (None: no step).

        ``fits`` says how each component fits after that step (by segment
        name) or, with ``before``, in front of it (by ``(kind, name)``);
        ``None`` when there is no step or no type information. ``inferred``
        says the step was not selected but taken from the pipeline's end.
        ``message`` replaces the line above the list.
        """
        normalised: dict[tuple[str, str], Fit] | None = None
        if fits is not None:
            normalised = {
                key if isinstance(key, tuple) else ("segment", key): fit
                for key, fit in fits.items()
            }
        # the window asks again after every change: mark ~200 entries only
        # when what they would show has changed
        context = (normalised, after, before, inferred, message)
        if context == self._context:
            return
        self._context = context
        self._fits = normalised
        self._after = after
        self._before = before and after is not None
        # _decorate marks each entry and returns its fit
        fits_found = (self._decorate(component) for component in self._components)
        counts = Counter(fit.shade for fit in fits_found if fit is not None)
        side = "Before" if self._before else "After"
        where = ""
        if after is not None:
            where = f"{side} <b>{html.escape(after)}</b>"
        said = ""
        if after is not None and inferred:
            end = "first" if self._before else "last"
            where += f" (the {end} step, as none is selected)"
        if message:
            text = message
        elif after is None:
            text = (
                "Start with your data: double-click how to open it, or drag it "
                "onto the canvas."
            )
        elif self._fits is None:
            text = where
        elif sum(counts[s] for s in ("yes", "any", "possible", "no")) == 0:
            known = "needs" if self._before else "emits"
            text = (
                f"{where}: what it {known} is not known, so nothing can be ruled "
                "in or out."
            )
        else:
            yes, anything = "made for it", "take anything"
            if self._before:
                yes, anything = "emit what it asks for", "emit something it takes"
            text = f"{where}: double-click a step to add it."
            said = (
                f"{counts['yes']} {yes}, {counts['any']} {anything}, "
                f"{counts['possible']} may fit, {counts['no']} do not."
            )
        self.context.setText(text)
        self.context.setToolTip(said)
        if not self._asked():
            self._fold()
        self.only_fitting.setEnabled(self._fits is not None)
        self._show_legend()
        for status, entry in self._legend.items():
            entry.setText(
                f'<span style="color:{theme.FIT_COLOURS[status]}">&#9679;</span> '
                f"{self._label(status)}"
            )
            entry.setToolTip(
                (theme.BEFORE_HELP if self._before else theme.FIT_HELP)[status]
            )
        for group in self._groups.values():
            group.sortChildren(0, Qt.SortOrder.AscendingOrder)
        self._apply_filter()
        self._show_help()

    def _show_legend(self) -> None:
        self.legend.setVisible(self.explain.isChecked() and self._fits is not None)

    def _fold(self) -> None:
        """Every group open but the long ones for later."""
        for title, group in self._groups.items():
            later = title == purposes.START and self._after is not None
            group.setExpanded(title != purposes.OTHER and (self._before or not later))

    def _label(self, shade: str) -> str:
        if self._before and shade in theme.BEFORE_LABELS:
            return theme.BEFORE_LABELS[shade]
        return theme.FIT_LABELS[shade]

    def fit_of(self, component: Component) -> Fit | None:
        if self._fits is None:
            return None
        return self._fits.get((component.kind, component.name))

    def _decorate(self, component: Component) -> Fit | None:
        """Mark ``component``'s entry for the context; its fit there."""
        item = self._items[(component.kind, component.name)]
        fit = self.fit_of(component)
        font = QFont()
        colour = QColor(theme.TEXT_COLOUR)
        if component.kind not in ("source", "segment"):
            icon = theme.dot_icon(theme.KIND_COLOURS[component.kind])
        elif component.kind == "source" and fit is None:
            icon = theme.dot_icon(theme.SOURCE_COLOUR, hollow=self._after is not None)
            if self._after is not None:
                colour = QColor(theme.MUTED_COLOUR)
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
        item.setData(
            0,
            _SORT_ROLE,
            f"{rank}{purposes.order_of(component):03}{component.name.lower()}",
        )
        return fit

    def _tooltip(self, component: Component, fit: Fit | None) -> str:
        title = purposes.title_of(component.name, component.kind)
        lines = [f"<b>{html.escape(title)}</b>"]
        if title != component.name:
            lines[0] += f" &nbsp;<code>{html.escape(component.name)}</code>"
        if component.summary:
            lines.append(html.escape(component.summary))
        if component.module:
            # the href is not read: the click is about the component shown
            if component.name in self._mine:
                lines.append(html.escape(self._status_of(component.name)))
            lines.append(
                f'<i>From</i> <a href="#module">{html.escape(component.module)}</a>'
            )
        if component.replaces:
            lines.append(
                f'<span style="color:{theme.FIT_COLOURS["possible"]}"><b>Replaces '
                f"{html.escape(component.replaces)} of this name.</b></span>"
            )
        if component.out_of_sync:
            lines.append(
                f'<span style="color:{theme.FIT_COLOURS["no"]}"><b>Out of sync:'
                f"</b></span> its file no longer loads "
                f"({html.escape(component.out_of_sync)}). This is the file's "
                "last good version; Run and Serve read the file itself, and "
                "fail until it loads again."
            )
        if component.declared:
            if component.kind == "segment":
                lines.append(f"<i>Needs:</i> {html.escape(component.requires)}")
            lines.append(f"<i>Emits:</i> {html.escape(component.emits)}")
        elif component.kind in ("source", "segment"):
            lines.append("<i>Does not declare its input or output types.</i>")
        if fit is not None:
            tone = theme.FIT_COLOURS[fit.shade]
            verdict = (
                f'<span style="color:{tone}"><b>{self._label(fit.shade)}</b></span>'
            )
            if self._after:
                side = "before" if self._before else "after"
                verdict += f" {side} {html.escape(self._after)}"
            lines.append(verdict)
            if fit.params:
                lines.append(
                    f"Suggested: <code>{html.escape(suggestion_text(fit.params))}</code>"
                )
            if fit.status not in ("no", "unknown") and fit.emits:
                together = f"{self._after} would" if self._before else "Would"
                lines.append(f"{together} then emit: {html.escape(fit.emits)}")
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
        if component.name in self._mine:
            parts.append('<p><a href="#delete">Delete this step…</a></p>')
        # the docstring opens with the summary, which the header already shows
        detail = component.doc.strip().removeprefix(component.summary).strip()
        if detail:
            parts.append(
                '<p style="white-space:pre-wrap">' + html.escape(detail) + "</p>"
            )
        if component.params:
            rows = []
            for param in component.params:
                meta = ["required"] if param.required else []
                if param.annotation:
                    meta.append(html.escape(param.annotation))
                if param.default not in ("", "None"):
                    meta.append(f"default {html.escape(param.default)}")
                row = f"<li><b>{html.escape(param.name)}</b>"
                if meta:
                    row += f' <span style="color:{theme.MUTED_COLOUR}">'
                    row += " · ".join(meta) + "</span>"
                if param.description:
                    row += f"<br>{html.escape(param.description)}"
                rows.append(row + "</li>")
            parts.append("<p><b>Parameters</b></p><ul>" + "".join(rows) + "</ul>")
        else:
            parts.append("<p>No parameters.</p>")
        return "".join(parts)

    def _delete_current(self) -> None:
        component = self.current_component()
        if component is not None and component.name in self._mine:
            self.delete_wanted.emit(component.name)

    def menu_for(self, component: Component) -> QMenu:
        """What can be done with a component of the list."""
        menu = QMenu(self)
        menu.addAction("Add to the canvas", self.add_current)
        if component.name in self._mine:
            name = component.name
            menu.addAction("Look inside", lambda: self.look_wanted.emit(name))
            menu.addSeparator()
            menu.addAction("Delete this step…", self._delete_current)
        return menu

    def _show_menu(self, where: QPoint) -> None:
        item = self.tree.itemAt(where)
        component = self.current_component()  # a right click has selected it
        if item is not None and component is not None and item.parent() is not None:
            self.menu_for(component).popup(self.tree.viewport().mapToGlobal(where))

    def _on_link(self, url: QUrl) -> None:
        if url.fragment() == "delete":
            self._delete_current()
            return
        component = self.current_component()
        if component is not None and component.module:
            self.module_clicked.emit(component.module)

    def _show_help(self) -> None:
        component = self.current_component()
        if component is None:
            self.help.setHtml(
                f'<p style="color:{theme.MUTED_COLOUR}">{html.escape(HELP_HINT)}</p>'
            )
        else:
            self.help.setHtml(self.help_html(component))

    # -- filtering ---------------------------------------------------------

    def _asked(self) -> str:
        return self.search.text().strip()

    def _apply_filter(self) -> None:
        asked = self._asked()
        answers = [c for c in self._components if purposes.matches(c, asked)]
        near = [] if answers else purposes.closest(self._components, asked)
        listed = {(c.kind, c.name) for c in (answers or near)}
        hide_unfit = self.only_fitting.isChecked() and self._fits is not None
        for component in self._components:
            item = self._items[(component.kind, component.name)]
            matches = (component.kind, component.name) in listed
            fit = self.fit_of(component)
            unfit = hide_unfit and fit is not None and fit.status == "no"
            item.setHidden(not matches or unfit)
        for group in self._groups.values():
            children = [group.child(i) for i in range(group.childCount())]
            group.setHidden(all(c is None or c.isHidden() for c in children))
        if asked:
            self.tree.expandAll()
        else:
            self._fold()
        self.none_found.setVisible(bool(asked) and not answers)
        wanted = html.escape(asked)
        self.nothing.setText(
            f"No step has all of “{wanted}”. The closest are listed."
            if near
            else f"No step here is for “{wanted}”."
        )

    def _activate(self, item: QTreeWidgetItem | None) -> None:
        component = item.data(0, _COMPONENT_ROLE) if item is not None else None
        if isinstance(component, Component):
            self.activated.emit(component.kind, component.name)

    def add_current(self) -> None:
        """Add the highlighted component, as a double click on it does."""
        self._activate(self.tree.currentItem())

    def focus_first_match(self) -> None:
        """Move from the search box to the list, onto the step that answers
        the search best (or the highlighted one, if it is still shown)."""
        current = self.tree.currentItem()
        if self.current_component() is None or current is None or current.isHidden():
            asked = self._asked()
            best = purposes.search(self._components, asked)
            for component in best or purposes.closest(self._components, asked):
                item = self._items[(component.kind, component.name)]
                if not item.isHidden() and (self._asked() or component.kind != "loop"):
                    self.tree.setCurrentItem(item)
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
        """The components of a kind now shown, in display order."""
        flow = ("variable", "fork", "loop")
        kinds = flow if kind in flow else (kind,)
        found = []
        for group in self._groups.values():
            for at in range(group.childCount()):
                child = group.child(at)
                if child is None or child.isHidden():
                    continue
                component = child.data(0, _COMPONENT_ROLE)
                if component.kind in kinds:
                    found.append(component.name)
        return found
