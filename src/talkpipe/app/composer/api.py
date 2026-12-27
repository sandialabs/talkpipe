"""What a plugin may do with a composer window.

A plugin receives one :class:`Composer`. Everything on it is meant to stay
stable; ``composer.window`` is the main window itself for whatever this does
not cover, with no such promise.

The window holds a workflow per tab. What is read and edited here is the
workflow of the tab in front; when the user changes tab, ``changed`` and
``selection_changed`` are emitted. The run signals report the runs of every
tab, since a run goes on when its tab is left.

Every edit goes through the same code as the matching action in the window,
so it is checked the same way, shows on the canvas at once, regenerates the
script and can be undone by the user. Steps are named by their ``id``
(``"n3"``), as returned by :meth:`Composer.add_step` and listed by
:meth:`Composer.steps`.

All of it must be called from the Qt (main) thread. A plugin that works in
another thread hands results back with a signal or ``QTimer.singleShot``.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal, cast

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QDockWidget, QMenu, QWidget

from talkpipe.app.composer import plugins
from talkpipe.app.composer.components import Component
from talkpipe.app.composer.importer import workflow_from_script
from talkpipe.app.composer.model import Kind, Node, Workflow, WorkflowError
from talkpipe.app.composer.script import parse_value

if TYPE_CHECKING:
    from talkpipe.app.composer.ui.main_window import MainWindow

Area = Literal["right", "column", "left", "bottom"]

__all__ = ["Area", "Composer", "Recipe", "WorkflowError"]

logger = logging.getLogger(__name__)

#: The window's own panel each tabbed area puts a pane beside.
_BESIDE = {"right": "Selected step", "left": "Components", "bottom": "Workflow"}


@dataclass(frozen=True)
class Recipe:
    """A named ChatterLang script and what it is for."""

    name: str
    summary: str
    script: str


class Composer(QObject):
    """One composer window, as a plugin sees it."""

    #: The workflow changed in any way (a step, a link, a parameter, undo, a
    #: file opened), or was re-checked. The script and problems are current.
    changed = Signal()
    #: The selected step changed: its id, or "" when nothing is selected.
    selection_changed = Signal(str)
    #: A run ("run") or a server ("serve") started.
    run_started = Signal(str)
    #: Text the running workflow printed.
    run_output = Signal(str)
    #: The run or server ended: its mode and exit code.
    run_finished = Signal(str, int)
    #: A recipe was added: :meth:`recipes` has more to say.
    recipes_changed = Signal()

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        #: The main window. Not part of the stable surface.
        self.window = window
        self._panes: list[QDockWidget] = []
        #: The pane that asked to be in front of each tabbed area.
        self._front: dict[str, QDockWidget] = {}
        self._menu: tuple[QMenu, QAction] | None = None
        #: The recipes that are not built in: those installed packages offer
        #: (read when first asked for), then those plugins added.
        self._recipes: list[Recipe] = []
        self._offered_read = False
        #: What :meth:`add_assistant` added: names, and what to call.
        self.assistants: list[tuple[str, Callable[[str], Any]]] = []

    # -- reading -----------------------------------------------------------

    def script(self) -> str:
        """The ChatterLang script of the workflow as it stands."""
        return self.window.script.text

    def workflow(self) -> dict[str, Any]:
        """The whole workflow as saved in a ``.tpflow`` file (a copy)."""
        return self.window.workflow.to_dict()

    def modules(self) -> list[str]:
        """The extra module files Run and Serve load: the global ones from
        Settings, then the project's."""
        return self.window.all_modules()

    def path(self) -> str | None:
        """The file the workflow was opened from or last saved to, if any."""
        path = self.window.path
        return str(path) if path is not None else None

    def steps(self) -> list[dict[str, Any]]:
        """Every step, in the order the script runs them.

        Each is ``{"id", "name", "kind", "params", "inputs", "outputs",
        "receives", "emits", "problems"}``: ``kind`` is "source", "segment",
        "variable" or "fork"; ``inputs`` and ``outputs`` are step ids;
        ``receives`` and ``emits`` are type descriptions ("" when unknown).
        """
        return [
            self._describe(node)
            for chain in self.window.workflow.chains()
            for node in chain
        ]

    def step(self, step_id: str) -> dict[str, Any]:
        """One step as :meth:`steps` describes it. Raises ``WorkflowError``."""
        return self._describe(self._need(step_id))

    def _describe(self, node: Node) -> dict[str, Any]:
        window = self.window
        flow = window.workflow
        return {
            "id": node.id,
            "name": node.name,
            "kind": node.kind,
            "params": dict(node.params),
            "inputs": flow.inputs_of(node.id),
            "outputs": flow.outputs_of(node.id),
            "receives": window.emits_of(flow.feeder_of(node.id)),
            "emits": window.emits_of(node.id),
            "problems": window.issues_for(node.id),
        }

    def selected(self) -> str | None:
        """The id of the selected step or loop frame, if any."""
        node = self.window.scene.selected_node()
        return node.id if node is not None else None

    def problems(self) -> list[str]:
        """What the Problems tab lists."""
        listing = self.window.problems
        return [listing.item(row).text() for row in range(listing.count())]

    def components(self) -> list[Component]:
        """Every source, segment and flow construct that can be added."""
        return list(self.window.library.values())

    def component(self, name: str, kind: str = "segment") -> Component | None:
        """The component called ``name`` of that ``kind`` ("source",
        "segment", or "variable", "fork" or "loop" for ChatterLang's own
        constructs), or None when there is none."""
        return self.window.library.get((kind, name))

    def fits_after(self, step_id: str) -> dict[str, dict[str, Any]]:
        """How each segment would fit after a step, by segment name.

        Each is ``{"status", "params", "emits", "note", "specific"}``:
        ``status`` is "yes", "possible", "unknown" or "no", ``params`` what
        talkpipe would set to make it fit, ``note`` what stands in the way
        and how to get round it. ``specific`` is True for a segment that
        asks for this kind of item, False for one that fits because it
        takes anything (the two shades of the component list). Empty when
        talkpipe cannot say.
        """
        fits = self.window.fits_after_node(step_id) or {}
        return {
            name: {
                "status": fit.status,
                "params": dict(fit.params),
                "emits": fit.emits,
                "note": fit.note,
                "specific": fit.specific,
            }
            for name, fit in fits.items()
        }

    def items(self, step_id: str, limit: int = 20) -> dict[str, Any] | None:
        """What a step passed on in the last run, as the Items tab shows it;
        None when it has not run.

        ``{"count", "items", "failed", "warned", "stale"}``: ``count`` is how
        many items left the step, ``items`` the first ``limit`` of them as
        dictionaries (an item without fields as ``{"value": item}``; long texts
        are cut), ``failed`` the error that stopped
        it ("" when none did), ``warned`` what it warned about, and ``stale``
        whether the workflow has changed up to this step since.

        These are the user's data. A plugin that sends them anywhere, to a
        model for one, should say so.
        """
        self._need(step_id)
        seen = self.window.workbench.bench().rows.get(step_id)
        if seen is None:
            return None
        return {
            "count": seen.count,
            "items": [dict(row) for row in seen.rows[: max(limit, 0)]],
            "failed": seen.failed,
            "warned": list(seen.warned),
            "stale": seen.stale,
        }

    def my_steps(self) -> list[str]:
        """The names of the steps the user has kept or taken in (My steps)."""
        return sorted(self.window.my_steps)

    def recipes(self) -> list[dict[str, Any]]:
        """Every recipe of the Recipes tab: the built-in ones, then those
        installed packages offer and those plugins added.

        Each is ``{"name", "summary", "script", "missing"}``: ``script`` is
        ChatterLang, ``missing`` the names of the sources and segments it
        uses that are not installed here (empty when it can be built).
        """
        from talkpipe.app.composer.builtin.recipes import missing_components

        def has(name: str, kind: str) -> bool:
            return (kind, name) in self.window.library

        return [
            {
                "name": recipe.name,
                "summary": recipe.summary,
                "script": recipe.script,
                "missing": [name for _kind, name in missing_components(recipe, has)],
            }
            for recipe in self._all_recipes()
        ]

    def _all_recipes(self) -> list[Recipe]:
        from talkpipe.app.composer.builtin.recipes import RECIPES

        if not self._offered_read:
            self._offered_read = True
            if self.window._load_plugins:
                for origin, offered in plugins.offered_recipes():
                    try:
                        self._add_recipe(offered, built_in=RECIPES)
                    except WorkflowError as e:
                        logger.warning(f"Composer recipe from {origin} left out: {e}")
        return [*RECIPES, *self._recipes]

    def _add_recipe(self, recipe: Any, built_in: tuple[Recipe, ...]) -> Recipe:
        if not isinstance(recipe, Recipe):
            raise WorkflowError(f"{recipe!r} is not a Recipe.")
        if any(recipe.name == other.name for other in (*built_in, *self._recipes)):
            raise WorkflowError(f"There is already a recipe called {recipe.name!r}.")
        workflow_from_script(recipe.script)  # raises for what cannot be drawn
        self._recipes.append(recipe)
        return recipe

    # -- editing -----------------------------------------------------------

    def _need(self, step_id: str, loops: bool = False) -> Node:
        """The step ``step_id`` (or, with ``loops``, the loop frame)."""
        flow = self.window.workflow
        node = flow.nodes.get(step_id) or (flow.loops.get(step_id) if loops else None)
        if node is None:
            raise WorkflowError(f"There is no step {step_id!r}.")
        return node

    def add_step(
        self,
        name: str,
        kind: str = "segment",
        after: str | None = None,
        params: dict[str, Any] | None = None,
    ) -> str:
        """Add a step and return its id.

        ``kind`` is "source", "segment", "variable" (``name`` is the
        variable's name), "fork" or "loop". With ``after`` the step is
        linked in after that step, exactly as when a component is
        double-clicked with that step selected; a source ignores it.
        Raises ``WorkflowError`` for a component that is not installed.
        """
        if kind in ("source", "segment") and (kind, name) not in self.window.library:
            raise WorkflowError(f"There is no {kind} called {name!r}.")
        if kind not in ("source", "segment", "variable", "fork", "loop"):
            raise WorkflowError(f"{kind!r} is not a kind of step.")
        if after is not None:
            self._need(after, loops=True)
        node = self.window.scene.add_component(cast("Kind", kind), name, None, after)
        if params:
            self.set_params(node.id, params)
        return node.id

    def set_param(self, step_id: str, name: str, value: Any) -> None:
        """Set one parameter of a step; ``None`` (or "") clears it.

        Text is read as it would be if typed into the step's form: a number
        or true/false where the parameter takes one, ``@variable`` and
        ``$config_key`` as references.
        """
        self.set_params(step_id, {name: value})

    def set_params(self, step_id: str, params: dict[str, Any]) -> None:
        """Set several parameters of a step as one change."""
        window = self.window
        node = self._need(step_id, loops=True)
        component = window.component_for(node)
        for name, value in params.items():
            if isinstance(value, str):
                declared = component.param(name) if component else None
                value = parse_value(value, declared.annotation if declared else "")
            if value is None:
                node.params.pop(name, None)
            else:
                node.params[name] = value
        window._shown_node = None  # the form must show the new values
        window.scene.workflow_changed.emit()

    def remove_step(self, step_id: str) -> None:
        """Remove a step (or loop frame) as Delete does: neighbours rejoin."""
        self._need(step_id, loops=True)
        self.window.scene.select(step_id)
        self.window.scene.delete_selection()

    def link(self, upstream: str, downstream: str) -> None:
        """Link two steps. Raises ``WorkflowError`` saying why if not allowed."""
        problem = self.window.workflow.can_connect(upstream, downstream)
        if problem:
            raise WorkflowError(problem)
        self.window.scene.connect_nodes(upstream, downstream)

    def unlink(self, upstream: str, downstream: str) -> None:
        """Remove the link between two steps, if there is one."""
        scene = self.window.scene
        if (upstream, downstream) not in self.window.workflow.links:
            return
        self.window.workflow.disconnect(upstream, downstream)
        scene._rebuild_links()
        scene.workflow_changed.emit()

    def select(self, step_id: str | None) -> None:
        """Select a step (and show it in the Selected step panel), or nothing."""
        self.window.scene.select(step_id)

    def import_script(self, text: str, replace: bool = False) -> None:
        """Draw the pipelines of a ChatterLang script on the canvas.

        Added below what is there, or instead of it with ``replace``. Raises
        ``WorkflowError``, changing nothing, for a script that does not
        parse or uses what the canvas cannot draw.
        """
        self.window.import_script(text, replace=replace)

    def add_my_step(self, code: str, author: str) -> str:
        """Add a step of its own Python code to My steps; return its name.

        ``code`` is one file with a registered segment or source, in the form
        :meth:`step_request` describes; talk around it, as in a model's
        answer, is left out. The user is shown the code and who wrote it
        (``author``), and decides. Raises ``WorkflowError`` saying why the
        step was not added: the user declined, talkpipe has a step of that name
        (one of the user's own can be replaced, if they agree), or the code
        does not load. It is not put on the canvas: use :meth:`add_step`.
        """
        return self.window.workbench.add_code(code, author, unseen=True)

    def clear(self) -> None:
        """Remove every step. The user can undo it."""
        self.window.scene.set_workflow(Workflow(settings=self.window.workflow.settings))

    def tidy(self) -> None:
        """Lay the steps out neatly."""
        self.window.scene.tidy()

    def undo(self) -> None:
        """Take back the last change to the workflow."""
        self.window.undo()

    def redo(self) -> None:
        """Make the change last taken back again."""
        self.window.redo()

    # -- running -----------------------------------------------------------

    def run(self) -> None:
        """Press Run. Output arrives through :attr:`run_output`."""
        self.window.run()

    def stop(self) -> None:
        """End the run or the server of the tab in front."""
        self.window.stop()

    def is_running(self) -> bool:
        """The workflow in front is being run or served."""
        return self.window.runner.is_running()

    def was_stopped(self) -> bool:
        """The last run or server was ended with Stop, so the exit code
        :attr:`run_finished` gave is not a failure."""
        return self.window.runner.stopped

    def output(self) -> str:
        """Everything in the Output tab."""
        return self.window.output.toPlainText()

    # -- the window --------------------------------------------------------

    def add_pane(
        self,
        title: str,
        widget: QWidget,
        area: Area = "right",
        front: bool = False,
    ) -> QDockWidget:
        """Show ``widget`` as a panel of the window and return its dock.

        It becomes a tab beside one of the window's own panels: the
        Selected step panel ("right"), the Components panel ("left") or the
        Workflow panel ("bottom"). The window's panel stays in front unless
        ``front`` is true: then this one is, when the window opens (for
        "right", clicking a step still brings the step's form forward).
        Call ``raise_()`` on the dock to bring it forward later. "column"
        gives it a column of its own to the right of the Selected step
        panel instead, for a pane to keep in view beside the step's form;
        further "column" panes share that column as tabs.

        Like the built-in panels it can be moved, floated and closed by the
        user, and is shown again from the View menu or the Plugins menu.
        """
        window = self.window
        dock = QDockWidget(title, window)
        dock.setObjectName(f"plugin:{title}")
        dock.setWidget(widget)  # movable, floatable and closable: Qt's default
        beside = _BESIDE.get(area)
        if beside is not None:
            window.addDockWidget(window.dockWidgetArea(window.docks[beside]), dock)
            window.tabifyDockWidget(window.docks[beside], dock)
            dock.show()
            # the window's own panel stays the one in front, unless a pane
            # asked for the place
            if front:
                self._front[area] = dock
            self._front.get(area, window.docks[beside]).raise_()
            if area == "right":
                # room to read and type in: the step's form alone is narrower
                window.resizeDocks(
                    [window.docks[beside]], [340], Qt.Orientation.Horizontal
                )
        else:
            window.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
            others = [p for p in self._panes if p.property("area") == "column"]
            if others:
                window.tabifyDockWidget(others[-1], dock)
            else:
                window.splitDockWidget(
                    window.docks["Selected step"], dock, Qt.Orientation.Horizontal
                )
                # room to read and type in, without squeezing the step's form
                window.resizeDocks(
                    [window.docks["Selected step"], dock],
                    [260, 340],
                    Qt.Orientation.Horizontal,
                )
        dock.setProperty("area", area)
        toggle = dock.toggleViewAction()
        toggle.setStatusTip(f"Show or hide the {title} panel")
        window.view_menu.addAction(toggle)
        # also where a plugin's user looks first for a pane they closed
        menu, separator = self._plugins_menu()
        menu.insertAction(separator, toggle)
        self._panes.append(dock)
        if beside is None:
            dock.show()
            dock.raise_()
        return dock

    def remove_pane(self, dock: QDockWidget) -> None:
        """Take away a panel :meth:`add_pane` returned."""
        if dock in self._panes:
            self._panes.remove(dock)
            self.window.view_menu.removeAction(dock.toggleViewAction())
            self._plugins_menu()[0].removeAction(dock.toggleViewAction())
            self.window.removeDockWidget(dock)
            dock.deleteLater()

    def panes(self) -> list[QDockWidget]:
        """The panels plugins have added."""
        return list(self._panes)

    def add_action(
        self, text: str, callback: Any, shortcut: str | None = None, tip: str = ""
    ) -> QAction:
        """Add an entry to the Plugins menu, below the panes it lists."""
        window = self.window
        action = QAction(text, window)
        action.triggered.connect(lambda _checked=False: callback())
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        if tip:
            action.setToolTip(tip)
            action.setStatusTip(tip)
        self._plugins_menu()[0].addAction(action)
        return action

    def add_widget(
        self, name: str, factory: Any, kind: Literal["show", "ask"] = "show"
    ) -> None:
        """Draw a widget of a running workflow in the window's own way.

        A source or segment asks and shows through ``talkpipe.pipe.interact``
        by widget name. One the window does not know arrives in its text
        form (a line on the Dashboard, a box to type in); this gives ``name``
        something better, in every tab, from the next run on.

        For a display (``kind="show"``), ``factory()`` returns a ``QWidget``
        with a method ``show_props(props)``, called with the properties (a
        dictionary) each time the workflow updates it. It goes on the
        Dashboard tab under its title.

        For a question (``kind="ask"``), ``factory(props, parent)`` puts the
        question (a dialog over ``parent``) and returns the answer, or
        ``None`` when the user declines. It must be something JSON can carry.

        Only data reaches either: a run cannot make the window run code.
        """
        self.window.add_widget(name, factory, kind)

    def add_recipe(
        self, recipe: Recipe | str, summary: str = "", script: str = ""
    ) -> Recipe:
        """Add a starter workflow to the Recipes tab and return it.

        Give a :class:`Recipe`, or its name, summary and ChatterLang script.
        It is listed after the built-in recipes and, like them, says which
        of its components are not installed here. Raises ``WorkflowError``,
        adding nothing, for a name already in use or a script that does not
        parse or uses what the canvas cannot draw.
        """
        if isinstance(recipe, str):
            recipe = Recipe(recipe, summary, script)
        self._all_recipes()  # what packages offer comes first
        from talkpipe.app.composer.builtin.recipes import RECIPES

        added = self._add_recipe(recipe, built_in=RECIPES)
        self.recipes_changed.emit()
        return added

    def step_request(self, wanted: str, after: str | None = None) -> str:
        """What to tell a language model so that it writes a step talkpipe
        can use: the form of the file, the rules, and the fields of the items
        that leave the step ``after``, once it has run. No item is included.
        """
        from talkpipe.app.composer.ui.workbench import request_text

        if after is not None:
            self._need(after)
        seen = self.window.workbench.bench().rows.get(after or "")
        return request_text(wanted, seen.columns if seen else [], [])

    def add_assistant(self, name: str, ask: Callable[[str], Any]) -> None:
        """Offer an assistant that can write steps.

        *Ask your AI assistant for a step* then has a **Send to** ``name``
        button beside Copy. ``ask(request)`` is called with the request the
        user sees there, which holds some of their items only if they ticked
        that; :meth:`add_my_step` takes the answer.
        """
        self.assistants.append((name, ask))

    def open_settings(self) -> None:
        """Open the window's Settings, as Edit ▸ Settings does."""
        self.window.settings_dialog()

    def _plugins_menu(self) -> tuple[QMenu, QAction]:
        """The Plugins menu, created when first needed, and the separator in
        it: the plugins' panes to show or hide go above the separator, the
        plugins' own entries below."""
        if self._menu is None:
            window = self.window
            menu = QMenu("&Plugins", window)
            window.menuBar().insertMenu(window.help_menu.menuAction(), menu)
            self._menu = (menu, menu.addSeparator())
        return self._menu

    def say(self, text: str) -> None:
        """Show a line in the status bar for a few seconds."""
        self.window._say(text)
