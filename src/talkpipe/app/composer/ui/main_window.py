"""The application window: palette, canvas, inspector, and the run panel."""

from __future__ import annotations

import difflib
import html
import json
import re
from pathlib import Path
from typing import Any, cast

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QAction, QCloseEvent, QDesktopServices, QFont, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QDockWidget,
    QFileDialog,
    QHBoxLayout,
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
    QSpinBox,
    QTabWidget,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from talkpipe.app.composer import __version__, components, plugins, settings
from talkpipe.app.composer.api import Composer
from talkpipe.app.composer.components import (
    FLOW_NAMES,
    HIDDEN_PARAMS,
    Analysis,
    Component,
    Fit,
    FitStatus,
)
from talkpipe.app.composer.importer import add_script
from talkpipe.app.composer.model import Kind, Loop, Node, Workflow, WorkflowError
from talkpipe.app.composer.plugins import PluginInfo
from talkpipe.app.composer.runner import Runner
from talkpipe.app.composer.script import (
    Reference,
    Script,
    script_into,
    script_up_to,
    workflow_script,
)
from talkpipe.app.composer.ui import theme
from talkpipe.app.composer.ui.canvas import CanvasScene, CanvasView
from talkpipe.app.composer.ui.dialogs import (
    RunConfigDialog,
    ServeSettingsDialog,
    SettingsDialog,
)
from talkpipe.app.composer.ui.environment import used_keys
from talkpipe.app.composer.ui.help import HelpWindow
from talkpipe.app.composer.ui.inspector import Inspector
from talkpipe.app.composer.ui.palette import Palette, suggestion_text

FILE_FILTER = "talkpipe workflows (*.tpflow);;All files (*)"
SCRIPT_FILTER = "ChatterLang scripts (*.script);;All files (*)"
_NODE_ROLE = Qt.ItemDataRole.UserRole
_VARIABLE_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]*")


def missing_params(node: Node, component: Component | None) -> list[str]:
    """The required parameters of a step that have no value yet."""
    if component is None or node.kind == "variable":
        return []
    return [
        param.name
        for param in component.params
        if param.required and node.params.get(param.name) is None
    ]


class MainWindow(QMainWindow):
    def __init__(
        self, workflow: Workflow | None = None, load_plugins: bool = True
    ) -> None:
        super().__init__()
        self.path: Path | None = None
        self.dirty = False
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
        #: The running process has printed something.
        self._printed = False
        # Undo and redo: the workflow as saved text, one entry per change
        self._undo: list[str] = []
        self._redo: list[str] = []
        self._snapshot = ""
        self._restoring = False
        #: The field whose typing is being undone as one change.
        self._burst: tuple[str, str] | None = None
        #: False after declining to load the modules an opened file names.
        self.modules_allowed = True
        self.module_problems = components.load_modules(
            [*settings.global_modules(), *(workflow.modules if workflow else [])]
        )

        self.library: dict[tuple[str, str], Component] = self._load_library()
        self.typed = components.has_type_information()

        self.scene = CanvasScene(workflow)
        self.scene.fit_lookup = self.fit_status
        self.view = CanvasView(self.scene)
        self.picker = Palette(list(self.library.values()))
        self.inspector = Inspector()
        self.runner = Runner(self)

        self._build_centre()
        self._build_docks()
        self._build_actions()

        self.scene.workflow_changed.connect(self._on_workflow_changed)
        self.scene.selectionChanged.connect(self._on_selection_changed)
        self.scene.node_added.connect(self._on_node_added)
        self.scene.node_clicked.connect(self._on_node_clicked)
        self.scene.node_linked.connect(self._fill_parameters)
        self.scene.message.connect(self._say)
        self.picker.activated.connect(self._on_palette_activated)
        self.picker.direction_changed.connect(self._on_list_direction)
        self.inspector.params_changed.connect(self._on_inspector_changed)
        self.inspector.editing_finished.connect(self._end_burst)
        self.runner.output.connect(self._on_output)
        self.runner.started.connect(self._on_started)
        self.runner.finished.connect(self._on_finished)

        #: What plugins work with; see talkpipe.app.composer.api.
        self.composer = Composer(self)
        self.runner.started.connect(self.composer.run_started)
        self.runner.output.connect(self.composer.run_output)
        self.runner.finished.connect(self.composer.run_finished)
        self.plugins: list[PluginInfo] = []
        self._load_plugins = load_plugins
        self._help: HelpWindow | None = None

        self.resize(1360, 860)
        # for a window inside some other application; chatterlang_composer
        # itself makes the whole application light (theme.use_light_colours)
        self.setPalette(theme.light_palette())
        self.setStyleSheet(theme.STYLE)
        if self.typed:
            # room for the legend from the start: it appears with the first
            # selection and must not widen the panel then
            self.picker.setMinimumWidth(self.picker.legend.sizeHint().width() + 12)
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
        centre = QWidget()
        layout = QVBoxLayout(centre)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.banner = QLabel(
            f"talkpipe {components.talkpipe_version()} does not describe its "
            "components' input and output types, so nothing can be marked as "
            "fitting or not. That guidance needs a talkpipe release that "
            "includes talkpipe.catalog; building and running workflows works "
            "as it is."
        )
        self.banner.setObjectName("banner")
        self.banner.setWordWrap(True)
        self.banner.setVisible(not self.typed)
        layout.addWidget(self.banner)
        layout.addWidget(self.view, 1)
        self.setCentralWidget(centre)

    def _dock(
        self, title: str, widget: QWidget, area: Qt.DockWidgetArea
    ) -> QDockWidget:
        dock = QDockWidget(title, self)
        dock.setObjectName(title)
        dock.setWidget(widget)
        dock.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetMovable
            | QDockWidget.DockWidgetFeature.DockWidgetFloatable
            | QDockWidget.DockWidgetFeature.DockWidgetClosable
        )
        self.addDockWidget(area, dock)
        self.docks[title] = dock
        return dock

    def _build_docks(self) -> None:
        self.docks: dict[str, QDockWidget] = {}
        self._dock("Components", self.picker, Qt.DockWidgetArea.LeftDockWidgetArea)
        self._dock(
            "Selected step", self.inspector, Qt.DockWidgetArea.RightDockWidgetArea
        )

        mono = QFont("monospace")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        self.script_view = QPlainTextEdit()
        self.script_view.setReadOnly(True)
        self.script_view.setFont(mono)
        self.script_view.setPlaceholderText(
            "The ChatterLang script for this workflow appears here."
        )
        self.problems = QListWidget()
        self.problems.itemClicked.connect(self._on_problem_clicked)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setFont(mono)
        self.output.setPlaceholderText("Output of Run and Serve appears here.")
        self.input_box = QPlainTextEdit()
        self.input_box.setFont(mono)
        self.input_box.setMaximumHeight(70)
        self.input_box.setPlaceholderText(
            "Input for a workflow that starts with a segment: one item per line."
        )
        run_panel = QWidget()
        run_layout = QVBoxLayout(run_panel)
        run_layout.setContentsMargins(4, 4, 4, 4)
        self.prompt_line = QLineEdit()
        self.prompt_line.setFont(mono)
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
        run_layout.addWidget(self.output, 1)
        run_layout.addWidget(self.input_box)
        run_layout.addWidget(self.prompt_row)
        self._set_prompt_active(False)

        self.tabs = QTabWidget()
        self.tabs.addTab(self.script_view, "Script")
        self.tabs.addTab(self.problems, "Problems")
        self.tabs.addTab(run_panel, "Output")
        bottom = self._dock(
            "Workflow", self.tabs, Qt.DockWidgetArea.BottomDockWidgetArea
        )
        self.resizeDocks([bottom], [210], Qt.Orientation.Vertical)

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
        self.new_action = self._action(
            "New", self.new_workflow, QKeySequence.StandardKey.New
        )
        self.open_action = self._action(
            "Open…", self.open_dialog, QKeySequence.StandardKey.Open
        )
        self.save_action = self._action(
            "Save", self.save, QKeySequence.StandardKey.Save
        )
        self.save_as_action = self._action(
            "Save As…", self.save_as_dialog, QKeySequence.StandardKey.SaveAs
        )
        self.export_action = self._action(
            "Export Script…",
            self.export_dialog,
            tip="Save the workflow as a ChatterLang script to run with chatterlang_script",
        )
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
            self.scene.delete_selection,
            QKeySequence.StandardKey.Delete,
            "Remove the selected steps and links",
        )
        self.undo_action = self._action(
            "Undo",
            self.undo,
            QKeySequence.StandardKey.Undo,
            "Take back the last change",
        )
        self.redo_action = self._action(
            "Redo", self.redo, QKeySequence.StandardKey.Redo, "Redo what was undone"
        )
        self.tidy_action = self._action(
            "Tidy", self.scene.tidy, "Ctrl+L", "Line every pipeline up left to right"
        )
        self.run_action = self._action(
            "▶ Run", self.run, "F5", "Run the workflow and show its output"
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
        self.run_config_action = self._action(
            "Run with Config…",
            self.run_with_config,
            "Ctrl+F5",
            "Name the extra module files this workflow needs, then run it",
        )
        self.serve_settings_action = self._action(
            "Serve Settings…",
            self.serve_settings_dialog,
            tip="Choose the fields of the served form and its title",
        )
        self.settings_action = self._action(
            "Settings…",
            self.settings_dialog,
            QKeySequence.StandardKey.Preferences,
            "talkpipe's configuration, and extra modules for every workflow",
        )
        self.stop_action.setEnabled(False)
        self.browser_action.setEnabled(False)

        self.port = QSpinBox()
        self.port.setRange(1024, 65535)
        self.port.setValue(2025)
        self.port.setPrefix("port ")
        self.port.setToolTip("Port the workflow is served on")

        self.fit_action = self._action(
            "Fit", self.view.zoom_to_fit, "Ctrl+9", "Show every step at once"
        )
        self.zoom_in_action = self._action(
            "Zoom In", self.view.zoom_in, tip="Draw the canvas larger (Ctrl++)"
        )
        # Ctrl+= as well: on most keyboards + needs Shift
        self.zoom_in_action.setShortcuts(
            [QKeySequence(QKeySequence.StandardKey.ZoomIn), QKeySequence("Ctrl+=")]
        )
        self.zoom_out_action = self._action(
            "Zoom Out",
            self.view.zoom_out,
            QKeySequence.StandardKey.ZoomOut,
            "Draw the canvas smaller (Ctrl+-)",
        )
        self.reset_zoom_action = self._action(
            "Actual Size", self.view.reset_zoom, "Ctrl+0", "Draw the canvas at 100%"
        )
        # short on the canvas, in full in the View menu
        self.zoom_in_action.setIconText("+")
        self.zoom_out_action.setIconText("\u2212")  # a minus sign
        self.view.zoom_changed.connect(
            lambda zoom: self._say(f"Zoom {round(zoom * 100)}%")
        )
        bar = QToolBar("Main")
        bar.setObjectName("Main")
        bar.setMovable(False)
        bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        for action in (self.new_action, self.open_action, self.save_action):
            bar.addAction(action)
        bar.addAction(self.paste_action)
        bar.addSeparator()
        # what arranges and zooms the drawing sits on the drawing; Delete is
        # the Delete key and Edit ▸ Delete
        self.view.set_tools(
            [
                self.tidy_action,
                self.zoom_out_action,
                self.zoom_in_action,
                self.fit_action,
            ]
        )
        self.run_button = self._menu_button(self.run_action, self.run_config_action)
        self.serve_button = self._menu_button(
            self.serve_action, self.serve_settings_action
        )
        bar.addWidget(self.run_button)
        bar.addWidget(self.serve_button)
        bar.addWidget(self.port)
        bar.addAction(self.stop_action)
        bar.addAction(self.browser_action)
        self.addToolBar(bar)

        file_menu = self.menuBar().addMenu("&File")
        for action in (
            self.new_action,
            self.open_action,
            self.save_action,
            self.save_as_action,
            self.import_action,
            self.export_action,
        ):
            file_menu.addAction(action)
        file_menu.addSeparator()
        file_menu.addAction(
            self._action("Quit", self.close, QKeySequence.StandardKey.Quit)
        )
        edit_menu = self.menuBar().addMenu("&Edit")
        edit_menu.addAction(self.undo_action)
        edit_menu.addAction(self.redo_action)
        edit_menu.addSeparator()
        edit_menu.addAction(self.paste_action)
        edit_menu.addAction(self.delete_action)
        edit_menu.addAction(self.tidy_action)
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
        run_menu = self.menuBar().addMenu("&Run")
        for action in (
            self.run_action,
            self.run_config_action,
            self.serve_action,
            self.serve_settings_action,
            self.stop_action,
            self.browser_action,
        ):
            run_menu.addAction(action)
        help_menu = self.help_menu = self.menuBar().addMenu("&Help")
        self.help_action = self._action(
            "Composer Help",
            self.show_help,
            QKeySequence.StandardKey.HelpContents,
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
        self.statusBar().showMessage("Ready")

    def _menu_button(self, action: QAction, extra: QAction) -> QToolButton:
        """A toolbar button that does ``action``, with a drop-down beside it
        offering ``action`` and ``extra``."""
        button = QToolButton()
        button.setDefaultAction(action)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        menu = QMenu(button)
        menu.addAction(action)
        menu.addAction(extra)
        button.setMenu(menu)
        return button

    # -- extra modules -----------------------------------------------------

    def all_modules(self) -> list[str]:
        """Module files Run and Serve load: the ones from Settings, then the
        workflow's own."""
        own = self.workflow.modules if self.modules_allowed else []
        return list(dict.fromkeys([*settings.global_modules(), *own]))

    def _load_library(self) -> dict[tuple[str, str], Component]:
        offered = (*components.flow_components(), *components.load_components())
        return {(c.kind, c.name): c for c in offered}

    def component_for(self, node: Node) -> Component | None:
        """What the component list knows about a step or a loop frame."""
        return self.library.get((node.kind, FLOW_NAMES.get(node.kind, node.name)))

    def reload_library(self) -> None:
        """Load the extra modules and list the components again."""
        self.module_problems = components.load_modules(self.all_modules())
        self.library = self._load_library()
        old = self.picker
        self.picker = Palette(list(self.library.values()))
        self.picker.activated.connect(self._on_palette_activated)
        self.picker.direction_changed.connect(self._on_list_direction)
        if self.typed:
            self.picker.setMinimumWidth(self.picker.legend.sizeHint().width() + 12)
        self.docks["Components"].setWidget(self.picker)
        old.deleteLater()
        self._shown_node = None  # the form may have gained or lost rows
        self.refresh()
        self.start_plugins()  # a module just loaded may have registered one
        if self.module_problems:
            self._say("Some extra modules could not be loaded: see Problems")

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
        # a setting changed there may be one the selected step falls back on
        dialog.finished.connect(self._settings_closed)
        self._settings_dialog = dialog
        dialog.open()

    def _settings_closed(self, _result: int = 0) -> None:
        self._shown_node = None  # the form shows what the settings give
        self.refresh()

    def set_workflow_modules(self, modules: list[str]) -> None:
        """The module files saved with this workflow."""
        if modules != self.workflow.modules:
            if modules:
                self.workflow.settings["modules"] = list(modules)
            else:
                self.workflow.settings.pop("modules", None)
            self._on_workflow_changed()
        self.modules_allowed = True
        self.reload_library()

    def run_with_config(self) -> None:
        if self.runner.is_running():
            return
        dialog = RunConfigDialog(self.workflow.modules, settings.global_modules(), self)

        def accepted() -> None:
            self.set_workflow_modules(dialog.modules.paths())
            self.run()

        dialog.accepted.connect(accepted)
        self._run_config_dialog = dialog
        dialog.open()

    def _adopt_modules(self) -> None:
        """An opened workflow names module files: they are code, so ask."""
        names = self.workflow.modules
        self.modules_allowed = True
        if not names:
            return
        if self.confirm_discard:
            answer = QMessageBox.question(
                self,
                "Load this workflow's modules?",
                "This workflow uses extra module files:\n\n"
                + "\n".join(names)
                + "\n\nThey are Python code and will run on this computer, now "
                "and whenever the workflow runs. Load them?",
            )
            if answer != QMessageBox.StandardButton.Yes:
                self.modules_allowed = False
                self._say("Modules not loaded. Run ▸ Run with Config loads them later.")
                return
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
        if not fields and not chosen.get("title"):
            return None
        config: dict[str, Any] = {}
        if chosen.get("title"):
            config["title"] = chosen["title"]
        if fields:
            config["fields"] = fields
        return config

    def set_serve_settings(self, chosen: dict[str, Any]) -> None:
        if chosen == self.workflow.serve_settings:
            return
        if chosen:
            self.workflow.settings["serve"] = chosen
        else:
            self.workflow.settings.pop("serve", None)
        self._on_workflow_changed()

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
        if not self.typed or node_id not in self.workflow.nodes:
            return None
        return components.fits_after(script_up_to(self.workflow, node_id))

    def fit_status(self, node_id: str, name: str) -> FitStatus | None:
        fits = self.fits_after_node(node_id)
        fit = fits.get(name) if fits else None
        return fit.status if fit else None

    def suggestion_for(self, node: Node) -> dict[str, Any]:
        """Parameters talkpipe suggests for ``node`` given what precedes it."""
        if (
            not self.typed
            or node.kind != "segment"
            or not self.workflow.inputs_of(node.id)
        ):
            return {}
        fits = components.fits_after(script_into(self.workflow, node.id))
        fit = fits.get(node.name) if fits else None
        return dict(fit.params) if fit and fit.status != "no" else {}

    # -- keeping everything in step ----------------------------------------

    def refresh(self) -> None:
        """Regenerate the script, re-check the types, and repaint."""
        self.script = workflow_script(self.workflow)
        self.analysis = components.analyse(self.script.text)
        self.script_view.setPlainText(self.script.text)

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
            messages = [i.message for i in issues if i.severity != "possible"]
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
                )
                severity = "error"
            elif any(i.severity in ("mismatch", "error") for i in issues):
                severity = "mismatch"
            elif issues:
                severity = "possible"
            noted = self._step_notes(node, component, loose.get(node_id))
            if noted:
                messages.extend(noted)
                severity = severity or "possible"
            item.set_analysis(
                self.emits_of(node_id),
                severity,
                messages,
                missing_params(node, component),
            )
            self._list_problems(node, messages)
        for loop in self.workflow.loops.values():
            self._list_problems(loop, self._loop_notes(loop))
        for issue in self.analysis.issues:
            if issue.severity == "error":
                self.problems.addItem(
                    QListWidgetItem(
                        theme.dot_icon(theme.FIT_COLOURS["no"]), issue.message
                    )
                )
        first = next(iter(self.workflow.outline()), None)
        for chain in self.workflow.chains():
            # a variable that starts a pipeline is its source
            if chain[0].kind in ("segment", "fork") and chain[0] is not first:
                entry = QListWidgetItem(
                    theme.dot_icon(theme.FIT_COLOURS["possible"]),
                    f"{chain[0].name}: this pipeline starts with a segment but is "
                    "not the first one, so it receives nothing when the workflow "
                    "runs. Give it a source, or link it after another step.",
                )
                entry.setData(_NODE_ROLE, chain[0].id)
                self.problems.addItem(entry)
        for problem in self.module_problems:
            self.problems.addItem(
                QListWidgetItem(
                    theme.dot_icon(theme.FIT_COLOURS["no"]),
                    f"Extra module not loaded: {problem}",
                )
            )
        for info in getattr(self, "plugins", ()):
            if info.error:
                self.problems.addItem(
                    QListWidgetItem(
                        theme.dot_icon(theme.FIT_COLOURS["no"]),
                        f"Plugin {info.name} {info.error}",
                    )
                )
        self.input_box.setVisible(self.needs_input())
        self.prompt_row.setVisible(self.has_prompt())
        count = self.problems.count()
        self.tabs.setTabText(1, f"Problems ({count})" if count else "Problems")
        self.scene.refresh_links()
        self.scene.update()
        self._update_selection()
        if hasattr(self, "composer"):
            self.composer.changed.emit()

    def _list_problems(self, node: Node, messages: list[str]) -> None:
        label = f"@{node.name}" if node.kind == "variable" else node.name
        for message in messages:
            entry = QListWidgetItem(
                theme.dot_icon(theme.FIT_COLOURS["no"]), f"{label}: {message}"
            )
            entry.setData(_NODE_ROLE, node.id)
            self.problems.addItem(entry)

    def _step_notes(
        self, node: Node, component: Component | None, rejoins_at: str | None
    ) -> list[str]:
        """What is wrong with a step that the types do not say."""
        notes = []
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
                for name in missing_params(node, component)
            )
            # a component that takes **kwargs accepts any parameter name
            if not component.accepts_extra:
                for name in node.params:
                    if component.param(name) is not None or name in HIDDEN_PARAMS:
                        continue
                    notes.append(
                        f"'{name}' is not a parameter of {node.name}. Clear "
                        "it in the step's parameters."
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
        return [
            i.message
            for i in self.analysis.issues
            if i.line == line and i.severity != "possible"
        ]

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
        label = self.workflow.label(node.id)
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
            fits = (
                components.fits_before(node.name, dict(node.params))
                if self.typed
                else None
            )
            self.picker.set_context(fits, label, before=True, inferred=inferred)

    def _on_list_direction(self, before: bool) -> None:
        self.list_before = before
        self._update_list()

    def _update_selection(self) -> None:
        self._update_list()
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

    def _on_workflow_changed(self) -> None:
        self._changed(None)

    def _on_inspector_changed(self) -> None:
        self._changed(self.inspector.typing)

    def _changed(self, typing: tuple[str, str] | None) -> None:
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

    def _restore(self, text: str) -> None:
        selected = self.scene.selected_node()
        self._restoring = True
        try:
            self.scene.set_workflow(Workflow.from_dict(json.loads(text)))
        finally:
            self._restoring = False
        if selected is not None:
            self.scene.select(selected.id)

    def undo(self) -> None:
        """Take back the last change to the workflow."""
        self.inspector.commit()
        if self._undo:
            previous = self._undo.pop()
            self._redo.append(self._snapshot)
            self._restore(previous)

    def redo(self) -> None:
        if self._redo:
            following = self._redo.pop()
            self._undo.append(self._snapshot)
            self._restore(following)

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
        if node_id in self.scene.frames:
            self.view.reveal(self.scene.frames[node_id])
        node = self.workflow.nodes.get(node_id)
        if node is None:
            return
        self.view.reveal(self.scene.items_by_id[node_id])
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
        if suggestion:
            node.params.update(suggestion)
            self._shown_node = None  # the form must show the new values
            self._say(
                f"Set {suggestion_text(suggestion)} on {node.name} so it reads "
                "the right part of what it receives."
            )

    def _on_palette_activated(self, kind: str, name: str) -> None:
        # at the position the fit marks describe: after the step the list
        # is about, or in front of it
        anchor, before, _ = self.list_anchor()
        selected = self.scene.selected_node()
        if isinstance(selected, Loop):
            anchor = selected  # into the frame
        chosen: Kind = cast("Kind", kind) if kind in theme.KIND_COLOURS else "segment"
        if anchor is not None and before:
            node = self.scene.add_component(chosen, name, None, before=anchor.id)
        else:
            node = self.scene.add_component(
                chosen, name, None, anchor.id if anchor is not None else None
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
        name = self.path.name if self.path else "Untitled"
        self.setWindowTitle(f"{name}{' *' if self.dirty else ''} — talkpipe composer")

    # -- files -------------------------------------------------------------

    def _may_discard(self) -> bool:
        if not self.dirty or not self.confirm_discard:
            return True
        answer = QMessageBox.question(
            self,
            "Unsaved changes",
            "This workflow has unsaved changes. Save them first?",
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
        self.modules_allowed = True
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

    def load(self, path: str | Path) -> None:
        """Open a saved workflow; raises ``WorkflowError`` if it is not one."""
        target = Path(path)
        try:
            data = json.loads(target.read_text(encoding="utf-8"))
        except OSError as e:
            raise WorkflowError(
                f"Could not read {target.name}: {e.strerror or e}"
            ) from e
        except ValueError as e:  # not JSON, or not text
            raise WorkflowError(
                f"{target.name} is not a saved workflow (.tpflow). To put a "
                "ChatterLang script on the canvas, use File ▸ Import Script."
            ) from e
        self.scene.set_workflow(Workflow.from_dict(data))
        self._clear_output()
        if self.isVisible():  # before that the view has no size to fit to
            self.view.zoom_to_fit()
        self._adopt_modules()
        self._forget_history()
        self.path = target
        self.dirty = False
        self._update_title()

    def open_dialog(self) -> None:
        if not self._may_discard():
            return
        chosen, _ = QFileDialog.getOpenFileName(self, "Open workflow", "", FILE_FILTER)
        if not chosen:
            return
        try:
            self.load(chosen)
        except WorkflowError as e:
            QMessageBox.warning(self, "Could not open", str(e))

    def save_to(self, path: str | Path) -> None:
        self.inspector.commit()
        target = Path(path)
        target.write_text(
            json.dumps(self.workflow.to_dict(), indent=2) + "\n", encoding="utf-8"
        )
        self.path = target
        self.dirty = False
        self._update_title()
        self._say(f"Saved {target.name}")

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
        if self.path is None:
            self.save_as_dialog()
        else:
            self._write(self.save_to, self.path)

    def save_as_dialog(self) -> None:
        chosen, _ = QFileDialog.getSaveFileName(
            self, "Save workflow", "workflow.tpflow", FILE_FILTER
        )
        if chosen:
            self._write(
                self.save_to,
                chosen if "." in Path(chosen).name else chosen + ".tpflow",
            )

    def export_script(self, path: str | Path) -> None:
        self.inspector.commit()
        Path(path).write_text(self.script.text + "\n", encoding="utf-8")
        self._say(f"Exported {Path(path).name}")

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
        # the form and the modules belong to the workflow, not to its steps
        target = Workflow(settings=self.workflow.settings) if replace else self.workflow
        added = add_script(target, text)
        self.scene.set_workflow(target)
        if replace:
            self.path = None
            self._clear_output()
        self.dirty = True
        self._update_title()
        if added:
            self.scene.select(added[0].id)
        self.view.zoom_to_fit()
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
        mono = QFont("monospace")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        editor.setFont(mono)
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
        replace.setEnabled(bool(self.workflow.nodes))
        add.setEnabled(bool(self.workflow.nodes))
        layout.addWidget(replace)
        layout.addWidget(add)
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
                self.import_script(editor.toPlainText(), replace.isChecked())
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
        if not self._may_discard():
            return
        chosen, _ = QFileDialog.getOpenFileName(
            self, "Import ChatterLang script", "", SCRIPT_FILTER
        )
        if not chosen:
            return
        try:
            self.import_script(Path(chosen).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, WorkflowError) as e:
            QMessageBox.warning(self, "Could not import", str(e))

    # -- running and serving -----------------------------------------------

    def has_prompt(self) -> bool:
        """True when a pipeline starts with the interactive ``prompt`` source."""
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

    def end_prompt_input(self) -> None:
        self.runner.end_input()
        self._set_prompt_active(False)

    def needs_input(self) -> bool:
        """True when the first pipeline starts with a segment and so reads
        its items from the input box."""
        first = next(iter(self.workflow.outline()), None)
        return first is not None and first.kind in ("segment", "fork")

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
        if self.runner.is_running():
            return
        if not self.workflow.nodes:
            self._say("Add a source and some segments first.")
            return
        self.inspector.commit()
        self.tabs.setCurrentIndex(2)
        self.output.clear()
        self._printed = False
        stdin = None
        if self.needs_input():
            typed = self.input_box.toPlainText()
            # an empty box is no items, not one empty item
            stdin = typed + "\n" if typed.strip() else ""
        self.runner.run(
            self.script.text,
            stdin,
            interactive=self.has_prompt(),
            modules=self.all_modules(),
        )
        if stdin == "":
            self._printed = True  # the silence is explained here
            self._append_output(
                "The input box is empty, so this workflow received no items. "
                "Type its input under this output, one item per line, and "
                "run again.\n\n"
            )
        if self.runner.interactive:
            self._set_prompt_active(True)
            self._append_output(
                "Waiting for input: type a line below and press Enter. "
                "End input (or Stop) finishes the run.\n\n"
            )

    def serve(self) -> None:
        if self.runner.is_running():
            return
        problem = self.serve_problem()
        if problem:
            QMessageBox.information(self, "Cannot serve this workflow", problem)
            return
        self.inspector.commit()
        self.tabs.setCurrentIndex(2)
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
        )
        names = [f["name"] for f in (form or {}).get("fields", [])] or ["prompt"]
        self._append_output(
            "The form has the field"
            + ("s " if len(names) > 1 else " ")
            + ", ".join(names)
            + ": each submission reaches the first step as an item with "
            "those values (Run ▸ Serve Settings changes the form).\n"
            + self.whole_submission_note(names[0])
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

    def served_url(self) -> str:
        return f"http://localhost:{self.port.value()}"

    def stop(self) -> None:
        self.runner.stop()

    def open_in_browser(self) -> None:
        QDesktopServices.openUrl(QUrl(self.served_url()))

    def _on_output(self, text: str) -> None:
        self._printed = True
        self._append_output(text)

    def _append_output(self, text: str) -> None:
        self.output.moveCursor(self.output.textCursor().MoveOperation.End)
        self.output.insertPlainText(text)
        self.output.ensureCursorVisible()

    def _on_started(self, mode: str) -> None:
        serving = mode == "serve"
        self.run_action.setEnabled(False)
        self.serve_action.setEnabled(False)
        self.stop_action.setEnabled(True)
        self.browser_action.setEnabled(serving)
        # the port in the box is the one "Open in Browser" goes to
        self.port.setEnabled(False)
        if serving:
            self._append_output(
                f"Serving this workflow at {self.served_url()} "
                "(Run ▸ Open in Browser). Press Stop to end it. Changes made "
                "on the canvas take effect the next time you press Serve.\n\n"
            )
            self._say(f"Serving at {self.served_url()}")
        else:
            self._say("Running…")

    def _on_finished(self, mode: str, code: int) -> None:
        self.run_action.setEnabled(True)
        self.serve_action.setEnabled(True)
        self.stop_action.setEnabled(False)
        self.browser_action.setEnabled(False)
        self.port.setEnabled(True)
        self._set_prompt_active(False)
        if self.runner.stopped:  # asked for: its exit code is not a failure
            self._say("Server stopped" if mode == "serve" else "Run stopped")
            if mode == "run":
                self._append_output("\n[stopped]\n")
            return
        what = "Server stopped" if mode == "serve" else "Run finished"
        self._say(what if code == 0 else f"{what} with exit code {code}")
        if code != 0 and mode == "run":
            self._append_output(f"\n[exit code {code}]\n")
        elif mode == "run" and not self._printed:
            count = self.problems.count()
            self._append_output(
                "The run finished without printing anything. Items are "
                "shown only where a pipeline reaches a print step."
                + (
                    f" The Problems tab lists {count} thing"
                    f"{'s' if count > 1 else ''} to check."
                    if count
                    else ""
                )
                + "\n"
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
        typed = "available" if self.typed else "not available in this talkpipe"
        QMessageBox.about(
            self,
            "About talkpipe composer",
            f"<b>talkpipe composer {__version__}</b><br>"
            "Build talkpipe workflows by drag and drop.<br><br>"
            f"talkpipe {components.talkpipe_version()}<br>"
            f"Type guidance: {typed}<br>Plugins: {self._plugin_summary()}",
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
        if not self._may_discard():
            event.ignore()
            return
        self.runner.stop()
        plugins.close(self.plugins)
        # the scene outlives nothing: stop listening before Qt tears it down
        self.scene.selectionChanged.disconnect(self._on_selection_changed)
        event.accept()
