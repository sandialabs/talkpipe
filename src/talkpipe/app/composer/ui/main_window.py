"""The application window: palette, canvas, inspector, and the run panel."""

from __future__ import annotations

import difflib
import html
import json
import os
import re
import time
from collections.abc import Iterable
from pathlib import Path
from typing import Any, Generic, TypeVar, cast

from PySide6.QtCore import QEvent, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QAction,
    QCloseEvent,
    QColor,
    QDesktopServices,
    QFont,
    QKeySequence,
)
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QDockWidget,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from talkpipe import catalog
from talkpipe.app.composer import __version__, components, plugins, settings
from talkpipe.app.composer.api import Composer
from talkpipe.app.composer.components import (
    FLOW_NAMES,
    HIDDEN_PARAMS,
    Analysis,
    CheckState,
    Component,
    Fit,
    FitStatus,
)
from talkpipe.app.composer.importer import add_script, script_in
from talkpipe.app.composer.keep import read_step, step_name
from talkpipe.app.composer.model import Kind, Loop, Node, Workflow, WorkflowError
from talkpipe.app.composer.plugins import PluginInfo
from talkpipe.app.composer.purposes import title_of
from talkpipe.app.composer.runner import WIDGETS, Checker, Runner
from talkpipe.app.composer.script import (
    Reference,
    Script,
    node_text,
    script_into,
    script_up_to,
    workflow_script,
)
from talkpipe.app.composer.ui import interaction, theme
from talkpipe.app.composer.ui.canvas import CanvasScene, CanvasView
from talkpipe.app.composer.ui.dialogs import (
    AddStepDialog,
    RunConfigDialog,
    ServeSettingsDialog,
    SettingsDialog,
    with_ending,
)
from talkpipe.app.composer.ui.environment import used_keys
from talkpipe.app.composer.ui.help import HelpWindow
from talkpipe.app.composer.ui.inspector import Inspector
from talkpipe.app.composer.ui.model_choices import MODEL_LISTS
from talkpipe.app.composer.ui.modules import (
    MODULE_TEMPLATE,
    STEP_TEMPLATE,
    ModuleRow,
    ModulesPanel,
)
from talkpipe.app.composer.ui.palette import Palette, suggestion_text
from talkpipe.app.composer.ui.using import UseDialog
from talkpipe.app.composer.ui.workbench import A_FEW, Workbench, bad_choices

FILE_FILTER = "talkpipe workflows (*.tpflow);;All files (*)"
OPEN_FILTER = (
    "talkpipe workflows and projects (*.tpflow *.tpproject *.tpgroup);;All files (*)"
)
PROJECT_FILTER = "talkpipe projects (*.tpproject);;All files (*)"
#: A project file, and the tab group (workflows only) it grew out of.
PROJECT_SUFFIXES = (".tpproject", ".tpgroup")
SCRIPT_FILTER = "ChatterLang scripts (*.script);;All files (*)"
#: What a tab's label starts with while its workflow runs or is served.
RUN_MARKS = {"run": "▶ ", "serve": "⇄ "}
_NODE_ROLE = Qt.ItemDataRole.UserRole
_VARIABLE_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
MODULE_SAVE_FILTER = "Python files (*.py)"
#: What an out-of-sync module means for the user, wherever one is reported.
OUT_OF_SYNC = (
    "The components listed are from the last time it loaded; Run and Serve "
    "read the file itself, and fail until it loads again."
)


def _resolved(path: str | Path) -> str:
    """A file's full path, to tell whether two names mean the same file."""
    return str(Path(path).expanduser().resolve())


def _mono() -> QFont:
    font = QFont("monospace")
    font.setStyleHint(QFont.StyleHint.Monospace)
    return font


def missing_params(node: Node, component: Component | None) -> list[str]:
    """The required parameters of a step that have no value yet."""
    if component is None or node.kind == "variable":
        return []
    return [
        param.name
        for param in component.params
        if param.required and node.params.get(param.name) is None
    ]


#: What identifies a test of a step: its kind, its name, and the values of
#: the parameters the test depends on.
CheckKey = tuple[str, str, tuple[tuple[str, str], ...]]


def check_key(node: Node, component: Component | None) -> CheckKey | None:
    """What a test of ``node`` would be remembered under; None for a step
    that has no test, or that lacks a parameter it cannot run without."""
    if (
        component is None
        or component.check_params is None
        or missing_params(node, component)
    ):
        return None
    values = tuple((p, repr(node.params.get(p))) for p in component.check_params)
    return (node.kind, node.name, values)


def _sets_up(name: str) -> bool:
    """Whether the segment ``name`` only sets something up (``declare_setup``)."""
    return catalog.is_setup(name, "segment")


class Tab:
    """One workflow of the window: its canvas, its file, its history, and
    the process, input and output of its run."""

    def __init__(self, window: MainWindow, workflow: Workflow | None = None) -> None:
        self.path: Path | None = None
        self.dirty = False
        #: Which untitled workflow this is, for its name until it has one.
        self.number = 1
        #: "run" or "serve" while this tab's workflow is running, else "".
        self.mode = ""
        self.port = 2025
        #: The running process has printed something.
        self.printed = False
        #: The view has yet to be fitted to a workflow opened out of sight.
        self.fit_pending = False
        # Undo and redo: the workflow as saved text, one entry per change
        self._undo: list[str] = []
        self._redo: list[str] = []
        self._snapshot = ""
        #: The field whose typing is being undone as one change.
        self._burst: tuple[str, str] | None = None
        self.scene = CanvasScene(workflow)
        self.view = CanvasView(self.scene)
        self.runner = Runner(window)
        self.runner.widgets = window.widget_names()
        #: What this tab's run shows.
        self.dashboard = interaction.Dashboard(window.displays)
        #: The last answer to each "ask each run" value, to offer it again.
        self.answers: dict[str, str] = {}
        #: This run has shown something / has been told how to type a line.
        self.displayed = False
        self.prompted = False
        #: A question of this run was cancelled.
        self.cancelled = False

        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setFont(_mono())
        self.output.setPlaceholderText("Output of Run and Serve appears here.")
        self.input_box = QPlainTextEdit()
        self.input_box.setFont(_mono())
        self.input_box.setMaximumHeight(70)
        self.input_box.setPlaceholderText(
            "Input for a workflow that starts with a segment: one item per line."
        )
        self.run_page = QWidget()
        layout = QVBoxLayout(self.run_page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.output, 1)
        layout.addWidget(self.input_box)

    @property
    def name(self) -> str:
        """The name given to the workflow, else its file's, else Untitled."""
        given = self.scene.workflow.settings.get("name")
        if given:
            return str(given)
        if self.path is not None:
            return self.path.name
        return "Untitled" if self.number == 1 else f"Untitled {self.number}"


_T = TypeVar("_T")


class _OfTab(Generic[_T]):
    """An attribute of the window that belongs to the tab in front."""

    def __set_name__(self, owner: type, name: str) -> None:
        self.name = name

    def __get__(self, window: MainWindow, owner: type | None = None) -> _T:
        return cast("_T", getattr(window.tab, self.name))

    def __set__(self, window: MainWindow, value: _T) -> None:
        setattr(window.tab, self.name, value)


class MainWindow(QMainWindow):
    # The workflow being edited is the one of the tab in front, so these
    # read and write that tab.
    path = _OfTab[Path | None]()
    dirty = _OfTab[bool]()
    scene = _OfTab[CanvasScene]()
    view = _OfTab[CanvasView]()
    runner = _OfTab[Runner]()
    output = _OfTab[QPlainTextEdit]()
    input_box = _OfTab[QPlainTextEdit]()
    _undo = _OfTab["list[str]"]()
    _redo = _OfTab["list[str]"]()
    _snapshot = _OfTab[str]()
    _burst = _OfTab["tuple[str, str] | None"]()

    def __init__(
        self, workflow: Workflow | None = None, load_plugins: bool = True
    ) -> None:
        super().__init__()
        #: Ask before throwing away unsaved work. Tests turn this off.
        self.confirm_discard = True
        self.script = Script()
        self.analysis = Analysis()
        self._shown_node: str | None = None
        #: the component list shows what can come before a step, not after
        self.list_before = False
        #: What each step emits, by id; None when talkpipe's stages and the
        #: script's steps do not line up one to one.
        self._emits: dict[str, str] | None = None
        self._restoring = False
        #: What the tests of steps found, for as long as the window is open:
        #: (the service answered, what was said). A result is about this
        #: machine and its settings, so it is never saved with a workflow.
        self.checks: dict[CheckKey, tuple[bool, str]] = {}
        #: The tests asked for and not yet answered, by the id given to each.
        self._checking: dict[str, CheckKey] = {}
        self._checks_asked = 0
        self.checker = Checker(self)
        self.checker.result.connect(self._on_check_result)
        #: How each widget a run may show is drawn, and how each it may ask
        #: is put, by widget name; plugins add theirs (``Composer.add_widget``).
        self.displays = dict(interaction.DISPLAYS)
        self.questions: dict[str, interaction.Question] = {}
        #: The project: the open workflows and these module files, which
        #: every one of them uses. Its file, once it has been saved to one.
        self.project_path: Path | None = None
        self.project_modules: list[str] = workflow.modules if workflow else []
        if workflow is not None:
            workflow.settings.pop("modules", None)  # the project's from here on
        #: The project modules declined when the file naming them was opened.
        self.declined_modules: set[str] = set()
        #: The project's modules as its file has them.
        self._saved_modules: list[str] = []
        #: The rows at each step, the user's own steps, and Export….
        self.workbench = Workbench(self)
        self.module_problems = components.load_modules(self.all_modules())

        self.library: dict[tuple[str, str], Component] = self._load_library()

        self.picker = self._make_palette()
        self.inspector = Inspector()
        self.inspector.columns_of = self.workbench.columns_before
        #: What plugins work with; see talkpipe.app.composer.api.
        self.composer = Composer(self)
        self.plugins: list[PluginInfo] = []

        self._build_centre()
        self._build_docks()
        self._build_actions()
        #: The open tabs, by the canvas each shows.
        self._tabs: dict[QWidget, Tab] = {}
        #: The tab in front: the workflow everything else in the window shows.
        self.tab = self._add_tab(workflow)
        self.canvases.currentChanged.connect(self._on_tab_changed)

        self.inspector.params_changed.connect(
            lambda: self._on_workflow_changed(self.inspector.typing)
        )
        self.inspector.editing_finished.connect(self._end_burst)
        self._load_plugins = load_plugins
        self._help: HelpWindow | None = None

        self.resize(1360, 860)
        # for a window inside some other application; chatterlang_composer
        # itself makes the whole application light (theme.use_light_colours)
        self.setPalette(theme.light_palette())
        self.setStyleSheet(theme.STYLE)
        self.refresh()
        self._snapshot = self._saved_text()
        self._forget_history()
        self.dirty = False
        self._update_title()
        self.start_plugins()

    # -- plugins -----------------------------------------------------------

    def start_plugins(self) -> None:
        """Start the plugins that are on offer and not yet running here."""
        if not self._load_plugins:
            return
        started = plugins.start(self.composer, self.plugins)
        if started:
            self.plugins += started
            if any(info.error for info in started):
                self.refresh()

    # -- construction ------------------------------------------------------

    def _build_centre(self) -> None:
        #: A tab per open workflow, each with a canvas of its own.
        self.canvases = QTabWidget()
        self.canvases.setObjectName("canvases")
        self.canvases.setDocumentMode(True)
        self.canvases.setTabsClosable(True)
        self.canvases.setMovable(True)
        self.canvases.tabCloseRequested.connect(
            lambda index: self.close_tab(self.tabs_open()[index])
        )
        self.canvases.tabBarDoubleClicked.connect(lambda _index: self.rename_dialog())
        centre = QWidget()
        column = QVBoxLayout(centre)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self.workbench.banner)
        column.addWidget(self.canvases, 1)
        self.setCentralWidget(centre)

    # -- tabs --------------------------------------------------------------

    def tabs_open(self) -> list[Tab]:
        """The open tabs, left to right."""
        return [
            self._tabs[cast("QWidget", self.canvases.widget(index))]
            for index in range(self.canvases.count())
        ]

    def _add_tab(self, workflow: Workflow | None = None) -> Tab:
        tab = Tab(self, workflow)
        taken = {t.number for t in self._tabs.values() if t.path is None}
        tab.number = next(n for n in range(1, len(taken) + 2) if n not in taken)
        tab._snapshot = json.dumps(tab.scene.workflow.to_dict(), sort_keys=True)
        tab.scene.fit_lookup = self.fit_status
        tab.scene.workflow_changed.connect(self._on_workflow_changed)
        tab.scene.selectionChanged.connect(self._on_selection_changed)
        tab.scene.node_added.connect(self._on_node_added)
        tab.scene.node_clicked.connect(self._on_node_clicked)
        tab.scene.node_linked.connect(self._fill_parameters)
        tab.scene.check_requested.connect(lambda node_id: self.test_steps([node_id]))
        tab.scene.message.connect(self._say)
        tab.view.zoom_changed.connect(
            lambda zoom: self._say(f"Zoom {round(zoom * 100)}%")
        )
        # what arranges and zooms the drawing sits on the drawing; Delete is
        # the Delete key and Edit ▸ Delete
        tab.view.set_tools(
            [
                self.tidy_action,
                self.zoom_out_action,
                self.zoom_in_action,
                self.fit_action,
            ]
        )
        tab.runner.output.connect(lambda text: self._on_output(text, tab))
        tab.runner.started.connect(lambda mode: self._on_started(mode, tab))
        tab.runner.finished.connect(
            lambda mode, code: self._on_finished(mode, code, tab)
        )
        tab.runner.started.connect(self.composer.run_started)
        tab.runner.output.connect(self.composer.run_output)
        tab.runner.finished.connect(self.composer.run_finished)
        tab.runner.asked.connect(
            lambda asked, widget, props: self._on_asked(asked, widget, props, tab)
        )
        tab.runner.shown.connect(
            lambda key, widget, props: self._on_shown(key, widget, props, tab)
        )
        self._tabs[tab.view] = tab
        self.workbench.tab_added(tab)
        self.run_pages.addWidget(tab.run_page)
        self.dashboards.addWidget(tab.dashboard)
        self.canvases.addTab(tab.view, tab.name)
        return tab

    def new_tab(self, workflow: Workflow | None = None) -> None:
        """Open another tab, with an empty workflow unless one is given, and
        bring it to the front."""
        self.canvases.setCurrentWidget(self._add_tab(workflow).view)

    def show_tab(self, tab: Tab) -> None:
        """Bring a tab to the front."""
        self.canvases.setCurrentWidget(tab.view)

    def _on_tab_changed(self, index: int) -> None:
        tab = self._tabs.get(cast("QWidget", self.canvases.widget(index)))
        if tab is None or tab is self.tab:
            return
        self.inspector.commit()  # what was being typed belongs to the tab left
        self.tab = tab
        self.run_pages.setCurrentWidget(tab.run_page)
        self.dashboards.setCurrentWidget(tab.dashboard)
        self.port.setValue(tab.port)
        self._shown_node = None
        self._record()
        self._set_prompt_active(tab.runner.interactive)
        self.refresh()
        self._update_title()
        self.fit_opened()
        node = self.scene.selected_node()
        self.composer.selection_changed.emit(node.id if node is not None else "")

    def _pristine(self) -> bool:
        """The tab in front holds nothing: a file can be opened into it."""
        return not (
            self.path
            or self.dirty
            or self.tab.mode
            or self.workflow.nodes
            or self.workflow.loops
        )

    def close_tab(self, tab: Tab | None = None) -> bool:
        """Close a tab (the one in front unless another is named), asking
        first about unsaved changes. The last one leaves an empty tab."""
        tab = tab or self.tab
        if not self._may_discard(tab):
            return False
        tab.runner.stop()
        if len(self._tabs) == 1:
            self._add_tab()
        if tab is self.tab:
            self.inspector.show_node(None, None)  # nothing left to type into
        tab.scene.selectionChanged.disconnect(self._on_selection_changed)
        self.canvases.removeTab(self.canvases.indexOf(tab.view))
        del self._tabs[tab.view]
        self.run_pages.removeWidget(tab.run_page)
        self.dashboards.removeWidget(tab.dashboard)
        self.workbench.tab_closed(tab)
        for gone in (tab.view, tab.run_page, tab.dashboard, tab.runner):
            gone.deleteLater()
        return True

    def rename_tab(self, name: str) -> None:
        """Name the workflow in front; the name is saved with it. An empty
        name goes back to the file's."""
        name = name.strip()
        if name != self.workflow.settings.get("name", ""):
            self._save_setting("name", name)

    def _save_setting(self, key: str, value: Any) -> None:
        """Save ``value`` with the workflow under ``key``; an empty value
        removes the key."""
        if value:
            self.workflow.settings[key] = value
        else:
            self.workflow.settings.pop(key, None)
        self._on_workflow_changed()

    def rename_dialog(self) -> None:
        name, accepted = QInputDialog.getText(
            self,
            "Rename tab",
            "A name for this workflow (empty for its file's name):",
            text=str(self.workflow.settings.get("name", "")),
        )
        if accepted:
            self.rename_tab(name)

    def fit_opened(self) -> None:
        """Fit the view to a workflow opened before its canvas had a size."""
        if self.tab.fit_pending and self.isVisible():
            self.tab.fit_pending = False
            # once the tab has been laid out
            QTimer.singleShot(0, self.view, self.view.zoom_to_read)

    def _dock(
        self, title: str, widget: QWidget, area: Qt.DockWidgetArea
    ) -> QDockWidget:
        dock = QDockWidget(title, self)
        dock.setObjectName(title)
        dock.setWidget(widget)
        self.addDockWidget(area, dock)
        self.docks[title] = dock
        return dock

    def _build_docks(self) -> None:
        # the right side runs the whole height: forms and code need it, most of
        # all on a small screen
        self.setCorner(
            Qt.Corner.BottomRightCorner, Qt.DockWidgetArea.RightDockWidgetArea
        )
        self.docks: dict[str, QDockWidget] = {}
        self._dock("Components", self.picker, Qt.DockWidgetArea.LeftDockWidgetArea)
        self._dock(
            "Selected step", self.inspector, Qt.DockWidgetArea.RightDockWidgetArea
        )

        self.script_view = QPlainTextEdit()
        self.script_view.setReadOnly(True)
        self.script_view.setFont(_mono())
        self.script_view.setPlaceholderText(
            "The ChatterLang script for this workflow appears here."
        )
        self.problems = QListWidget()
        self.problems.setWordWrap(True)
        self.problems.itemClicked.connect(self._on_problem_clicked)
        #: The output and the input box of each tab; the one in front shows.
        self.run_pages = QStackedWidget()
        self.run_panel = QWidget()
        run_layout = QVBoxLayout(self.run_panel)
        run_layout.setContentsMargins(4, 4, 4, 4)
        self.prompt_line = QLineEdit()
        self.prompt_line.setFont(_mono())
        self.prompt_line.returnPressed.connect(self.send_prompt_line)
        self.prompt_send = QPushButton("Send")
        self.prompt_send.clicked.connect(self.send_prompt_line)
        self.prompt_end = QPushButton("End input")
        self.prompt_end.setToolTip(
            "Tell the prompt source there is nothing more to type, so the "
            "workflow can finish"
        )
        self.prompt_end.clicked.connect(self.end_prompt_input)
        self.prompt_row = QWidget()
        row = QHBoxLayout(self.prompt_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(QLabel(">"))
        row.addWidget(self.prompt_line, 1)
        row.addWidget(self.prompt_send)
        row.addWidget(self.prompt_end)
        run_layout.addWidget(self.run_pages, 1)
        run_layout.addWidget(self.prompt_row)
        self._set_prompt_active(False)

        self.tabs = QTabWidget()
        self.tabs.addTab(self.workbench.pane, "Items")
        self.tabs.addTab(self._script_page(), "Script")
        self.tabs.addTab(self.problems, "Problems")
        self.tabs.addTab(self.run_panel, "Output")
        #: What each tab's run shows; the one in front is on view.
        self.dashboards = QStackedWidget()
        self.tabs.addTab(self.dashboards, "Dashboard")
        bottom = self._dock(
            "Workflow", self.tabs, Qt.DockWidgetArea.BottomDockWidgetArea
        )
        self.modules_panel = ModulesPanel()
        self.modules_panel.new_requested.connect(self.new_module_dialog)
        self.modules_panel.attach_requested.connect(self.attach_modules)
        self.modules_panel.remove_requested.connect(self.detach_modules)
        self.modules_panel.edit_requested.connect(self.edit_modules)
        self.modules_panel.reload_requested.connect(self.reload_library)
        self.modules_panel.scope_requested.connect(self.move_modules)
        self.modules_panel.load_requested.connect(self.load_declined_modules)
        modules = self._dock(
            "Modules", self.modules_panel, Qt.DockWidgetArea.BottomDockWidgetArea
        )
        self.tabifyDockWidget(bottom, modules)
        modules.hide()  # View ▸ Modules, or a step of a module shows it
        bottom.raise_()
        self.resizeDocks([bottom], [280], Qt.Orientation.Vertical)

    def _script_page(self) -> QWidget:
        """The script, with what it is good for and the ways to take it."""
        about = QLabel(
            "This text is the whole workflow. talkpipe runs it anywhere, without the "
            "composer."
        )
        about.setObjectName("muted")
        about.setWordWrap(True)
        copy, save = QPushButton("Copy"), QPushButton("Save…")
        copy.clicked.connect(self.copy_script)
        save.clicked.connect(self.export_dialog)
        more = QPushButton("Export…")
        more.setToolTip("Also as Python, a command, a container or a folder")
        more.clicked.connect(self.show_export)
        self.script_buttons = (copy, save, more)
        row = QHBoxLayout()
        row.addWidget(about, 1)
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addLayout(row)
        layout.addWidget(self.script_view)
        for button in self.script_buttons:
            row.addWidget(button)
        return page

    def copy_script(self) -> None:
        self.inspector.commit()
        QApplication.clipboard().setText(self.script.text)
        self._say("Copied. In Python: compile(script) from talkpipe.chatterlang.")
        self.workbench.exported()

    def _action(
        self,
        text: str,
        slot: Any,
        shortcut: QKeySequence | QKeySequence.StandardKey | str | None = None,
        tip: str = "",
    ) -> QAction:
        action = QAction(text, self)
        action.triggered.connect(lambda _checked=False: slot())
        if shortcut is not None:
            action.setShortcut(QKeySequence(shortcut))
        if tip:
            action.setToolTip(tip)
            action.setStatusTip(tip)
        return action

    def _build_actions(self) -> None:
        Std = QKeySequence.StandardKey
        self.new_action = self._action(
            "New", self.new_tab, Std.New, "Start a workflow in a new tab"
        )
        self.close_tab_action = self._action("Close Tab", self.close_tab, "Ctrl+W")
        self.rename_action = self._action(
            "Rename Tab…",
            self.rename_dialog,
            tip="Give this workflow a name (or double-click its tab)",
        )
        self.save_project_action = self._action(
            "Save Project…",
            self.save_project_dialog,
            tip="Save the list of open workflows and of the project's modules, "
            "to open them together again",
        )
        self.new_project_action = self._action(
            "New Project",
            self.close_project,
            tip="Close every workflow and the project's modules, and start "
            "with an empty project",
        )
        self.open_action = self._action("Open…", self.open_dialog, Std.Open)
        self.save_action = self._action("Save", self.save, Std.Save)
        self.save_as_action = self._action("Save As…", self.save_as_dialog, Std.SaveAs)
        self.paste_action = self._action(
            "Paste Script…",
            self.paste_dialog,
            "Ctrl+Shift+V",
            "Turn a ChatterLang script into steps on the canvas",
        )
        self.import_action = self._action(
            "Import Script…",
            self.import_dialog,
            tip="Open a ChatterLang script file as steps on the canvas",
        )
        self.delete_action = self._action(
            "Delete",
            lambda: self.scene.delete_selection(),
            Std.Delete,
            "Remove the selected steps and links",
        )
        self.undo_action = self._action(
            "Undo", self.undo, Std.Undo, "Take back the last change"
        )
        self.redo_action = self._action(
            "Redo", self.redo, Std.Redo, "Redo what was undone"
        )
        self.tidy_action = self._action(
            "Tidy",
            lambda: self.scene.tidy(),
            "Ctrl+L",
            "Line every pipeline up left to right",
        )
        self.run_action = self._action(
            "▶ Run", self.run, "F5", "Run the workflow and show the items at every step"
        )
        self.run_few_action = self._action(
            f"Try {A_FEW} Items",
            lambda: self.workbench.run(A_FEW),
            "Ctrl+Shift+F5",
            f"Run it on {A_FEW} items picked from the whole file, the same ones each "
            "time",
        )
        self.run_from_action = self._action(
            "Run from This Step",
            self.workbench.run_from_selected,
            "F8",
            "Use the items already before the selected step, and run it and the "
            "steps after it",
        )
        self.keep_action = self._action(
            "Keep as a Step…",
            self.workbench.keep,
            "Ctrl+K",
            "Make one step with a name out of these, to use again here, in your "
            "own code or by an AI assistant",
        )
        self.use_action = self._action(
            "Export…",
            self.show_export,
            "Ctrl+E",
            "Take the workflow with you as code for your own application: a script, "
            "a Python module or function, a command or a container",
        )
        self.request_action = self._action(
            "Ask an AI Assistant for a Step…",
            self.workbench.request_step,
            tip="Put together what an assistant needs to know to write a step "
            "that fits here",
        )
        for action in (self.keep_action, self.use_action):
            action.setIconText(action.text())  # with its dots, on the toolbar too
        self.data_menu = QMenu("Open Data", self)
        for text, what in (
            ("A Table (CSV or Excel)…", "table"),
            ("A Folder of Papers or Reports…", "folder"),
            ("Text…", "text"),
            ("Lines Typed While It Runs", "prompt"),
            ("Something Sent to Me…", "file"),
        ):
            self.data_menu.addAction(
                self._action(text, lambda w=what: self.workbench.open_data(w))
            )
        self.serve_action = self._action(
            "⇄ Serve",
            self.serve,
            "F6",
            "Serve the workflow with talkpipe's web form and JSON endpoint",
        )
        self.stop_action = self._action(
            "■ Stop", self.stop, "Shift+F5", "Stop the run or the server"
        )
        self.browser_action = self._action(
            "Open in Browser",
            self.open_in_browser,
            tip="Open the served workflow's page",
        )
        self.test_step_action = self._action(
            "Test Selected Step",
            self.test_selected_step,
            "F7",
            "Ask the service the selected step relies on (a model, a server) "
            "whether it answers",
        )
        self.test_all_action = self._action(
            "Test All Steps",
            self.test_all_steps,
            "Shift+F7",
            "Test every step of this workflow that relies on an outside service",
        )
        self.run_config_action = self._action(
            "Run with Config…",
            self.run_with_config,
            "Ctrl+F5",
            "Name the extra module files this project needs, then run",
        )
        self.serve_settings_action = self._action(
            "Serve Settings…",
            self.serve_settings_dialog,
            tip="Choose the fields of the served form and its title",
        )
        self.new_module_action = self._action(
            "New Module…",
            self.new_module_dialog,
            tip="Start a file of components of your own and use it in this workflow",
        )
        self.settings_action = self._action(
            "Settings…",
            self.settings_dialog,
            Std.Preferences,
            "talkpipe's configuration, and the global extra modules",
        )

        self.port = QSpinBox()
        self.port.setRange(1024, 65535)
        self.port.setValue(2025)
        self.port.setPrefix("port ")
        self.port.setToolTip("Port the workflow is served on")
        self.port.valueChanged.connect(lambda port: setattr(self.tab, "port", port))

        self.fit_action = self._action(
            "Fit",
            lambda: self.view.fit(),
            "Ctrl+9",
            "Show every step at once: a workflow wider than the window goes "
            "on under itself",
        )
        self.zoom_in_action = self._action(
            "Zoom In",
            lambda: self.view.zoom_in(),
            tip="Draw the canvas larger (Ctrl++)",
        )
        # Ctrl+= as well: on most keyboards + needs Shift
        self.zoom_in_action.setShortcuts(
            [QKeySequence(Std.ZoomIn), QKeySequence("Ctrl+=")]
        )
        self.zoom_out_action = self._action(
            "Zoom Out",
            lambda: self.view.zoom_out(),
            Std.ZoomOut,
            "Draw the canvas smaller (Ctrl+-)",
        )
        self.reset_zoom_action = self._action(
            "Actual Size",
            lambda: self.view.reset_zoom(),
            "Ctrl+0",
            "Draw the canvas at 100%",
        )
        # short on the canvas, in full in the View menu
        self.zoom_in_action.setIconText("+")
        self.zoom_out_action.setIconText("\u2212")  # a minus sign
        bar = QToolBar("Main")
        bar.setObjectName("Main")
        bar.setMovable(False)
        bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        data = QToolButton()
        data.setText("Open data")
        data.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        data.setMenu(self.data_menu)
        bar.addWidget(data)
        bar.addAction(self.save_action)
        bar.addSeparator()
        self.run_button = self._menu_button(
            self.run_action,
            self.run_few_action,
            self.run_from_action,
            self.run_config_action,
        )
        self.run_button.setObjectName("go")
        self.serve_button = self._menu_button(
            self.serve_action, self.serve_settings_action
        )
        bar.addWidget(self.run_button)
        bar.addAction(self.stop_action)
        space = QWidget()
        space.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        bar.addWidget(space)
        bar.addActions([self.keep_action, self.use_action])
        self.addToolBar(bar)
        #: Serving as a web page: out of the way until it is asked for.
        self.serve_bar = QToolBar("Web Page")
        self.serve_bar.setObjectName("Web Page")
        self.serve_bar.setMovable(False)
        self.serve_bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.serve_bar.addWidget(QLabel(" As a web page: "))
        self.serve_bar.addWidget(self.serve_button)
        self.serve_bar.addWidget(self.port)
        self.serve_bar.addAction(self.browser_action)
        self.addToolBar(self.serve_bar)
        self.serve_bar.hide()

        file_menu = self.menuBar().addMenu("&File")
        file_menu.addAction(self.new_action)
        file_menu.addMenu(self.data_menu)
        file_menu.addAction(self.open_action)
        #: Workflows and projects opened or saved lately, filled as it opens.
        self.recent_menu = file_menu.addMenu("Open Recent")
        self.recent_menu.aboutToShow.connect(self._fill_recent_menu)
        for action in (
            self.save_action,
            self.save_as_action,
            self.save_project_action,
            self.new_project_action,
            self.use_action,
            self.import_action,
            self.new_module_action,
            self.rename_action,
            self.close_tab_action,
        ):
            file_menu.addAction(action)
        file_menu.addSeparator()
        file_menu.addAction(self._action("Quit", self.close, Std.Quit))
        edit_menu = self.menuBar().addMenu("&Edit")
        edit_menu.addActions([self.undo_action, self.redo_action])
        edit_menu.addSeparator()
        edit_menu.addActions([self.paste_action, self.delete_action, self.tidy_action])
        edit_menu.addSeparator()
        edit_menu.addActions([self.keep_action, self.request_action])
        edit_menu.addSeparator()
        edit_menu.addAction(self.settings_action)
        view_menu = self.view_menu = self.menuBar().addMenu("&View")
        for action in (
            self.zoom_in_action,
            self.zoom_out_action,
            self.reset_zoom_action,
            self.fit_action,
        ):
            view_menu.addAction(action)
        view_menu.addSeparator()
        for number, dock in enumerate(self.docks.values(), start=1):
            toggle = dock.toggleViewAction()
            toggle.setShortcut(QKeySequence(f"Ctrl+{number}"))
            toggle.setStatusTip(f"Show or hide the {dock.windowTitle()} panel")
            view_menu.addAction(toggle)
        view_menu.addAction(self.serve_bar.toggleViewAction())
        run_menu = self.menuBar().addMenu("&Run")
        for action in (
            self.run_action,
            self.run_few_action,
            self.run_from_action,
            self.run_config_action,
            self.serve_action,
            self.serve_settings_action,
            self.stop_action,
            self.browser_action,
        ):
            run_menu.addAction(action)
        run_menu.addSeparator()
        run_menu.addActions([self.test_step_action, self.test_all_action])
        help_menu = self.help_menu = self.menuBar().addMenu("&Help")
        self.help_action = self._action(
            "Composer Help",
            self.show_help,
            Std.HelpContents,
            "How to use the composer, and talkpipe in brief",
        )
        help_menu.addAction(self.help_action)
        for title, name in (
            ("TalkPipe in Brief", "talkpipe"),
            ("Components Worth Knowing", "components"),
            ("Keyboard Shortcuts", "keys"),
        ):
            help_menu.addAction(
                self._action(title, lambda _=False, n=name: self.show_help(n))
            )
        help_menu.addSeparator()
        help_menu.addAction(self._action("About", self.about))
        #: Which workflows are running, whatever tab is in front.
        self.running = QLabel()
        self.statusBar().addPermanentWidget(self.running)
        #: Stays for as long as a module file is out of sync.
        self.out_of_sync = QLabel()
        self.out_of_sync.setStyleSheet(
            f"color: {theme.FIT_COLOURS['no']}; font-weight: bold"
        )
        self.out_of_sync.setToolTip(OUT_OF_SYNC)
        self.statusBar().addPermanentWidget(self.out_of_sync)
        self.statusBar().showMessage("Ready")

    def _menu_button(self, action: QAction, *extra: QAction) -> QToolButton:
        """A toolbar button that does ``action``, with a drop-down beside it
        offering ``action`` and ``extra``."""
        button = QToolButton()
        button.setDefaultAction(action)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        menu = QMenu(button)
        menu.addActions([action, *extra])
        button.setMenu(menu)
        return button

    # -- extra modules -----------------------------------------------------

    def all_modules(self) -> list[str]:
        """Module files loaded, for every open workflow: the global ones
        from Settings, then the project's."""
        own = [m for m in self.project_modules if m not in self.declined_modules]
        mine = sorted(map(str, settings.my_steps_folder().glob("*.py")))
        return list(dict.fromkeys([*settings.global_modules(), *own, *mine]))

    def _load_library(self) -> dict[tuple[str, str], Component]:
        offered = (*components.flow_components(), *components.load_components())
        folder = settings.my_steps_folder()
        #: The steps the user has kept, by name, and the file of each.
        self.my_steps = {
            c.name: Path(c.module)
            for c in offered
            if c.module and Path(c.module).parent == folder
        }
        return {(c.kind, c.name): c for c in offered}

    def component_for(self, node: Node) -> Component | None:
        """What the component list knows about a step or a loop frame."""
        return self.library.get((node.kind, FLOW_NAMES.get(node.kind, node.name)))

    def _make_palette(self) -> Palette:
        picker = Palette(
            list(self.library.values()), self.my_steps, self.workbench.status_of
        )
        picker.step_wanted.connect(self.new_step_for)
        picker.request_wanted.connect(self.workbench.request_step)
        picker.delete_wanted.connect(self.workbench.delete_step)
        picker.look_wanted.connect(self.workbench.look_inside)
        picker.activated.connect(self._on_palette_activated)
        picker.direction_changed.connect(self._on_list_direction)
        picker.module_clicked.connect(self.show_module)
        # room for the legend from the start: it appears with the first
        # selection and must not widen the panel then
        picker.setMinimumWidth(picker.legend.sizeHint().width() + 12)
        return picker

    def reload_library(self, force: bool = True) -> None:
        """Load the extra modules as their files are now and list the
        components again; without ``force``, only if a file has changed."""
        touched = components.sync_modules(self.all_modules())
        self.module_problems = components.module_problems()
        if not (touched or force):
            return
        self.library = self._load_library()
        self._forget_checks()  # a module's test may have changed with its code
        old = self.picker
        self.picker = self._make_palette()
        self.docks["Components"].setWidget(self.picker)
        old.deleteLater()
        self._shown_node = None  # the form may have gained or lost rows
        self.refresh()
        self.start_plugins()  # a module just loaded may have registered one
        said, failed = [], False
        for module in touched:
            if components.module_for(module.path) is not module:
                continue  # unloaded
            if module.error:
                failed = True
                said.append(f"{module.name} could not be loaded: see Problems")
                continue
            names = ", ".join(sorted(name for _kind, name in module.provides))
            said.append(f"{module.name} loaded: {names or 'no components'}")
            said += [
                f'{module.name} replaces {module.replaces(kind, name)} "{name}"'
                for kind, name in module.replaced
            ]
        if said:
            self._say("; ".join(said))
        if failed:
            self.tabs.setCurrentWidget(self.problems)
            self.docks["Workflow"].raise_()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        # back from the editor: a module file saved there is loaded again
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            self.reload_library(force=False)

    def _set_modules(self, everywhere: list[str], own: list[str]) -> None:
        """The global module files, and the project's."""
        if everywhere != settings.global_modules():
            settings.set_global_modules(everywhere)
        self.project_modules = own
        self.declined_modules &= set(own)
        self.reload_library()

    def attach_modules(self, paths: list[str], everywhere: bool = False) -> None:
        """Use module files: in this project, or whatever project is open."""
        shared, own = settings.global_modules(), self.project_modules
        self.declined_modules -= set(paths)
        if everywhere:
            shared = list(dict.fromkeys([*shared, *paths]))
        else:
            own = list(dict.fromkeys([*own, *(p for p in paths if p not in shared)]))
        self._set_modules(shared, own)

    def detach_modules(self, paths: list[str]) -> None:
        """Stop using module files. The files themselves are left alone."""
        self._set_modules(
            [p for p in settings.global_modules() if p not in paths],
            [p for p in self.project_modules if p not in paths],
        )

    def move_modules(self, paths: list[str], everywhere: bool) -> None:
        """Make module files global, or this project's only."""
        shared = [p for p in settings.global_modules() if p not in paths]
        own = [p for p in self.project_modules if p not in paths]
        self.declined_modules -= set(paths)
        if everywhere:
            shared += paths
        else:
            own += paths
        self._set_modules(shared, own)

    def load_declined_modules(self) -> None:
        """Load the modules declined when their file was opened."""
        self.declined_modules.clear()
        self.reload_library()

    def new_module(self, path: str | Path) -> None:
        """Write a module file to start from, use it in this project and
        open it in an editor."""
        target = Path(path)
        if not target.suffix:
            target = target.with_suffix(".py")
        try:
            target.write_text(MODULE_TEMPLATE, encoding="utf-8")
        except OSError as e:
            QMessageBox.warning(
                self,
                "Could not save",
                f"Could not write {target.name}: {e.strerror or e}",
            )
            return
        self.attach_modules([str(target)])
        self.show_module(str(target))
        self.edit_modules([str(target)])

    def new_module_dialog(self) -> None:
        chosen, _ = QFileDialog.getSaveFileName(
            self, "New module", "my_segments.py", MODULE_SAVE_FILTER
        )
        if chosen:
            self.new_module(chosen)

    def edit_modules(self, paths: list[str]) -> None:
        """Open module files in this computer's editor for Python files."""
        for path in paths:
            target = Path(path).expanduser()
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(target))):
                self._say(
                    f"No application opened {target.name}: open {target} in "
                    "an editor yourself."
                )

    def show_module(self, path: str) -> None:
        """Bring the Modules panel forward, on one file's row."""
        self.docks["Modules"].show()
        self.docks["Modules"].raise_()
        self.modules_panel.select(path)

    def _module_rows(self) -> list[ModuleRow]:
        shared = settings.global_modules()
        known = {_resolved(path) for path in shared}
        # a file the project names that is global too is listed once
        own = [p for p in self.project_modules if _resolved(p) not in known]
        rows = []
        for path in [*shared, *own]:
            module = components.module_for(path)
            declined = path in self.declined_modules and path not in shared
            status, shade, detail = "not loaded", "unknown", ""
            if declined:
                status = "not loaded (declined)"
                detail = (
                    "You chose not to load the modules a file you opened "
                    "came with. Load loads them."
                )
            elif module is not None and not module.error:
                status, shade = "loaded", "yes"
            elif module is not None:
                shade, detail = "no", module.error
                if module.status == "out of sync":
                    loaded = time.strftime("%H:%M", time.localtime(module.loaded_at))
                    status = f"out of sync (last loaded {loaded})"
                    detail = f"{module.error}. {OUT_OF_SYNC}"
            names = []
            provided = module.provides if module else {}
            for kind, name in sorted(provided, key=lambda key: key[1].lower()):
                replaced = module.replaces(kind, name) if module else ""
                names.append(f"{name} (replaces {replaced})" if replaced else name)
            rows.append(
                ModuleRow(
                    path,
                    path in shared,
                    status,
                    shade,
                    ", ".join(names),
                    detail,
                    declined,
                )
            )
        return rows

    def _show_modules(self) -> None:
        self.modules_panel.show_rows(self._module_rows())
        stale = [m.name for m in components.modules() if m.status == "out of sync"]
        self.out_of_sync.setText("Out of sync: " + ", ".join(stale) if stale else "")
        self.out_of_sync.setVisible(bool(stale))

    def apply_settings(self, modules: list[str]) -> None:
        settings.set_global_modules(modules)
        self.reload_library()

    def settings_dialog(self) -> None:
        self.inspector.commit()
        dialog = SettingsDialog(
            settings.global_modules(),
            self,
            # the $keys this workflow reads are listed first
            used_keys=used_keys(
                {"params": n.params} for n in self.workflow.nodes.values()
            ),
            say=self._say,
        )
        dialog.accepted.connect(lambda: self.apply_settings(dialog.modules.paths()))
        dialog.accepted.connect(
            lambda: settings.set_suggest_export(dialog.suggest_export.isChecked())
        )
        # a setting changed there may be one the selected step falls back on
        dialog.finished.connect(self._settings_closed)
        self._settings_dialog = dialog
        dialog.open()

    def _settings_closed(self, _result: int = 0) -> None:
        self._shown_node = None  # the form shows what the settings give
        self._forget_checks()  # a test passed with the settings as they were
        MODEL_LISTS.forget_all()
        self.refresh()

    def set_project_modules(self, modules: list[str]) -> None:
        """The module files of the project, loaded for every open workflow."""
        self.declined_modules.clear()
        self._set_modules(settings.global_modules(), list(modules))

    def run_with_config(self) -> None:
        if self.runner.is_running():
            return
        dialog = RunConfigDialog(self.project_modules, settings.global_modules(), self)

        def accepted() -> None:
            self.set_project_modules(dialog.modules.paths())
            self.run()

        dialog.accepted.connect(accepted)
        self._run_config_dialog = dialog
        dialog.open()

    def _may_load(self, what: str, names: list[str], code: str = "") -> bool:
        """Module files are code, so ask before loading the ones a file
        opened names. ``code`` is shown: the user has not seen it."""
        if not self.confirm_discard:
            return True
        if code:
            # the code itself, at a size it can be read in, with the name and
            # the file it would become: not five lines behind Show Details
            step = read_step(code).name
            dialog = AddStepDialog(
                names[0],
                step,
                str(settings.my_steps_folder() / f"{step}.py"),
                code,
                self,
            )
            return dialog.exec() == QDialog.DialogCode.Accepted
        if names == ["The answer"]:  # what was pasted, not a file
            asked = (
                "What you pasted is a program, and it will run on this computer whenever "
                "the step is used.\n\nAdd it only if you trust where it came from. "
                "Add it?"
            )
            answer = QMessageBox.question(self, "Add this step?", asked)
            return bool(answer == QMessageBox.StandardButton.Yes)
        answer = QMessageBox.question(
            self,
            f"Load this {what}'s modules?",
            f"This {what} uses extra module files:\n\n"
            + "\n".join(names)
            + "\n\nThey are Python code and will run on this computer, now "
            "and whenever a workflow of the project runs. Load them?",
        )
        return answer == QMessageBox.StandardButton.Yes

    def _adopt_modules(self, what: str, names: list[str]) -> None:
        """A file opened names module files: they become the project's, for
        every open workflow. They are code, so ask before loading the ones
        not in use already."""
        names = list(dict.fromkeys(names))
        loaded = {_resolved(path) for path in self.all_modules()}
        new = [name for name in names if _resolved(name) not in loaded]
        added = [name for name in names if name not in self.project_modules]
        self.project_modules = [*self.project_modules, *added]
        if not (added or new):
            return
        if new:
            # not while the question is open: coming back from it loads
            # whatever is allowed
            self.declined_modules |= set(new)
            if not self._may_load(what, new):
                self._say("Modules not loaded. The Modules panel loads them later.")
                self.refresh()
                return
            self.declined_modules -= set(new)
        self.reload_library()

    # -- the served form ---------------------------------------------------

    def suggested_form_fields(self) -> list[str]:
        """Field names the first step reads from each submitted form."""
        chains = self.workflow.chains()
        if not chains or chains[0][0].kind != "segment":
            return []
        wanted = chains[0][0].params.get("field")
        if not isinstance(wanted, str) or isinstance(wanted, Reference):
            return []
        names = [part.split(":")[0].strip() for part in wanted.split(",")]
        return list(dict.fromkeys(n for n in names if n and n != "_" and "." not in n))

    def form_config(self) -> dict[str, Any] | None:
        """The form to serve: the one from Serve Settings, else one made of
        the fields the first step reads, else talkpipe's own (None)."""
        chosen = self.workflow.serve_settings
        fields = chosen.get("fields") or [
            {"name": name, "type": "text", "label": name.title(), "required": True}
            for name in self.suggested_form_fields()
        ]
        config = {"title": chosen.get("title"), "fields": fields}
        return {key: value for key, value in config.items() if value} or None

    def set_serve_settings(self, chosen: dict[str, Any]) -> None:
        if chosen != self.workflow.serve_settings:
            self._save_setting("serve", chosen)

    def serve_settings_dialog(self) -> None:
        self.inspector.commit()
        dialog = ServeSettingsDialog(
            self.workflow.serve_settings, self.suggested_form_fields(), self
        )
        dialog.accepted.connect(lambda: self.set_serve_settings(dialog.settings()))
        self._serve_dialog = dialog
        dialog.open()

    # -- what fits ---------------------------------------------------------

    @property
    def workflow(self) -> Workflow:
        return self.scene.workflow

    def fits_after_node(self, node_id: str) -> dict[str, Fit] | None:
        """How every segment fits after the step ``node_id``."""
        if node_id not in self.workflow.nodes:
            return None
        return components.fits_after(script_up_to(self.workflow, node_id))

    def fit_status(self, node_id: str, name: str) -> FitStatus | None:
        fits = self.fits_after_node(node_id)
        fit = fits.get(name) if fits else None
        return fit.status if fit else None

    def suggestion_for(self, node: Node) -> dict[str, Any]:
        """Parameters talkpipe suggests for ``node`` given what precedes it."""
        if node.kind != "segment" or not self.workflow.inputs_of(node.id):
            return {}
        fits = components.fits_after(script_into(self.workflow, node.id))
        fit = fits.get(node.name) if fits else None
        found = dict(fit.params) if fit and fit.status != "no" else {}
        return self.workbench.sensible(node, found)

    # -- testing steps -----------------------------------------------------

    def check_state(self, node: Node) -> tuple[CheckState | None, str]:
        """Where the test of the service ``node`` relies on stands, and what
        it found. The state is None for a step with no test, and for one
        that still lacks a required parameter."""
        key = check_key(node, self.component_for(node))
        if key is None:
            return None, ""
        if key in self._checking.values():
            return "testing", ""
        if key not in self.checks:
            return "untested", ""
        ok, message = self.checks[key]
        return ("passed" if ok else "failed"), message

    def testable_steps(self) -> list[str]:
        """The ids of this workflow's steps that have a test to run."""
        return [
            node.id
            for node in self.workflow.nodes.values()
            if check_key(node, self.component_for(node)) is not None
        ]

    def test_steps(self, node_ids: list[str]) -> None:
        """Test the steps ``node_ids`` that can be tested: ask the service
        each relies on whether it answers. Nothing else starts a test."""
        self.inspector.commit()
        asked = 0
        for node_id in node_ids:
            node = self.workflow.nodes.get(node_id)
            key = check_key(node, self.component_for(node)) if node else None
            if node is None or key is None or key in self._checking.values():
                continue  # steps set alike share one test
            self.checks.pop(key, None)
            self._checks_asked += 1
            check_id = str(self._checks_asked)
            self._checking[check_id] = key
            self.checker.test(check_id, node_text(node), node.kind, self.all_modules())
            asked += 1
        if asked:
            self._say("Testing…")
            self.refresh()

    def test_selected_step(self) -> None:
        node = self.scene.selected_node()
        if node is not None:
            self.test_steps([node.id])

    def test_all_steps(self) -> None:
        self.test_steps(self.testable_steps())

    def _on_check_result(self, check_id: str, ok: bool, message: str) -> None:
        key = self._checking.pop(check_id, None)
        if key is None:
            return
        self.checks[key] = (ok, message)
        self._say(
            f"{key[1]}: {message or 'the test passed'}"
            if ok
            else f"{key[1]}: the test failed. See Problems."
        )
        self.refresh()

    def _forget_checks(self) -> None:
        """Every step is untested again; a test still running is not heard."""
        self.checks.clear()
        self._checking.clear()

    def _update_test_actions(self) -> None:
        node = self.scene.selected_node()
        self.test_step_action.setEnabled(
            node is not None
            and not isinstance(node, Loop)
            and self.check_state(node)[0] not in (None, "testing")
        )
        self.test_all_action.setEnabled(bool(self.testable_steps()))

    # -- keeping everything in step ----------------------------------------

    def refresh(self) -> None:
        """Regenerate the script, re-check the types, and repaint."""
        self.script = workflow_script(self.workflow)
        self.analysis = components.analyse(self.script.text)
        if self.script_view.toPlainText() != self.script.text:
            self.script_view.setPlainText(self.script.text)  # keeps the scroll else

        # talkpipe lists a stage per step, in an order the script records;
        # a fork and a variable step have no line of their own to go by
        self._emits = None
        if len(self.script.order) == len(self.analysis.sequence):
            self._emits = dict(
                zip(self.script.order, self.analysis.sequence, strict=True)
            )

        by_node: dict[str, list[components.Issue]] = {}
        for issue in self.analysis.issues:
            node_id = self.script.node_at_line.get(issue.line)
            if node_id is not None:
                by_node.setdefault(node_id, []).append(issue)
        loose = dict(self.workflow.loose_ends())
        self.problems.clear()
        for node_id, item in self.scene.items_by_id.items():
            node = item.node
            issues = by_node.get(node_id, [])
            messages = [
                self.said_plainly(i.message, node)
                for i in issues
                if i.severity != "possible"
            ]
            severity: str | None = None
            component = self.component_for(node)
            if component is None:
                known = [name for kind, name in self.library if kind == node.kind]
                close = difflib.get_close_matches(node.name, known, n=2)
                messages.append(
                    f"'{node.name}' is not a {node.kind} the installed talkpipe knows."
                    + (
                        " Did you mean " + " or ".join(f"'{c}'" for c in close) + "?"
                        if close
                        else ""
                    )
                    + " A step of your own is a file in "
                    f"{settings.my_steps_folder()}: if you deleted it, put it back "
                    "there from the trash; if someone sent you this, ask them for "
                    "the .zip of the Python module. One from another module file is attached "
                    "in the Modules panel."
                )
                severity = "error"
            elif any(i.severity in ("mismatch", "error") for i in issues):
                severity = "mismatch"
            elif issues:
                severity = "possible"
            missing = missing_params(node, component)
            noted = self._step_notes(node, component, missing, loose.get(node_id))
            if noted:
                messages.extend(noted)
                severity = severity or "possible"
            check, found = self.check_state(node)
            if check == "untested" and self.workbench.answered(node_id):
                check, found = (
                    "passed",
                    (
                        "the service answered in the last run, which does not say that "
                        "its answers are right"
                    ),
                )
            if check == "failed":
                messages.append(f"the test of its service failed: {found}")
            elif check == "untested":
                messages.append(
                    "Not tested: click the mark on its corner to ask the "
                    "service it relies on whether it answers."
                )
            elif check == "passed":
                messages.append(f"Tested: {found or 'the service answered'}.")
            item.set_analysis(
                self.emits_of(node_id), severity, messages, missing, check
            )
            # in Problems: what is wrong, not what has yet to be looked at
            if check in ("untested", "passed"):
                messages.pop()
            self._list_problems(node, messages)
        for loop in self.workflow.loops.values():
            self._list_problems(loop, self._loop_notes(loop))
        for issue in self.analysis.issues:
            if issue.severity == "error":
                self._problem(issue.message)
        first = next(iter(self.workflow.outline()), None)
        for chain in self.workflow.chains():
            # a variable that starts a pipeline is its source
            if (
                chain[0].kind in ("segment", "fork")
                and chain[0] is not first
                # one that only defines something needs no items
                and not self.workflow.is_setup(chain, _sets_up)
            ):
                self._problem(
                    f"{chain[0].name}: this pipeline starts with a segment but is "
                    "not the first one, so it receives nothing when the workflow "
                    "runs. Give it a source, or link it after another step.",
                    chain[0].id,
                    "possible",
                )
        for module in components.modules():
            if module.status == "out of sync":
                self._problem(
                    f"{module.name} is out of sync: {module.error}. {OUT_OF_SYNC}"
                )
            elif module.error:
                self._problem(f"Extra module not loaded: {module.path}: {module.error}")
            for kind, name in module.replaced:
                # a note: replacing a component is allowed
                self._problem(
                    f'{module.name} replaces {module.replaces(kind, name)} "{name}"',
                    shade="possible",
                )
        self._show_modules()
        for info in self.plugins:
            if info.error:
                self._problem(f"Plugin {info.name} {info.error}")
        self.input_box.setVisible(self.needs_input())
        self.prompt_row.setVisible(self.has_prompt() or self.runner.interactive)
        count = self.problems.count()
        self.tabs.setTabText(
            self.tabs.indexOf(self.problems),
            f"Problems ({count})" if count else "Problems",
        )
        self.scene.refresh_links()
        self.scene.update()
        self._update_selection()
        self.composer.changed.emit()

    def _problem(self, text: str, node_id: str = "", shade: str = "no") -> None:
        """List ``text`` under Problems; clicking it selects ``node_id``."""
        entry = QListWidgetItem(theme.dot_icon(theme.FIT_COLOURS[shade]), text)
        if node_id:
            entry.setData(_NODE_ROLE, node_id)
        self.problems.addItem(entry)

    def _list_problems(self, node: Node, messages: list[str]) -> None:
        label = f"@{node.name}" if node.kind == "variable" else node.name
        for message in messages:
            self._problem(f"{label}: {message}", node.id)

    def _step_notes(
        self,
        node: Node,
        component: Component | None,
        missing: Iterable[str],
        rejoins_at: str | None,
    ) -> list[str]:
        """What is wrong with a step that the types do not say."""
        notes = []
        if shown := self.workbench.answer_shown(node):
            notes.append(shown)
        if node.kind == "variable":
            if not _VARIABLE_NAME.fullmatch(node.name):
                notes.append(
                    "a variable needs a name that starts with a letter and has "
                    "only letters, digits and _ in it."
                )
        elif component is not None:
            notes.extend(
                f"{node.name} needs a value for '{name}'. Set it in the "
                "step's parameters."
                for name in missing
            )
            notes.extend(bad_choices(node, component))
            if component.out_of_sync:
                notes.append(
                    f"{Path(component.module).name} no longer loads, so this "
                    "is its last good version. Run and Serve fail until the "
                    "file loads again."
                )
            # a component that takes **kwargs accepts any parameter name
            if not component.accepts_extra:
                notes.extend(
                    f"'{name}' is not a parameter of {node.name}. Clear it in the "
                    "step's parameters."
                    for name in node.params
                    if component.param(name) is None and name not in HIDDEN_PARAMS
                )
        if node.kind == "fork" and not self.workflow.outputs_of(node.id):
            notes.append(
                "this fork has no branches yet, so it is left out of the "
                "script. Link it to the first step of each branch."
            )
        if rejoins_at is not None:
            join = self.workflow.label(rejoins_at)
            notes.append(
                "this branch ends here on the canvas, but in ChatterLang "
                "everything a fork's branches emit goes on to the step after "
                f"the fork, so its items reach {join} too. Link it to {join} "
                "to show that."
            )
        return notes

    def _loop_notes(self, loop: Loop) -> list[str]:
        notes = []
        if loop.times is None:
            notes.append(
                "the number of times must be a whole number. Until it is, the "
                "script runs the loop once."
            )
        if not self.workflow.outline(loop.id):
            notes.append(
                "this loop is empty. A pipeline belongs to it when its first "
                "step is inside the frame."
            )
        return notes

    def emits_of(self, node_id: str | None) -> str:
        """What a step emits, as far as talkpipe can tell."""
        if node_id is None:
            return ""
        if self._emits is not None:
            return self._emits.get(node_id, "")
        return self.analysis.emits_at(self.script.line_of_node.get(node_id, 0))

    def issues_for(self, node_id: str) -> list[str]:
        line = self.script.line_of_node.get(node_id)
        node = self.workflow.nodes.get(node_id)
        return [
            self.said_plainly(i.message, node)
            for i in self.analysis.issues
            if i.line == line and i.severity != "possible"
        ]

    def said_plainly(self, message: str, node: Node | None) -> str:
        """A form not filled in yet is no clash of types."""
        component = self.component_for(node) if node is not None else None
        if (
            node is not None
            and component is not None
            and component.param("field") is not None
            and str(node.params.get("field") or "_") == "_"
            and " in the incoming item, but receives dict" in message
        ):
            return "Choose the field it works on: set field, on the right."
        return message

    def list_anchor(self) -> tuple[Node | None, bool, bool]:
        """The step the component list is about, whether the list is of what
        can come before it, and whether the step was inferred.

        The selected step; with none selected, the first step of the last
        pipeline for "what can come before" and its last step otherwise.
        Only a segment has something before it: for any other selected step
        the list is of what can follow.
        """
        selected = self.scene.selected_node()
        if isinstance(selected, Loop):
            return None, False, False
        if selected is not None:
            return selected, self.list_before and selected.kind == "segment", False
        chains = self.workflow.chains()
        if not chains:
            return None, False, False
        chain = chains[-1]
        if self.list_before:
            return chain[0], True, True
        return self.workflow.nodes[self.workflow.tail_of(chain[0].id)], False, True

    def _update_list(self) -> None:
        """Mark the component list for the step it is about."""
        selected = self.scene.selected_node()
        node, before, inferred = self.list_anchor()
        # a selected source, variable or fork has only one side to list
        fixed = selected is not None and selected.kind != "segment"
        self.picker.set_direction(before if fixed else self.list_before, not fixed)
        if node is None:
            self.picker.set_context(None, None)
            return
        label = (
            title_of(node.name, node.kind)
            if node.kind in ("source", "segment")
            else (self.workflow.label(node.id))
        )
        if not before:
            self.picker.set_context(
                self.fits_after_node(node.id), label, inferred=inferred
            )
        elif node.kind != "segment":
            self.picker.set_context(
                None,
                label,
                before=True,
                message=(
                    f"The pipeline starts with <b>{html.escape(label)}</b>, which "
                    "takes no input. Select a segment to see what can come "
                    "before it."
                ),
            )
        else:
            fits = components.fits_before(node.name, dict(node.params))
            self.picker.set_context(fits, label, before=True, inferred=inferred)

    def _on_list_direction(self, before: bool) -> None:
        self.list_before = before
        self._update_list()

    def _update_selection(self) -> None:
        self._update_list()
        self.workbench.refresh()
        self._update_test_actions()
        node = self.scene.selected_node()
        if node is None:
            self._shown_node = None
            self.inspector.show_node(None, None)
            return
        if node.id != self._shown_node:
            self._shown_node = node.id
            self.inspector.show_node(node, self.component_for(node))
        if isinstance(node, Loop):
            self.inspector.show_types("", "", self._loop_notes(node))
            return
        self.inspector.show_types(
            self.emits_of(self.workflow.feeder_of(node.id)),
            self.emits_of(node.id),
            self.issues_for(node.id),
            self.suggestion_for(node),
        )

    def _on_workflow_changed(self, typing: tuple[str, str] | None = None) -> None:
        self.dirty = True
        self._update_title()
        self._record(typing)
        self.refresh()

    def _end_burst(self) -> None:
        self._burst = None

    # -- undo --------------------------------------------------------------

    def _saved_text(self) -> str:
        return json.dumps(self.workflow.to_dict(), sort_keys=True)

    def _record(self, typing: tuple[str, str] | None = None) -> None:
        """Note the workflow as it is now, so the change can be taken back.

        Keystrokes in one field (``typing`` names it) are one change: only
        the first of a run adds something to go back to.
        """
        now = self._saved_text()
        if now != self._snapshot:
            if not self._restoring:
                if typing is None or typing != self._burst:
                    self._undo.append(self._snapshot)
                    del self._undo[:-100]
                self._redo.clear()
            self._snapshot = now
            self._burst = typing
        self.undo_action.setEnabled(bool(self._undo))
        self.redo_action.setEnabled(bool(self._redo))

    def _forget_history(self) -> None:
        """Another workflow is being edited: there is nothing to go back to."""
        self._undo.clear()
        self._redo.clear()
        self._record()

    def _restore(self, back: list[str], forth: list[str]) -> None:
        """Go back to the workflow last put on ``back``, putting the one
        now on the canvas on ``forth``."""
        if not back:
            return
        forth.append(self._snapshot)
        selected = self.scene.selected_node()
        self._restoring = True
        try:
            self.scene.set_workflow(Workflow.from_dict(json.loads(back.pop())))
        finally:
            self._restoring = False
        if selected is not None:
            self.scene.select(selected.id)

    def undo(self) -> None:
        """Take back the last change to the workflow."""
        self.inspector.commit()
        self._restore(self._undo, self._redo)

    def redo(self) -> None:
        self._restore(self._redo, self._undo)

    def _on_selection_changed(self) -> None:
        self._update_selection()
        node = self.scene.selected_node()
        self.composer.selection_changed.emit(node.id if node is not None else "")

    def _on_node_clicked(self, _node_id: str) -> None:
        """Bring the clicked step's form to the front of its tabs. A panel
        the user closed stays closed."""
        dock = self.docks["Selected step"]
        if not dock.isHidden():
            dock.raise_()

    def _on_node_added(self, node_id: str) -> None:
        """Point a newly attached segment at the right part of its input."""
        shown = self.scene.items_by_id.get(node_id) or self.scene.frames.get(node_id)
        if shown is not None:
            self.view.reveal(shown)
        self._fill_parameters(node_id)

    def _fill_parameters(self, node_id: str) -> None:
        """Set the parameters of a step that say which part of its input it
        reads, from what the step before it emits. A parameter that already
        has a value is left alone."""
        node = self.workflow.nodes.get(node_id)
        if node is None:
            return
        suggestion = {
            k: v for k, v in self.suggestion_for(node).items() if k not in node.params
        }
        node.params.update(self.workbench.forgets(node))
        if suggestion:
            node.params.update(suggestion)
            self._shown_node = None  # the form must show the new values
            self._say(
                f"Filled in {suggestion_text(suggestion)} on {node.name}, to go with "
                "the step before it. Change it on the right."
            )

    def _on_palette_activated(self, kind: str, name: str) -> None:
        # at the position the fit marks describe: after the step the list
        # is about, or in front of it
        anchor, before, _ = self.list_anchor()
        selected = self.scene.selected_node()
        if isinstance(selected, Loop):
            anchor = selected  # into the frame
        chosen: Kind = cast("Kind", kind) if kind in theme.KIND_COLOURS else "segment"
        at = anchor.id if anchor is not None else None
        node = self.scene.add_component(
            chosen, name, after=None if before else at, before=at if before else None
        )
        # the new step is selected: show its form, as a click on it does
        self._on_node_clicked(node.id)

    def _on_problem_clicked(self, item: QListWidgetItem) -> None:
        node_id = item.data(_NODE_ROLE)
        if isinstance(node_id, str):
            self.scene.select(node_id)
            shown = self.scene.items_by_id.get(node_id) or self.scene.frames.get(
                node_id
            )
            if shown is not None:
                self.view.centerOn(shown)

    def _say(self, text: str) -> None:
        self.statusBar().showMessage(text, 8000)

    def _update_title(self) -> None:
        """Name the tab in front on its tab and on the window."""
        tab = self.tab
        index = self.canvases.indexOf(tab.view)
        self.canvases.setTabToolTip(index, str(tab.path) if tab.path else "")
        name = f"{tab.name}{' *' if tab.dirty else ''}"
        if self.project_path is not None:
            name += f" — {self.project_path.stem}"
        self.setWindowTitle(f"{name} — talkpipe composer")
        self._show_running()  # which names every tab

    # -- files -------------------------------------------------------------

    def _may_discard(self, tab: Tab | None = None) -> bool:
        tab = tab or self.tab
        if not tab.dirty or not self.confirm_discard:
            return True
        self.show_tab(tab)  # the one the question is about
        answer = QMessageBox.question(
            self,
            "Unsaved changes",
            f"{tab.name} has unsaved changes. Save them first?",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if answer == QMessageBox.StandardButton.Save:
            self.save()
            return not self.dirty  # still unsaved: the save was cancelled
        return answer == QMessageBox.StandardButton.Discard

    def new_workflow(self) -> None:
        if not self._may_discard():
            return
        self.path = None
        self.workbench.workflow_replaced()
        self.scene.set_workflow(Workflow())
        self._clear_output()
        self.view.reset_zoom()
        self._forget_history()
        self.dirty = False
        self._update_title()

    def _clear_output(self) -> None:
        """Drop the output of a workflow that is no longer on the canvas."""
        if not self.runner.is_running():
            self.output.clear()

    def _read_json(self, target: Path, what: str) -> Any:
        try:
            return json.loads(target.read_text(encoding="utf-8"))
        except OSError as e:
            raise WorkflowError(
                f"Could not read {target.name}: {e.strerror or e}"
            ) from e
        except ValueError as e:  # not JSON, or not text
            raise WorkflowError(
                f"{target.name} is not a {what}. To put a "
                "ChatterLang script on the canvas, use File ▸ Import Script."
            ) from e

    def _read_workflow(self, target: Path) -> Workflow:
        return Workflow.from_dict(self._read_json(target, "saved workflow (.tpflow)"))

    def load(self, path: str | Path) -> None:
        """Open a saved workflow in the tab in front, in place of what is
        there; raises ``WorkflowError`` if it is not one. :meth:`open_file`
        opens it in a tab of its own."""
        target = Path(path)
        self._show_loaded(self._read_workflow(target), target)

    def _show_loaded(self, workflow: Workflow, target: Path) -> None:
        # a workflow saved by an earlier composer names module files of its
        # own: they are the project's now, and no longer saved with it
        named = workflow.modules
        workflow.settings.pop("modules", None)
        self.workbench.workflow_replaced()
        self.scene.set_workflow(workflow)
        self._clear_output()
        # fitted once the window and the tab are shown: before that the view
        # has no size to fit to
        self.tab.fit_pending = True
        self.fit_opened()
        self._adopt_modules("workflow", named)
        self._forget_history()
        self.path = target
        self.dirty = False
        self._update_title()

    def open_file(self, path: str | Path) -> None:
        """Open a saved workflow in a tab of its own, or a project
        (``.tpproject``): every workflow of it, each in its own tab, in place
        of what is open, since one project is open at a time.

        A workflow that is already open is brought to the front instead, and
        an empty untitled tab in front is used rather than left behind.
        Raises ``WorkflowError`` for what could not be opened, after opening
        the rest of a project.
        """
        target = Path(path)
        if target.suffix in PROJECT_SUFFIXES:
            problems = []
            names, modules = self._project_files(target)
            if not self.close_project():
                return
            self._remember(target)  # the project, not each of its workflows
            self.project_path = target
            self._adopt_modules("project", modules)
            self._saved_modules = list(self.project_modules)
            for name in names:
                try:
                    self._open_workflow(name)
                except WorkflowError as e:
                    problems.append(str(e))
            self._update_title()
            if problems:
                raise WorkflowError("\n".join(problems))
            return
        self._open_workflow(target)
        self._remember(target)

    def _open_workflow(self, target: Path) -> None:
        for tab in self.tabs_open():
            if tab.path is not None and tab.path.resolve() == target.resolve():
                self.show_tab(tab)
                return
        workflow = self._read_workflow(target)
        if not self._pristine():
            self.new_tab()
        self._show_loaded(workflow, target)

    def _remember(self, target: Path) -> None:
        """Put a file opened or saved at the top of File ▸ Open Recent."""
        settings.add_recent_file(str(target.resolve()))

    def _fill_recent_menu(self) -> None:
        menu = self.recent_menu
        menu.clear()
        recent = settings.recent_files()
        for name in recent:
            action = menu.addAction(name)
            action.triggered.connect(lambda _=False, n=name: self.open_recent(n))
        if not recent:
            menu.addAction("No recent files").setEnabled(False)
            return
        menu.addSeparator()
        menu.addAction("Clear Menu", lambda: settings.set_recent_files([]))

    def open_recent(self, name: str) -> None:
        """Open a file, from File ▸ Open Recent or the Open dialog, telling
        the user when it cannot be opened; one that is gone is taken off
        File ▸ Open Recent."""
        try:
            self.open_file(name)
        except WorkflowError as e:
            if not Path(name).is_file():
                settings.set_recent_files(
                    [p for p in settings.recent_files() if p != name]
                )
            QMessageBox.warning(self, "Could not open", str(e))

    def _project_files(self, target: Path) -> tuple[list[Path], list[str]]:
        """The workflow files a project names, and its module files."""
        data = self._read_json(target, "project (.tpproject)")
        names = data.get("workflows") if isinstance(data, dict) else None
        modules = data.get("modules", []) if isinstance(data, dict) else None
        if not (
            isinstance(names, list)
            and isinstance(modules, list)
            and all(isinstance(module, str) for module in modules)
        ):
            raise WorkflowError(f"{target.name} is not a project (.tpproject).")
        # as written: relative to the project's own folder
        return (
            [target.parent / str(name) for name in names],
            [
                _resolved(target.parent / Path(module).expanduser())
                for module in modules
            ],
        )

    def _project_changed(self) -> bool:
        """The project's modules are not as its file has them."""
        return self.project_modules != self._saved_modules

    def _may_discard_project(self) -> bool:
        """Ask before dropping project modules that no project file names."""
        if not (self._project_changed() and self.confirm_discard):
            return True
        answer = QMessageBox.question(
            self,
            "Unsaved project",
            "The project's module files have changed since it was saved, and "
            "they are saved with the project, not with its workflows. Save "
            "the project first?",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if answer == QMessageBox.StandardButton.Save:
            self.save_project_dialog()
            return not self._project_changed()  # still so: the save was cancelled
        return answer == QMessageBox.StandardButton.Discard

    def close_project(self) -> bool:
        """Close every workflow and let go of the project's modules, leaving
        an empty project; asks first about unsaved changes. False when the
        user cancels."""
        tabs = self.tabs_open()
        if not (all(map(self._may_discard, tabs)) and self._may_discard_project()):
            return False
        for tab in tabs:
            tab.dirty = False  # asked about above
            self.close_tab(tab)
        self.project_path = None
        self.project_modules, self._saved_modules = [], []
        self.declined_modules.clear()
        self.reload_library(force=False)
        self._update_title()
        return True

    def save_project(self, path: str | Path) -> None:
        """Write the project: the files of the open tabs, left to right, and
        its module files, for :meth:`open_file` to open together. Tabs never
        saved are left out, and so are the global modules, which do not
        belong to a project."""
        target = Path(path)
        folder = target.parent.resolve()

        def named(file: str | Path) -> str:
            full = _resolved(file)
            try:
                return os.path.relpath(full, folder)
            except ValueError:  # on another drive
                return full

        names = [named(tab.path) for tab in self.tabs_open() if tab.path is not None]
        modules = [named(module) for module in self.project_modules]
        target.write_text(
            json.dumps({"format": 2, "workflows": names, "modules": modules}, indent=2)
            + "\n",
            encoding="utf-8",
        )
        self.project_path = target
        self._saved_modules = list(self.project_modules)
        self._update_title()
        self._remember(target)
        self._say(
            f"Saved the project {target.name}: {len(names)} workflows, "
            f"{len(modules)} modules"
        )

    def save_project_dialog(self) -> None:
        unsaved = [
            tab.name
            for tab in self.tabs_open()
            if tab.path is None
            and (tab.scene.workflow.nodes or tab.scene.workflow.loops)
        ]
        if unsaved:
            QMessageBox.information(
                self,
                "Save the workflows first",
                "A project lists the files of the open workflows, and "
                + ", ".join(unsaved)
                + (" has" if len(unsaved) == 1 else " have")
                + " not been saved to one yet. Save or close "
                + ("it" if len(unsaved) == 1 else "them")
                + ", then save the project.",
            )
            return
        chosen = self._save_path(
            "Save project",
            str(self.project_path or "workflows.tpproject"),
            PROJECT_FILTER,
        )
        if chosen:
            self._write(self.save_project, chosen)

    def open_dialog(self) -> None:
        chosen, _ = QFileDialog.getOpenFileNames(
            self, "Open workflows", "", OPEN_FILTER
        )
        for name in chosen:
            self.open_recent(name)

    def save_to(self, path: str | Path) -> None:
        self.inspector.commit()
        target = Path(path)
        target.write_text(
            json.dumps(self.workflow.to_dict(), indent=2) + "\n", encoding="utf-8"
        )
        self.path = target
        self.dirty = False
        self._update_title()
        self._remember(target)
        mine = sorted(
            {n.name for n in self.workflow.nodes.values()} & set(self.my_steps)
        )
        note = (
            f". To send it to someone, export the Python module: its .zip has your "
            f"{' and '.join(mine)} too"
            if mine
            else ""
        )
        self._say(f"Saved {target.name}{note}")

    def _write(self, write: Any, path: str | Path) -> None:
        """Save or export, telling the user when the file cannot be written."""
        try:
            write(path)
        except OSError as e:
            QMessageBox.warning(
                self,
                "Could not save",
                f"Could not write {Path(path).name}: {e.strerror or e}",
            )

    def save(self) -> None:
        if self.workbench.bench().kept is not None:
            self.workbench.save_step()  # a step of the user's own: to its file
        elif self.path is None:
            self.save_as_dialog()
        else:
            self._write(self.save_to, self.path)

    def _save_path(self, title: str, default: str, file_filter: str) -> str:
        """Where the user chooses to save; a name typed without an extension
        gets ``default``'s. Empty when they cancel."""
        chosen, _ = QFileDialog.getSaveFileName(self, title, default, file_filter)
        return with_ending(self, chosen, Path(default).suffix)

    def save_as_dialog(self) -> None:
        chosen = self._save_path("Save workflow", "workflow.tpflow", FILE_FILTER)
        for tab in self.tabs_open():
            if chosen and tab is not self.tab and tab.path == Path(chosen):
                QMessageBox.information(
                    self,
                    "It is open",
                    f"{Path(chosen).name} is open in another tab. Close that tab "
                    "first, or choose another name.",
                )
                return
        if chosen:
            self._write(self.save_to, chosen)

    def export_script(self, path: str | Path) -> None:
        self.inspector.commit()
        Path(path).write_text(self.script.text + "\n", encoding="utf-8")
        modules = "".join(
            f' --load-module "{m}"' for m in self.workbench.modules_to_run()
        )
        self._say(f'To run it: chatterlang_script --script "{path}"{modules}')

    def export_dialog(self) -> None:
        chosen, _ = QFileDialog.getSaveFileName(
            self, "Export ChatterLang script", "workflow.script", SCRIPT_FILTER
        )
        if chosen:
            self._write(self.export_script, chosen)

    # -- from a script -----------------------------------------------------

    def import_script(self, text: str, replace: bool = True) -> None:
        """Put the pipelines of ChatterLang ``text`` on the canvas.

        Raises ``WorkflowError``, changing nothing, when the text does not
        parse or uses what the canvas cannot draw.
        """
        # the form belongs to the workflow, not to its steps
        target = Workflow(settings=self.workflow.settings) if replace else self.workflow
        added = add_script(target, text)
        if replace:
            self.workbench.workflow_replaced()
        self.scene.set_workflow(target)
        if replace:
            self.path = None
            self._clear_output()
        self.dirty = True
        self._update_title()
        if added:
            self.scene.select(added[0].id)
        self.view.zoom_to_read()
        self._say(f"Added {len(added)} steps from the script")

    def paste_dialog(self, text: str | None = None) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Paste a ChatterLang script")
        dialog.resize(640, 420)
        layout = QVBoxLayout(dialog)
        layout.addWidget(
            QLabel(
                "Paste or type a ChatterLang script. Each pipeline becomes a "
                "row of linked steps; a fork's branches are stacked and a "
                "loop is a frame around its pipelines."
            )
        )
        editor = QPlainTextEdit()
        editor.setFont(_mono())
        editor.setPlaceholderText(
            'INPUT FROM echo[data="report.pdf"]\n| readFile\n| llmPrompt[field="content"]\n| print'
        )
        if text is None:
            text = QApplication.clipboard().text()
            if "|" not in text and "FROM" not in text:
                text = ""  # the clipboard holds something else
        editor.setPlainText(text)
        layout.addWidget(editor, 1)
        replace = QRadioButton("Replace what is on the canvas")
        add = QRadioButton("Add to what is on the canvas")
        (add if self.workflow.nodes else replace).setChecked(True)
        for choice in (replace, add):
            choice.setEnabled(bool(self.workflow.nodes))
            layout.addWidget(choice)
        problem = QLabel()
        problem.setObjectName("issue")
        problem.setWordWrap(True)
        problem.setVisible(False)
        layout.addWidget(problem)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Put on canvas")
        layout.addWidget(buttons)

        def accept() -> None:
            try:
                self.import_script(script_in(editor.toPlainText()), replace.isChecked())
            except WorkflowError as e:
                problem.setText(str(e))
                problem.setVisible(True)
                return
            dialog.accept()

        buttons.accepted.connect(accept)
        buttons.rejected.connect(dialog.reject)
        self._paste_dialog = dialog
        dialog.editor = editor  # type: ignore[attr-defined]  # reached by tests
        dialog.problem = problem  # type: ignore[attr-defined]  # reached by tests
        dialog.buttons = buttons  # type: ignore[attr-defined]  # reached by tests
        dialog.open()

    def import_dialog(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(
            self, "Import ChatterLang script", "", SCRIPT_FILTER
        )
        if not chosen:
            return
        try:
            text = Path(chosen).read_text(encoding="utf-8")
            add_script(Workflow(), text)  # raises before a tab is opened for it
            if not self._pristine():
                self.new_tab()
            self.import_script(text)
        except (OSError, UnicodeDecodeError, WorkflowError) as e:
            QMessageBox.warning(self, "Could not import", str(e))

    # -- running and serving -----------------------------------------------

    def widget_names(self) -> list[str]:
        """The widgets a run is told this window draws itself."""
        return sorted({*WIDGETS, *self.displays, *self.questions})

    def add_widget(self, name: str, factory: Any, kind: str = "show") -> None:
        """Draw the widget ``name`` with ``factory`` from now on, in every
        tab (``Composer.add_widget``)."""
        if kind == "ask":
            self.questions[name] = factory
        else:
            self.displays[name] = factory
        for tab in self._tabs.values():
            tab.runner.widgets = self.widget_names()

    def ask_each_run(self) -> dict[str, str] | None:
        """Ask for every parameter set to be asked at each run, and return
        the environment that gives the run the answers: None when the user
        cancelled one, so there is nothing to run."""
        environment: dict[str, str] = {}
        for chain in self.workflow.chains():
            for node in chain:
                for name, value in node.params.items():
                    asks = interaction.ASK_EACH_RUN.fullmatch(str(value))
                    if asks is None or f"TALKPIPE_{asks[1]}" in environment:
                        continue
                    key, kind = asks[1], asks[2]
                    props: dict[str, Any] = {
                        "label": f"{self.workflow.label(node.id)}: {name}",
                        "default": self.tab.answers.get(key),
                        "format": "url" if kind == "url" else None,
                    }
                    answered, answer = interaction.answer(
                        self,
                        self._asking_title(self.tab),
                        interaction.ASK_WIDGETS[kind],
                        props,
                    )
                    if not answered:
                        return None
                    self.tab.answers[key] = str(answer)
                    environment[f"TALKPIPE_{key}"] = str(answer)
        return environment

    @staticmethod
    def _asking_title(tab: Tab) -> str:
        """The title of a question a workflow asks: whose question it is. A
        workflow not saved yet has no name worth showing ("Untitled")."""
        named = tab.path or tab.scene.workflow.settings.get("name")
        return f"{tab.name} asks" if named else "The workflow asks"

    def _on_asked(self, asked: str, widget: str, props: Any, tab: Tab) -> None:
        """A run asks the user something."""
        if widget == "line":  # a prompt source: typed under the output
            if not tab.prompted:
                tab.prompted = True
                self._append_output(
                    "Waiting for input: type a line below and press Enter. "
                    "End input (or Stop) finishes the run.\n\n",
                    tab,
                )
            if tab is self.tab:
                self.prompt_row.setVisible(True)
                self._set_prompt_active(True)
            return
        question = self.questions.get(widget)
        if question is not None:
            answer = question(dict(props), self)
            answered = answer is not None
        else:
            answered, answer = interaction.answer(
                self, self._asking_title(tab), widget, dict(props)
            )
        if answered:
            tab.runner.reply(asked, answer)
        else:
            tab.cancelled = True
            tab.runner.cancel(asked)

    def _on_shown(self, key: str, widget: str, props: Any, tab: Tab) -> None:
        """A run shows the user something."""
        tab.dashboard.show_update(key, widget, props)
        if not tab.displayed:
            tab.displayed = True
            # where to look, unless a line is being waited for under the output
            if tab is self.tab and not tab.runner.interactive:
                self.tabs.setCurrentWidget(self.dashboards)

    def has_prompt(self) -> bool:
        """True when a pipeline starts with the ``prompt`` source, whose
        lines are typed under the output."""
        return any(
            chain[0].kind == "source" and chain[0].name == "prompt"
            for chain in self.workflow.chains()
        )

    def _set_prompt_active(self, active: bool) -> None:
        for widget in (self.prompt_line, self.prompt_send, self.prompt_end):
            widget.setEnabled(active)
        self.prompt_line.setPlaceholderText(
            "Type a line for the prompt source and press Enter"
            if active
            else "Press Run, then type here: each line goes to the prompt source"
        )
        if active:
            self.prompt_line.setFocus()

    def send_prompt_line(self) -> None:
        if not self.runner.interactive:
            return
        text = self.prompt_line.text()
        self.prompt_line.clear()
        self._append_output(f"> {text}\n")
        self.runner.send_line(text)
        # until the workflow has dealt with this line and asks for the next
        self._set_prompt_active(False)

    def end_prompt_input(self) -> None:
        self.runner.end_input()
        self._set_prompt_active(False)

    def needs_input(self) -> bool:
        """True when the first pipeline starts with a segment and so reads
        its items from the input box."""
        return self.workflow.fed(_sets_up) is not None

    def serve_problem(self) -> str | None:
        """Why this workflow cannot be served, or None if it can."""
        chains = self.workflow.chains()
        if not chains:
            return "There is nothing to serve yet. Add at least one segment."
        if self.workflow.loops:
            return (
                "Serving needs a single pipeline, and a loop is a script of "
                "its own. Remove the loop frame to serve what is in it."
            )
        if len(chains) > 1:
            return (
                "Serving needs a single pipeline. Link the steps into one "
                "chain or remove the extra ones."
            )
        first = chains[0][0]
        if first.kind in ("source", "variable"):
            return (
                "A served workflow receives each submitted form as its input, "
                "so it must start with a segment, not a source. Remove the "
                f"'{self.workflow.label(first.id)}' {first.kind} to serve the rest."
            )
        return None

    def run(self) -> None:
        self.workbench.run()

    def prepare_output(self) -> None:
        """Clear what the last run left on show, for a new one."""
        self.output.clear()
        self.tab.dashboard.clear()
        self.tab.printed = self.tab.displayed = self.tab.prompted = False
        self.tab.cancelled = False

    def show_export(self) -> None:
        """Bring the Export panel forward: the workflow in every form."""
        self.inspector.commit()
        for dock in self.composer.panes():
            if dock.windowTitle() == "Export":
                dock.show()
                dock.raise_()
                return
        self.use_dialog()  # started without plugins

    def use_dialog(self) -> None:
        """Export the workflow as a folder."""
        self.inspector.commit()
        if self.workflow.nodes:
            dialog = UseDialog(self)
            self.workbench.dialog = dialog
            dialog.open()

    def new_step_for(self, wanted: str) -> None:
        """Start the file of a step for what was searched for and not found."""
        name = step_name(wanted) or "my_step"
        folder = settings.my_steps_folder()
        target = folder / f"{name}.py"
        if name in self.workbench.taken_names():
            self._say(f"There is a step called {name} already.")
            return
        try:
            folder.mkdir(parents=True, exist_ok=True)
            target.write_text(
                STEP_TEMPLATE.format(name=name, about=wanted.strip().capitalize()),
                encoding="utf-8",
            )
        except OSError as e:
            QMessageBox.warning(self, "Could not save", f"{target}: {e.strerror or e}")
            return
        self.reload_library()
        self.edit_modules([str(target)])
        self._say(f"{target} has a step to fill in. Save it, and it is used here.")

    def serve(self) -> None:
        if self.runner.is_running():
            return
        problem = self.serve_problem()
        for tab in self._tabs.values():
            if (
                tab is not self.tab
                and tab.mode == "serve"
                and tab.port == self.tab.port
            ):
                problem = problem or (
                    f"{tab.name} is being served on port {tab.port}. Choose "
                    "another port for this workflow."
                )
        if problem:
            QMessageBox.information(self, "Cannot serve this workflow", problem)
            return
        self.inspector.commit()
        # asked once, for the whole time the workflow is served
        answers = self.ask_each_run()
        if answers is None:
            self._say("Not served: a question was cancelled.")
            return
        self.serve_bar.show()
        self.tabs.setCurrentWidget(self.run_panel)
        self.output.clear()
        form = self.form_config()
        self.runner.serve(
            self.script.text,
            self.port.value(),
            modules=self.all_modules(),
            form_config=form,
            display_property=str(
                self.workflow.serve_settings.get("display_property", "")
            ),
            environment=answers,
        )
        names = [f["name"] for f in (form or {}).get("fields", [])] or ["prompt"]
        self._append_output(
            "The form has the field"
            + ("s " if len(names) > 1 else " ")
            + ", ".join(names)
            + ": each submission reaches the first step as an item with "
            "those values (Run ▸ Serve Settings changes the form).\n"
            + self.whole_submission_note(names[0])
            + self.asking_note()
        )

    def whole_submission_note(self, field: str) -> str:
        """A line for the Serve output when the first step reads the whole
        submission although it could read one field of it: Run hands it plain
        lines, so the workflow worked there, but served it is given the form's
        dictionary."""
        chains = self.workflow.chains()
        if not chains:
            return ""
        first = chains[0][0]
        component = self.component_for(first)
        if component is None or "field" not in {p.name for p in component.params}:
            return ""
        if str(first.params.get("field", "")).strip():
            return ""
        return (
            f"{self.workflow.label(first.id)} reads each whole submission (a "
            "dictionary of the form's fields), not the text typed: set its "
            f'field parameter, e.g. field="{field}", to give it one value.\n'
        )

    def asking_note(self) -> str:
        """A line for the Serve output when a step asks the user something:
        a served workflow has nobody at this window to answer."""
        asking = [
            self.workflow.label(node.id)
            for chain in self.workflow.chains()
            for node in chain
            if getattr(self.component_for(node), "interacts", "") == "asks"
        ]
        if not asking:
            return ""
        return (
            f"{', '.join(asking)} asks the user something, and a served "
            "workflow has nobody to ask: it uses the step's default or its "
            "configuration key, and fails without either.\n"
        )

    def served_url(self, tab: Tab | None = None) -> str:
        return f"http://localhost:{(tab or self.tab).port}"

    def stop(self) -> None:
        self.runner.stop()

    def open_in_browser(self) -> None:
        QDesktopServices.openUrl(QUrl(f"{self.served_url()}/stream"))

    def _on_output(self, text: str, tab: Tab | None = None) -> None:
        (tab or self.tab).printed = True
        self._append_output(text, tab)

    def _append_output(self, text: str, tab: Tab | None = None) -> None:
        output = (tab or self.tab).output
        output.moveCursor(output.textCursor().MoveOperation.End)
        output.insertPlainText(text)
        output.ensureCursorVisible()

    def _show_running(self) -> None:
        """Say which workflows are running: a mark on their tabs and their
        names in the status bar, whatever tab is in front. Run, Serve and
        Stop are for the tab in front."""
        running = []
        for index, tab in enumerate(self.tabs_open()):
            name = f"{tab.name}{' *' if tab.dirty else ''}"
            self.canvases.setTabText(index, RUN_MARKS.get(tab.mode, "") + name)
            self.canvases.tabBar().setTabTextColor(
                index, QColor(theme.FIT_COLOURS["yes"]) if tab.mode else QColor()
            )
            if tab.mode == "serve":
                running.append(f"⇄ {tab.name} at {self.served_url(tab)}")
            elif tab.mode:
                running.append(f"▶ {tab.name}")
        self.running.setText("    ".join(running))
        self.running.setToolTip(
            "Running now. A tab's Run, Stop and Output are its own." if running else ""
        )
        mode = self.tab.mode
        self.run_action.setEnabled(not mode)
        self.serve_action.setEnabled(not mode)
        self.stop_action.setEnabled(bool(mode))
        self.browser_action.setEnabled(mode == "serve")
        # the port in the box is the one "Open in Browser" goes to
        self.port.setEnabled(not mode)

    def _told(self, text: str, tab: Tab) -> None:
        """A status line about a tab, naming it when it is not in front."""
        self._say(text if tab is self.tab else f"{tab.name}: {text}")

    def _on_started(self, mode: str, tab: Tab | None = None) -> None:
        tab = tab or self.tab
        tab.mode = mode
        self._show_running()
        if mode == "serve":
            self._append_output(
                f"Serving this workflow at {self.served_url(tab)} "
                "(Run ▸ Open in Browser). Press Stop to end it. Changes made "
                "on the canvas take effect the next time you press Serve.\n\n",
                tab,
            )
            self._told(f"Serving at {self.served_url(tab)}", tab)
        else:
            self._told("Running…", tab)

    def _on_finished(self, mode: str, code: int, tab: Tab | None = None) -> None:
        tab = tab or self.tab
        tab.mode = ""
        if tab.view not in self._tabs:
            return  # its tab was closed, which stopped it
        self._show_running()
        if tab is self.tab:
            self._set_prompt_active(False)
        if mode == "run" and not tab.runner.stopped:
            self.workbench.finished(tab, code)
        if tab.runner.stopped:  # asked for: its exit code is not a failure
            if mode == "run":
                self.workbench.was_stopped(tab)
            self._told("Server stopped" if mode == "serve" else "Run stopped", tab)
            if mode == "run":
                self._append_output("\n[stopped]\n", tab)
            return
        what = "Server stopped" if mode == "serve" else "Run finished"
        if code != 0:
            what = (
                f"{what} with exit code"
                if mode == "serve"
                else "The run failed: exit code"
            )
            what = f"{what} {code}"
        self._told(what, tab)
        if code != 0 and mode == "run":
            self._append_output(f"\n[exit code {code}]\n", tab)
        elif mode == "run" and not tab.printed and tab.cancelled:
            self._append_output(
                "The run finished without printing anything: a question was "
                "cancelled, which ends that step's part of the run.\n",
                tab,
            )
        elif mode == "run" and not tab.printed:
            # the Problems tab is the one of the workflow in front
            count = self.problems.count() if tab is self.tab else 0
            self._append_output(
                "The run finished without printing anything. Items are "
                "shown only where a pipeline reaches a print step."
                + (
                    f" The Problems tab lists {count} thing"
                    f"{'s' if count > 1 else ''} to check."
                    if count
                    else ""
                )
                + "\n",
                tab,
            )

    # -- misc --------------------------------------------------------------

    def show_help(self, topic: str = "") -> None:
        """Open the help window, at ``topic`` if one is named."""
        if self._help is None:
            self._help = HelpWindow(self)
        if topic:
            self._help.show_topic(topic)
        self._help.show()
        self._help.raise_()
        self._help.activateWindow()

    def about(self) -> None:
        QMessageBox.about(
            self,
            "About talkpipe composer",
            f"<b>talkpipe composer {__version__}</b><br>"
            "Build talkpipe workflows by drag and drop.<br><br>"
            f"talkpipe {components.talkpipe_version()}<br>"
            f"Plugins: {self._plugin_summary()}",
        )

    def _plugin_summary(self) -> str:
        if not self.plugins:
            return "none"
        return ", ".join(
            f"{info.name}"
            + (f" ({info.origin})" if info.origin else "")
            + (" [not running]" if info.error else "")
            for info in self.plugins
        )

    def closeEvent(self, event: QCloseEvent) -> None:
        for tab in self.tabs_open():
            if not self._may_discard(tab):
                event.ignore()
                return
        if not self._may_discard_project():
            event.ignore()
            return
        self.checker.stop()
        for tab in self._tabs.values():
            tab.runner.stop()
            # the scene outlives nothing: stop listening before Qt tears it down
            tab.scene.selectionChanged.disconnect(self._on_selection_changed)
        plugins.close(self.plugins)
        event.accept()
