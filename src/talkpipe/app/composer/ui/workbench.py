"""What the window does around the drawing: opening data, showing the rows at
every step, running again from a step, keeping steps as one of the user's
own, and taking the result away.

The window owns one :class:`Workbench` and hands it these jobs; everything
here works on the tab in front unless it is given one.
"""

from __future__ import annotations

import contextlib
import html
import json
import pickle  # nosec B403 - items written for this window's own runs
import shutil
import sys
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QFile, QPoint, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from talkpipe.app.composer import purposes, settings
from talkpipe.app.composer.components import Component, module_for
from talkpipe.app.composer.examples import EXAMPLES
from talkpipe.app.composer.importer import python_in, workflow_from_script
from talkpipe.app.composer.items import (
    StepItems,
    how_many,
    numbers_as_text,
)
from talkpipe.app.composer.keep import (
    CannotKeep,
    KeptStep,
    Setting,
    read_step,
    settings_offered,
    step_name,
    steps_to_keep,
    uses_of,
    whole_line,
    write_step,
)
from talkpipe.app.composer.model import Loop, Node, Workflow, WorkflowError
from talkpipe.app.composer.pipe_form import files_beside
from talkpipe.app.composer.purposes import title_of
from talkpipe.app.composer.script import (
    Reference,
    can_run_from,
    script_from,
    script_to_run,
    script_up_to,
)
from talkpipe.app.composer.ui.choose_model import ChooseModel
from talkpipe.app.composer.ui.environment import save_to_file
from talkpipe.app.composer.ui.items import ItemsPane, no_conditions
from talkpipe.app.composer.ui.keep import KeepDialog
from talkpipe.app.composer.ui.start import OpenTable, StartPage, TextToPaste
from talkpipe.app.composer.use import mark_of, new_folder, own_step, with_models
from talkpipe.app.composer.watch import shown_row
from talkpipe.pipe.read_table import pattern_of, read_table
from talkpipe.pipe.tables import summary_fields
from talkpipe.pipe.values import result_columns
from talkpipe.util.config import get_config
from talkpipe.util.constants import TALKPIPE_MODEL_NAME, TALKPIPE_SOURCE

if TYPE_CHECKING:
    from talkpipe.app.composer.ui.main_window import MainWindow, Tab

DATA_FILTER = "Tables (*.csv *.tsv *.xlsx *.json *.jsonl *.ndjson);;All files (*)"
SENT_FILTER = (
    "Steps and analyses "
    "(*.py *.tpflow *.tpproject *.tpgroup *.script *.zip);;All files (*)"
)
#: How many rows "Try a few rows" takes.
A_FEW = 20
#: The rows a kept step is tried on, when it is open in a tab of its own.
GIVEN = "input"
#: Sources that glue a table's row into one text called ``content``.
_GLUED = frozenset(["readcsv", "readtsv", "readjsonl"])


@dataclass
class Bench:
    """What the workbench knows about one tab."""

    rows: dict[str, StepItems] = field(default_factory=dict)
    #: What each step's rows depended on when it last ran.
    ran: dict[str, str] = field(default_factory=dict)
    #: The last whole run was of a few rows only.
    sampled: bool = False
    #: The step of the user's own that is open here, and its file.
    kept: KeptStep | None = None
    file: Path | None = None
    #: That file as it was when it was opened or saved here.
    text: str = ""
    #: The step just kept, until that was read.
    told: str = ""
    #: Taking the steps along was offered and declined, for these steps.
    declined: tuple[str, ...] = ()
    #: The empty canvas was asked for.
    blank: bool = False


class NotTaken(WorkflowError):
    """A step's code that was not taken in: why, under which title to say so
    (none when the user said no), and what the user can do about it."""

    def __init__(self, text: str, title: str = "", advice: str = "") -> None:
        super().__init__(text)
        self.title = title
        self.advice = advice


class Banner(QFrame):
    """One line above the canvas with what there is to do about it."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("banner")
        self.text = QLabel()
        self.text.setWordWrap(True)
        # under the text: beside it they would leave it a narrow column
        self._row = QHBoxLayout()
        self._row.addStretch(1)
        whole = QVBoxLayout(self)
        whole.setContentsMargins(12, 5, 12, 5)
        whole.setSpacing(4)
        whole.addWidget(self.text)
        whole.addLayout(self._row)
        self.buttons: list[QPushButton] = []
        #: Unticked, the bar does not come by itself any more.
        self.again = QCheckBox("Show this next time")
        self.again.toggled.connect(self._again)
        self._stop: Callable[[], object] | None = None
        self._shown: tuple[str, ...] = ()
        self.hide()

    def say(
        self,
        text: str,
        *actions: tuple[str, Callable[[], object]],
        stop: Callable[[], object] | None = None,
    ) -> None:
        """``stop``: offer "Show this next time", and call it when unticked."""
        self._stop = stop
        shown = (text, *(name for name, _ in actions), "stop" if stop else "")
        if shown == self._shown:
            return
        self._shown = shown
        for button in self.buttons:
            button.hide()
            button.deleteLater()
        self.text.setText(text)
        self.buttons = []
        for name, call in actions:
            button = QPushButton(name)
            button.clicked.connect(partial(self._act, call))
            if not self.buttons and name.endswith("…"):
                button.setObjectName("primary")
            self._row.insertWidget(len(self.buttons), button)
            self.buttons.append(button)
        self._row.removeWidget(self.again)
        self._row.insertWidget(len(self.buttons), self.again)
        self.again.setChecked(True)
        self.again.setVisible(stop is not None)
        self.setVisible(bool(text))

    def _again(self, on: bool) -> None:
        if not on and self._stop is not None:
            self._stop()

    @staticmethod
    def _act(call: Callable[[], object], _checked: bool = False) -> None:
        call()


def names_in(listed: str) -> list[str]:
    return [name.strip() for name in listed.split(",") if name.strip()]


class Workbench:
    def __init__(self, window: MainWindow) -> None:
        self.window = window
        self.pane = ItemsPane()
        self.pane.numbers_wanted.connect(self.read_as_numbers)
        self.pane.repair_wanted.connect(self.repair)
        self.pane.run_from_here.connect(self.run_from_selected)
        self.pane.units_found.connect(self.leave_out_units)
        self.banner = Banner()
        self._benches: dict[Any, Bench] = {}
        #: The dialog last opened, kept alive while it is on screen.
        self.dialog: QDialog | None = None

    # -- tabs --------------------------------------------------------------

    def bench(self, tab: Tab | None = None) -> Bench:
        return self._benches.setdefault(tab or self.window.tab, Bench())

    def tab_added(self, tab: Tab) -> None:
        page = StartPage()
        page.chosen.connect(self.open_data)
        page.example_chosen.connect(self.open_example)
        tab.view.set_cover(page)
        tab.runner.watched.connect(partial(self._on_watched, tab))
        tab.scene.node_opened.connect(self.open_step)
        tab.scene.menu_requested.connect(self.step_menu)

    def tab_closed(self, tab: Tab) -> None:
        self._benches.pop(tab, None)
        tab.runner.discard_items()

    def workflow_replaced(self) -> None:
        """Another workflow is in the tab in front: nothing seen here before
        belongs to it."""
        self._benches[self.window.tab] = Bench()

    # -- something to work on ----------------------------------------------

    def open_data(self, what: str) -> None:
        """Start from what the user has; see ``StartPage.chosen``."""
        window = self.window
        if what == "blank":
            self.bench().blank = True
            self.refresh()
        elif what == "table":
            several, _ = QFileDialog.getOpenFileNames(
                window,
                "Open a table, or several with the same columns",
                "",
                DATA_FILTER,
            )
            if several:
                self.open_tables(several)
        elif what == "folder":
            chosen = QFileDialog.getExistingDirectory(window, "A folder of documents")
            if chosen:
                self.start_with("readDocuments", {"path": chosen})
        elif what == "text":
            paste = TextToPaste(window)
            paste.accepted.connect(
                lambda: (
                    self.start_with(
                        "echo", {"data": paste.edit.toPlainText(), "delimiter": ""}
                    )
                    if paste.edit.toPlainText().strip()
                    else None
                )
            )
            self._open(paste)
        elif what == "prompt":
            self.start_with("prompt", {})
        elif what == "file":
            chosen, _ = QFileDialog.getOpenFileName(
                window, "A step or analysis someone sent you", "", SENT_FILTER
            )
            if chosen:
                self.open_sent(chosen)

    def _open(self, dialog: QDialog) -> None:
        self.dialog = dialog
        dialog.open()

    def open_tables(self, paths: list[str]) -> None:
        """Open one table, or several that a pattern stands for."""
        path = paths[0] if len(paths) == 1 else pattern_of(paths)
        if path:
            self.open_table(path)
        else:
            QMessageBox.information(
                self.window,
                "Open several tables",
                "Put them in a folder with no other tables in it, and choose them "
                "there: next month's file is then read as well.",
            )

    def open_table(self, path: str) -> None:
        dialog = OpenTable(path, self.window)

        def accepted() -> None:
            self.start_with("readTable", {"path": path, **dialog.settings()})

        dialog.accepted.connect(accepted)
        self._open(dialog)

    def start_with(self, source: str, params: dict[str, Any]) -> None:
        """Start a workflow from a source. Nothing runs until Run is pressed."""
        window = self.window
        if window.workflow.nodes or window.workflow.loops:
            window.new_tab()
        node = window.scene.add_component("source", source)
        node.params.update(params)
        window._shown_node = None
        window._on_workflow_changed()
        window.scene.select(node.id)
        window.tabs.setCurrentWidget(self.pane)
        window._say("Add a step, or press ▶ Run to see the items.")

    def open_example(self, index: int) -> None:
        example = EXAMPLES[index]
        if not self.window._pristine():
            self.window.new_tab()
        self.window.import_script(example.text())
        settings_ = self.window.workflow.settings
        settings_["name"] = example.title
        self.window._on_workflow_changed()
        self.window.scene.select(list(self.window.workflow.nodes)[-1])
        self.window._say(f"{example.about} Press ▶ Run.")

    def open_sent(self, name: str) -> None:
        """Open what someone sent: an analysis, a script, or a step, which
        joins the user's own."""
        window, path = self.window, Path(name)
        try:
            if path.suffix == ".script":
                text = path.read_text(encoding="utf-8")
                workflow_from_script(text)  # raises before a tab is opened for it
                if not window._pristine():
                    window.new_tab()
                window.import_script(text)
            elif path.suffix == ".zip":
                self._unpack(path)
            elif path.suffix in (".py", ".txt", ".md"):
                drawing = path.with_suffix(".tpflow")
                if drawing.is_file():  # an analysis taken out with Export…
                    self.open_analysis(drawing)
                else:
                    self.take_in(path)
            elif path.suffix == ".tpflow":
                self.open_analysis(path)
            else:
                window.open_recent(name)
        except (OSError, UnicodeDecodeError, WorkflowError) as e:
            QMessageBox.warning(window, "Could not open", str(e))

    def _unpack(self, path: Path) -> None:
        """Open an analysis someone sent as a .zip."""
        with zipfile.ZipFile(path) as sent:
            drawings = [n for n in sent.namelist() if n.endswith(".tpflow")]
            if not drawings:
                raise WorkflowError(f"There is no analysis in {path.name}.")
            folder = new_folder(settings.my_analyses_folder(), path.stem)
            if folder.exists():
                raise WorkflowError(
                    f"{folder} is there already. Open the analysis in it, or rename "
                    "the .zip to have both."
                )
            sent.extractall(folder)  # which keeps to the folder, whatever is named
        self.open_analysis(folder / drawings[0])

    def open_analysis(self, path: Path) -> None:
        """Open a drawing, first taking in the steps that came with it."""
        window = self.window
        for file in sorted(path.with_name(f"{path.stem}_steps").glob("*.py")):
            text = own_step(file.read_text(encoding="utf-8"))
            mine = settings.my_steps_folder() / file.name
            if file.name == "__init__.py" or mine.exists():
                continue
            self.take_text(text, file.name)
        window.open_recent(str(path))

    def take_in(self, path: Path) -> None:
        """Copy a step someone sent into the folder of the user's own."""
        self.take_text(path.read_text(encoding="utf-8"), path.name)

    def take_text(self, text: str, called: str = "The text") -> None:
        """Take in a step from its Python code, and say how that went."""
        try:
            name = self.add_code(text, called)
        except NotTaken as e:
            if e.advice:
                QMessageBox.warning(self.window, e.title, f"{e}\n\n{e.advice}")
            elif e.title:
                QMessageBox.information(self.window, e.title, str(e))
            return
        self.window._say(f"{title_of(name)} is now under My steps, on the left.")

    def add_code(self, text: str, called: str, unseen: bool = False) -> str:
        """Put a step among the user's own from its Python code, also when
        there is talk around it, as in an AI assistant's answer. Asks the user
        first, showing the code when it is ``unseen``. Returns the step's name,
        or raises ``NotTaken``."""
        window = self.window
        text = python_in(text)
        step = read_step(text)
        if not step.name:
            raise NotTaken(
                f"{'The code' if unseen else called} does not define a step"
                + (
                    f": {step.not_drawn}. "
                    if "is not Python" in step.not_drawn
                    else ': it has no function with @register_segment("its_name") and '
                    "@segment() above it. "
                )
                + "If it is an "
                "analysis someone made with Export…, it runs on its own: "
                "double-click the file named after it in its folder.",
                "Not a step",
            )
        if step.name in sys.stdlib_module_names:
            raise NotTaken(
                f"A step cannot be called {step.name}: Python has a module of that "
                "name, which its file would hide. Rename it, in its register_segment "
                "line and after def.",
                "Not a name for a step",
            )
        folder = settings.my_steps_folder()
        file = folder / f"{step.name}.py"
        if step.name in self.taken_names() - {p.stem for p in folder.glob("*.py")}:
            raise NotTaken(
                f"talkpipe already has a step called {step.name}. Rename this one: "
                "the name is in its register_segment line and after def.",
                "There is one already",
            )
        works = step.name in window.my_steps  # one that failed can be mended
        if file.exists() and works and file.read_text(encoding="utf-8") != text:
            users = self.users_of(step.name)
            if window.confirm_discard and not self._agreed(
                "You have one of that name",
                f"You already have a step called {title_of(step.name)}"
                + (f", used by {', '.join(users)}" if users else "")
                + ". Replace it with this one?",
                "Replace it",
            ):
                raise NotTaken("The user kept the step of that name they have.")
        if not window._may_load("step", [called], text if unseen else ""):
            raise NotTaken("The user chose not to add the step.")
        before = file.read_bytes() if file.exists() else None
        if not self._write(step.name, text):
            raise NotTaken("The step's file could not be written.")
        window.reload_library()
        module = module_for(str(file))
        if module is not None and module.error:
            error = module.error
            if before is None:  # leave the folder as it was
                file.unlink(missing_ok=True)
            else:
                file.write_bytes(before)
            window.reload_library()
            raise NotTaken(
                f"{title_of(step.name)} could not be loaded: {error}",
                "It does not work yet",
                "Give this message to whoever wrote it, or to your AI assistant, and "
                "open the corrected version here.",
            )
        return step.name

    def _agreed(
        self, title: str, question: str, yes: str, careful: bool = False
    ) -> bool:
        """Ask before going on; ``careful`` makes Enter mean no."""
        box = QMessageBox(self.window)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(title)
        box.setText(question)
        agree = box.addButton(yes, QMessageBox.ButtonRole.AcceptRole)
        no = box.addButton(QMessageBox.StandardButton.Cancel)
        if careful:
            box.setDefaultButton(no)
        box.exec()
        return box.clickedButton() is agree

    # -- running -----------------------------------------------------------

    def run(self, sample: int = 0, start: str = "") -> None:
        """Run the workflow in front: all of it, on ``sample`` items, or from
        the step ``start`` with the rows already before it."""
        window, bench = self.window, self.bench()
        if window.runner.is_running():
            return
        if not window.workflow.nodes:
            window._say("Open some data first, or add a source.")
            return
        window.inspector.commit()
        bench.told = ""
        # a step put back in the steps folder, or changed there, counts now
        window.reload_library(force=False)
        if not self._may_run() or self._needs_model(lambda: self.run(sample, start)):
            return
        answers = window.ask_each_run()
        if answers is None:
            window._say("Not run: a question was cancelled.")
            return
        workflow, folder = window.workflow, window.runner.folder
        script = script_from(workflow, start) if start else None
        script = script or script_to_run(workflow, sample)
        text, stdin = script.text, None
        if window.needs_input() and not start:
            if (folder / f"{GIVEN}.pickle").exists():
                text = f'INPUT FROM composerKept[step="{GIVEN}"]\n{text}'
            else:
                typed = window.input_box.toPlainText()
                # an empty box is no items, not one empty item
                stdin = typed + "\n" if typed.strip() else ""
        for node_id in script.order:
            bench.rows.pop(node_id, None)
        bench.ran = {i: self._written(workflow, i) for i in script.order}
        if not start:
            bench.sampled = bool(sample)
        window.prepare_output()
        window.tabs.setCurrentWidget(
            window.run_panel if window.has_prompt() or stdin == "" else self.pane
        )
        window.runner.run(
            text,
            stdin,
            modules=self.modules_to_run(),
            environment=answers,
        )
        if stdin == "":
            window.tab.printed = True  # the silence is explained here
            window._append_output(
                "The input box is empty, so this workflow received no items. "
                "Type its input under this output, one item per line, and "
                "run again.\n\n"
            )
        self.refresh()

    def _written(self, workflow: Workflow, node_id: str) -> str:
        """Everything that decides what a step passes on, to know when the
        rows kept of it are from before a change: the steps up to it, and the
        files of the user's own among them."""
        if node_id not in workflow.nodes:
            return ""
        files: set[Path] = set()
        for at in workflow.path_to(node_id):
            component = self.window.component_for(workflow.nodes[at])
            if component is not None and component.module:
                own = Path(component.module)
                files |= {own, *files_beside(own)}
        marks = [f"{f}@{f.stat().st_mtime_ns}" for f in sorted(files) if f.is_file()]
        return "\n".join([script_up_to(workflow, node_id), *marks])

    def _is_model_step(self, node: Node) -> bool:
        component = self.window.component_for(node)
        return component is not None and any(
            p.configured_by == TALKPIPE_MODEL_NAME for p in component.params
        )

    def _inside(self, node: Node) -> KeptStep | None:
        """What is in a step of the user's own, with its settings as they are
        on ``node``; None for any other step, and one with no drawing."""
        file = self.window.my_steps.get(node.name)
        if file is None or node.kind != "segment":
            return None
        try:
            step = read_step(file.read_text(encoding="utf-8"), file.parent)
        except (OSError, UnicodeDecodeError):
            return None
        for setting in step.settings:
            if setting.name in node.params:
                inner = step.workflow.nodes[setting.step]
                inner.params[setting.param] = node.params[setting.name]
        return None if step.not_drawn else step

    def model_steps_in(self, node: Node) -> list[Node]:
        """The steps that ask a language model: the step itself, or those
        inside a step of the user's own."""
        if self._is_model_step(node):
            return [node]
        step = self._inside(node)
        inner = step.workflow.nodes.values() if step is not None else ()
        return [found for n in inner for found in self.model_steps_in(n)]

    def model_params(self, node: Node) -> dict[str, str]:
        """What a step calls the parameters that name its language model and
        the model's source, by role (``model``, ``source``): they are the
        ones it marks as filled by the default model settings. A built-in
        step calls them ``model`` and ``source``; a plugin's may not."""
        component = self.window.component_for(node)
        found: dict[str, str] = {}
        for param in component.params if component is not None else ():
            if param.configured_by == TALKPIPE_MODEL_NAME:
                found.setdefault("model", param.name)
            elif param.configured_by == TALKPIPE_SOURCE:
                found.setdefault("source", param.name)
        return found

    def model_steps(self) -> dict[str, dict[str, str]]:
        """The steps that ask a language model, each with what it calls its
        model and source parameters (:meth:`model_params`)."""
        return {
            n.id: self.model_params(n)
            for n in self.window.workflow.nodes.values()
            if self._is_model_step(n)
        }

    def _needs_model(self, then: Callable[[], None]) -> bool:
        """Ask which model to use, when a step has none set and the settings
        give none either; ``then`` goes on once there is one."""
        window, config = self.window, get_config()
        lacking = []
        steps = self.model_steps()
        for node_id, named in steps.items():
            node = window.workflow.nodes[node_id]
            component = window.component_for(node)
            for role, key in (
                ("model", TALKPIPE_MODEL_NAME),
                ("source", TALKPIPE_SOURCE),
            ):
                name = named.get(role, role)
                param = component.param(name) if component is not None else None
                # a step with a default of its own runs without being asked
                own = bool(param is not None and param.configured_default)
                if not node.params.get(name) and not config.get(key) and not own:
                    lacking.append(node)
                    break
        if not lacking:
            return False
        dialog = ChooseModel(title_of(lacking[0].name), window)

        def accepted() -> None:
            model, source = dialog.chosen()
            if dialog.always.isChecked():
                try:
                    save_to_file(TALKPIPE_MODEL_NAME, model)
                    save_to_file(TALKPIPE_SOURCE, source)
                except (OSError, ValueError) as e:
                    window._say(f"The setting could not be saved: {e}")
            for node in lacking:
                named = steps[node.id]
                node.params[named.get("model", "model")] = model
                node.params[named.get("source", "source")] = source
            window._shown_node = None
            window._on_workflow_changed()
            then()

        dialog.accepted.connect(accepted)
        self._open(dialog)
        return True

    def _may_run(self) -> bool:
        """What cannot work is not started, and says why; what looks wrong
        may be run anyway."""
        window = self.window
        wrong = {
            node_id: item
            for node_id, item in window.scene.items_by_id.items()
            if item.missing
            or window.component_for(item.node) is None
            or bad_choices(item.node, window.component_for(item.node))
        }
        if wrong:
            first = next(iter(wrong))
            window.scene.select(first)
            window.tabs.setCurrentWidget(window.problems)
            window._say(
                f"Not run: {title_of(wrong[first].node.name)} is not ready yet. "
                "The Problems tab says what it needs."
            )
            return False
        doubts = [
            f"{title_of(item.node.name, item.node.kind)}: {message}"
            for node_id, item in window.scene.items_by_id.items()
            for message in window.issues_for(node_id)
        ]
        if not doubts or not window.confirm_discard:
            return True
        box = QMessageBox(window)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("This may not work")
        box.setText("\n\n".join(doubts[:4]))
        anyway = box.addButton("Run anyway", QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        return box.clickedButton() is anyway

    def modules_to_run(self) -> list[str]:
        """The module files a run needs: of the user's own steps, the ones
        that are used."""
        used = {n.name for n in self.window.workflow.nodes.values()}
        mine = {str(p): name for name, p in self.window.my_steps.items()}
        folder = settings.my_steps_folder()
        wanted = [
            path
            for path in self.window.all_modules()
            if Path(path).parent != folder or mine.get(path) in used
        ]
        # a step that another one uses is loaded by that one
        inside = {
            str(f)
            for path in wanted
            for f in files_beside(Path(path))
            if str(f) != path
        }
        return [path for path in wanted if path not in inside]

    def cannot_start(self, node_id: str) -> str:
        """Why a run cannot start at a step; empty when it can."""
        workflow = self.window.workflow
        if node_id not in workflow.nodes:
            return "Select a step first."
        why = can_run_from(workflow, node_id)
        if why:
            return why
        before = self.bench().rows.get(workflow.feeder_of(node_id) or "")
        if before is None or before.failed or before.stale:
            return "The steps before it have not run as they are now."
        if before.partial:
            return "The steps before it were stopped before the end."
        return before.not_kept

    def run_from_selected(self) -> None:
        node = self.window.scene.selected_node()
        why = self.cannot_start(node.id) if node else "Select a step first."
        if why or node is None:
            self.window._say(f"Cannot run from here: {why} Press Run instead.")
            return
        self.run(start=node.id)

    def _on_watched(self, tab: Tab, step: str, report: dict[str, Any]) -> None:
        if tab not in self._benches:
            return  # closed
        rows = self.bench(tab).rows
        if step not in rows:
            written = self.bench(tab).ran.get(step, "")
            rows[step] = StepItems(tab.runner.folder / f"{step}.jsonl", written)
        rows[step].take(report)
        if tab is self.window.tab:
            self.refresh()

    def finished(self, tab: Tab, code: int) -> None:
        """A run ended: show where it stopped, or what came out."""
        if tab is not self.window.tab:
            return
        window, bench = self.window, self.bench(tab)
        failed = next((i for i, r in bench.rows.items() if r.failed), None)
        if failed is not None:
            window.scene.select(failed)
            window.tabs.setCurrentWidget(self.pane)
            self.pane.show_view("After")
        elif code != 0:
            window.tabs.setCurrentWidget(window.run_panel)
        elif window.scene.selected_node() is None and bench.rows:
            chains = window.workflow.chains()
            end = chains[0][-1].id if chains else ""
            window.scene.select(end if end in bench.rows else list(bench.rows)[-1])
        window.refresh()

    def was_stopped(self, tab: Tab) -> None:
        """The user stopped a run: what came out may not be all."""
        bench = self.bench(tab)
        for node_id in bench.ran:
            if node_id in bench.rows:
                bench.rows[node_id].partial = True
        if tab is self.window.tab:
            self.refresh()

    def answered(self, node_id: str) -> bool:
        """The step passed something on in the last run, as it is now: what it
        relies on is there."""
        rows = self.bench().rows.get(node_id)
        return rows is not None and bool(rows.count) and not (rows.failed or rows.stale)

    # -- the rows on show --------------------------------------------------

    def refresh(self) -> None:
        """Bring the cards, the rows and the line above the canvas in step
        with the workflow in front."""
        window, bench = self.window, self.bench()
        workflow = window.workflow
        # a step that is gone takes its items along: a new one may get its id
        for gone in bench.rows.keys() - workflow.nodes.keys() - {GIVEN}:
            del bench.rows[gone]
        for node_id, item in window.scene.items_by_id.items():
            rows = bench.rows.get(node_id)
            if rows is not None:
                rows.stale = rows.step != self._written(workflow, node_id)
            item.set_rows(
                ""
                if rows is None
                else "stopped"
                if rows.failed
                else f"{how_many(rows.count)}, then stopped"
                if rows.partial
                else how_many(rows.count),
                rows is not None and rows.stale,
                item.node.name in window.my_steps,
            )
        window.view.show_cover(
            not (workflow.nodes or workflow.loops or bench.blank or window.path)
        )
        window.run_from_action.setEnabled(
            (node := window.scene.selected_node()) is not None
            and not window.tab.mode
            and not self.cannot_start(node.id)
        )
        busy = bool(workflow.nodes)
        window.keep_action.setEnabled(busy)
        window.use_action.setEnabled(busy)
        self.show_rows()
        self._show_banner()

    def _rows_before(self, node: Node) -> StepItems | None:
        bench, workflow = self.bench(), self.window.workflow
        feeder = workflow.feeder_of(node.id)
        return bench.rows.get(feeder or GIVEN)

    def answer_shown(self, node: Node) -> str:
        """For a comparison with known answers: which model step was given
        them, so that the score says nothing. Empty when none was."""
        known = str(node.params.get("known") or "")
        if node.name != "compareAnswers" or not known:
            return ""
        workflow, rows = self.window.workflow, self.bench().rows
        before = workflow.feeder_of(node.id)
        while before in workflow.nodes:
            step = workflow.nodes[before]
            before = workflow.feeder_of(step.id)
            component = self.window.component_for(step)
            if (
                step.kind != "segment"
                or component is None
                or component.param("model") is None
                or component.param("field") is None
            ):
                continue
            came_in = rows.get(before or GIVEN)
            if came_in is not None and known not in came_in.columns:
                continue  # it was added later
            field = str(step.params.get("field") or "_")
            if field in ("_", known):
                what = "the whole item" if field == "_" else f"'{known}'"
                return (
                    f"{title_of(step.name)} was given {what}, so it could see the "
                    f"known answer in '{known}', and this score may say nothing. Set "
                    "its 'field' to the text it is to judge."
                )
        return ""

    def show_rows(self) -> None:
        node, bench = self.window.scene.selected_node(), self.bench()
        workflow = self.window.workflow
        if node is None or isinstance(node, Loop):
            self.pane.show_step("", None, None)
            return
        self.pane.reads_table = node.name == "readTable"
        self.pane.running = self.window.runner.is_running()
        self.pane.own_step = node.name in self.window.my_steps
        self.pane.reads = str(node.params.get("field") or "")
        self.pane.blank_means = {
            "classify": "There the model said that none of your labels fits. Say in "
            "'instructions' what each label means.",
            "findInText": "There the model found nothing. Try to ask for it in the "
            "words the text uses.",
        }.get(node.name, "")
        self.pane.caution = self.answer_shown(node)
        self.pane.show_step(
            title_of(node.name, node.kind),
            self._rows_before(node),
            bench.rows.get(node.id),
            self.cannot_start(node.id),
            f"tried on {A_FEW} items picked at random" if bench.sampled else "",
            [] if workflow.outputs_of(node.id) else self._said_before(node),
        )

    def _said_before(self, node: Node) -> list[str]:
        """What the steps before the last one left out: it is missing in the
        result, and was said at the step only."""
        workflow, rows = self.window.workflow, self.bench().rows
        said: list[str] = []
        at = workflow.feeder_of(node.id)
        while at:
            seen, step = rows.get(at), workflow.nodes[at]
            if seen is not None and not seen.stale:
                named = title_of(step.name, step.kind)
                own = step.name in self.window.my_steps
                warned = seen.warned if own else no_conditions(seen.warned)
                said[:0] = [f"{named}: {w.rstrip('.')}." for w in warned]
            at = workflow.feeder_of(at)
        return said

    def columns_before(self, node_id: str) -> list[str]:
        """The columns of the rows a step is given: the nearest rows seen
        before it, and what the steps in between add."""
        workflow, bench = self.window.workflow, self.bench()
        added: list[str] = []
        at = workflow.feeder_of(node_id)
        while at and ((seen := bench.rows.get(at)) is None or seen.stale):
            node = workflow.nodes[at]
            if node.name == "readTable":
                # not run since it was changed: the file says what it has
                with contextlib.suppress(OSError, ValueError, ImportError, TypeError):
                    there = result_columns(read_table(**node.params))
                    return list(dict.fromkeys([*there, *added]))
            if node.name == "summarizeBy":  # it makes new items
                by, value, stats = (
                    str(node.params.get(k) or "") for k in ("by", "value", "stats")
                )
                into = summary_fields(value, stats or "count,mean,min,max")
                made = [*names_in(by), *into.values()]
                return list(dict.fromkeys([*made, *added]))
            if node.name == "lookUp":
                with contextlib.suppress(OSError, ValueError, ImportError, TypeError):
                    head = node.params.get("header_row") or 1
                    second = result_columns(read_table(node.params["path"], head))
                    added[:0] = names_in(str(node.params.get("add") or "")) or second
            component = self.window.component_for(node)
            param = component.param("set_as") if component is not None else None
            usual = param.default.strip("'\"") if param is not None else ""
            set_as = node.params.get("set_as") or usual
            if set_as and set_as != "None":
                added.insert(0, str(set_as))
            at = workflow.feeder_of(at)
        rows = bench.rows.get(at or GIVEN)
        return list(dict.fromkeys([*(rows.columns if rows else []), *added]))

    def leave_out_units(self) -> None:
        """Leave out the line under the column names where the table is read."""
        window = self.window
        head = window.workflow.chains()[0][0]
        head.params["skip"] = int(head.params.get("skip") or 0) + 1
        window._shown_node = None
        window._on_workflow_changed()
        window._say("The line under the column names is left out now. Press ▶ Run.")

    def read_as_numbers(self, column: str) -> None:
        """Add the step that reads a column as numbers, where the rows on
        show are; or add the column to the one already there."""
        window = self.window
        node = window.scene.selected_node()
        if node is None:
            return
        workflow = window.workflow
        after: str | None = node.id
        if self.pane.view == "Before":
            after = workflow.upstream_of(node.id)
        following = workflow.downstream_of(after) if after else node.id
        for near in (after, following):
            there = workflow.nodes.get(near or "")
            if there is not None and there.name == "asNumbers":
                named = f"{there.params.get('fields', '')},{column}".strip(",")
                there.params["fields"] = named
                window._shown_node = None
                window._on_workflow_changed()
                window.scene.select(there.id)
                return
        added = window.scene.add_component(
            "segment", "asNumbers", after=after, before=None if after else node.id
        )
        added.params["fields"] = column
        window._shown_node = None
        window._on_workflow_changed()
        window.scene.select(added.id)
        how = "Press ▶ Run."
        if not self.cannot_start(added.id):
            how = "Run from this step (F8) uses the items you already have."
        window._say(f"Added a step that reads it as numbers. {how}")

    def repair(self, how: str, field: str) -> None:
        """Mend what a step stopped at or warned about, where it happens."""
        window = self.window
        node = window.scene.selected_node()
        if node is None:
            return
        comma = how in ("decimal", "thousands")
        if how == "blank" or (comma and node.name == "asNumbers"):
            node.params["comma" if comma else "otherwise"] = how
            window._shown_node = None
            window._on_workflow_changed()
            window._say("Set. Press ▶ Run.")
            return
        name = "sameSpelling" if how == "spelling" else "asNumbers"
        added = window.scene.add_component("segment", name, before=node.id)
        added.params["fields"] = field
        if comma:
            added.params["comma"] = how
        window._shown_node = None
        window._on_workflow_changed()
        window.scene.select(added.id)
        window._say(
            f"Added {title_of(name)} before {title_of(node.name)}. Press ▶ Run."
        )

    # -- steps of the user's own -------------------------------------------

    def taken_names(self) -> set[str]:
        """The names a new step cannot have."""
        folder = settings.my_steps_folder()
        return {name for _, name in self.window.library} | {
            p.stem for p in folder.glob("*.py")
        }

    def status_of(self, name: str) -> str:
        """What there is to know of a step of the user's own."""
        file = self.window.my_steps.get(name)
        if file is None:
            return ""
        try:
            step = read_step(file.read_text(encoding="utf-8"), file.parent)
        except (OSError, UnicodeDecodeError):
            return ""
        if step.not_drawn:
            return f"Changed in code: {step.not_drawn}."
        return "Double-click it on the canvas to look inside."

    def chosen_steps(self) -> list[str]:
        """The steps selected, or the whole line when it is none or one."""
        workflow = self.window.workflow
        chosen = [
            i
            for i in self.window.scene.selected_ids()
            if i in workflow.nodes and workflow.nodes[i].kind != "source"
        ]
        return chosen if len(chosen) > 1 else whole_line(workflow)

    def keep(self, only: list[str] | None = None) -> None:
        """Keep the chosen steps as one step of the user's own."""
        window = self.window
        window.inspector.commit()
        try:
            line = steps_to_keep(window.workflow, only or self.chosen_steps())
        except CannotKeep as e:
            QMessageBox.information(window, "Keep as a step", str(e))
            return
        # a step that asks a model works elsewhere too: it names the model
        line_ = with_models(line, self.model_steps())
        before = self._rows_before(line[0])
        samples = [r for r in (before.rows[:3] if before else []) if "value" not in r]

        # a step that adds a column to a table's rows passes on such rows
        feeder = window.workflow.feeder_of(line[0].id)
        ends = [window.emits_of(i) or "" for i in (line[-1].id, feeder) if i]
        rows_out = ends[0].startswith("dict[") or (
            ends[0].startswith("an item {") and ends[-1].startswith("dict[")
        )
        gives = "dict[str, Any]" if rows_out else "Any"

        def write(name: str, about: str, chosen: list[Setting], examples: bool) -> str:
            rows = samples if examples else []
            return write_step(name, about, line_, chosen, rows, gives)

        dialog = KeepDialog(
            line,
            settings_offered(line_),
            write,
            self.taken_names(),
            samples,
            str(settings.my_steps_folder()),
            window,
            window.my_steps,
        )
        dialog.accepted.connect(lambda: self._kept(dialog, line))
        self._open(dialog)

    def _kept(self, dialog: KeepDialog, line: list[Node]) -> None:
        window, name = self.window, dialog.step_name()
        if not self._write(name, dialog.text):
            return
        window.reload_library()
        if dialog.replace_them.isChecked():
            self._fold(line, name)
        self.bench().told = name
        self._show_banner()

    def _write(self, name: str, text: str) -> bool:
        folder = settings.my_steps_folder()
        try:
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"{name}.py").write_text(text, encoding="utf-8")
        except OSError as e:
            QMessageBox.warning(
                self.window, "Could not save", f"{name}.py: {e.strerror or e}"
            )
            return False
        return True

    def _fold(self, line: list[Node], name: str) -> None:
        """Put the one step in place of the steps it was made from."""
        window = self.window
        workflow = window.workflow
        before = workflow.inputs_of(line[0].id)
        after = workflow.outputs_of(line[-1].id)
        # what came out of the last of them is what comes out of the one step
        kept = [self.bench().rows.pop(n.id, None) for n in line]
        rows = kept[-1]
        one = workflow.add(name, "segment", line[0].x, line[0].y)
        for node in line:
            workflow.remove(node.id)
        for end in before:
            workflow.connect(end, one.id)
        for start in after:
            workflow.connect(one.id, start)
        if rows is not None and not rows.stale:
            rows.step = self._written(workflow, one.id)
            # and what each of them had to say
            rows.warned = [w for r in kept if r is not None for w in r.warned]
            self.bench().rows[one.id] = rows
        workflow.tidy()
        window.scene.rebuild()
        window.scene.select(one.id)
        window._on_workflow_changed()

    def open_step(self, node_id: str) -> None:
        """Look inside a step of the user's own, in a tab with the rows it is
        given here."""
        node = self.window.workflow.nodes.get(node_id)
        if node is not None:
            self.look_inside(node.name, self._rows_before(node))

    def look_inside(self, name: str, before: StepItems | None = None) -> None:
        """Look inside a step of the user's own; ``before``: rows to try it on."""
        window = self.window
        file = window.my_steps.get(name)
        if file is None:
            return
        text = file.read_text(encoding="utf-8")
        for tab in window.tabs_open():
            if tab in self._benches and self._benches[tab].file == file:
                if tab.dirty or self._benches[tab].text == text:
                    window.show_tab(tab)
                    return
                here = window.tab
                window.close_tab(tab)  # changed outside: opened anew
                window.show_tab(here)
                break
        step = read_step(text, file.parent)
        if step.not_drawn:
            self._show_code(file, step.not_drawn)
            return
        window.new_tab(step.workflow)
        bench = self.bench()
        bench.kept, bench.file, bench.text = step, file, text
        self._give_rows(before, step.examples)
        window.workflow.settings["name"] = f"Inside: {title_of(step.name)}"
        window.tab._snapshot = window._saved_text()
        window._forget_history()
        window.dirty = False
        window._update_title()
        window.tab.fit_pending = True
        window.fit_opened()
        window.refresh()

    def _give_rows(self, before: StepItems | None, examples: list[Any]) -> None:
        """Put the rows a kept step is tried on where a run finds them."""
        folder = self.window.runner.folder
        items = folder / f"{GIVEN}.pickle"
        given = folder / f"{GIVEN}.jsonl"
        there = before.file.with_suffix(".pickle") if before is not None else None
        if before is not None and there is not None and there.exists():
            shutil.copy(there, items)
            shutil.copy(before.file, given)
            count = before.count
        elif examples:
            with open(items, "wb") as f:
                for row in examples:
                    pickle.dump(row, f)
            given.write_text(
                "".join(json.dumps(shown_row(row)) + "\n" for row in examples),
                encoding="utf-8",
            )
            count = len(examples)
        else:
            return
        self.bench().rows[GIVEN] = StepItems(given, count=count)

    def _show_code(self, file: Path, why: str) -> None:
        window = self.window
        dialog = QDialog(window)
        dialog.setWindowTitle(f"{title_of(file.stem)}: changed in code")
        about = QLabel(
            f"This step has been changed in code ({why}), so there is no drawing of "
            "it. It works as before; change it in its file."
        )
        about.setWordWrap(True)
        code = QPlainTextEdit(file.read_text(encoding="utf-8"))
        code.setReadOnly(True)
        code.setFont(window.script_view.font())
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        edit = buttons.addButton(
            "Open the file", QDialogButtonBox.ButtonRole.ActionRole
        )
        edit.clicked.connect(lambda: window.edit_modules([str(file)]))
        buttons.rejected.connect(dialog.reject)
        layout = QVBoxLayout(dialog)
        for widget in (about, code, buttons):
            layout.addWidget(widget)
        dialog.resize(720, 520)
        self._open(dialog)

    def _step_now(self) -> tuple[list[Node], list[Setting]]:
        """The kept step open in front, as it is drawn now."""
        window, bench = self.window, self.bench()
        workflow = window.workflow
        if len(workflow.chains()) != 1 or workflow.loops:
            raise CannotKeep("The steps must be one line, with none left loose.")
        line = steps_to_keep(workflow, workflow.nodes)
        kept = bench.kept or KeptStep("")
        there = {n.id: n for n in line}
        own = [
            replace(s, value=there[s.step].params[s.param])
            for s in kept.settings
            if s.step in there and there[s.step].params.get(s.param) is not None
        ]
        return line, own

    def users_of(self, name: str) -> list[str]:
        """The analyses opened here that use a step, by name."""
        saved = uses_of(name, settings.recent_files())
        open_now = [
            t
            for t in self.window.tabs_open()
            if any(n.name == name for n in t.scene.workflow.nodes.values())
        ]
        paths = {t.path for t in open_now}
        steps = [
            title_of(own)
            for own, file in self.window.my_steps.items()
            if own != name and name in {f.stem for f in files_beside(file)}
        ]
        return (
            steps
            + [t.name for t in open_now]
            + [p.name for p in saved if p not in paths]
        )

    def delete_step(self, name: str) -> None:
        """Delete a step of the user's own, once they know what relies on it."""
        window = self.window
        file = window.my_steps.get(name)
        if file is None:
            return
        gone = [own for own, at in window.my_steps.items() if at == file]
        what = " and ".join(title_of(own) for own in gone)
        users = list(dict.fromkeys(u for own in gone for u in self.all_users_of(own)))
        known = (
            f"These use it and will stop working: {', '.join(users)}.\n\n"
            if users
            else ""
        )
        if window.confirm_discard and not self._agreed(
            f"Delete {what}",
            f"Delete {what} ({', '.join(gone)}) from My steps?\n\n{known}"
            "Any script, workflow or program that uses it stops working, also "
            "ones the composer does not know of: code exported before loads the step "
            "from your steps folder. Only an exported folder has its own copy and "
            f"goes on working.\n\n{file.name} goes to the trash; "
            "put it back in your steps folder to have the step again.",
            "Delete it",
            careful=True,
        ):
            return
        where = "Its file is in the trash."
        if not bool(QFile.moveToTrash(str(file))):  # a drive without a trash
            if window.confirm_discard and not self._agreed(
                f"Delete {what}",
                f"{file} cannot be moved to the trash. Delete it for good?",
                "Delete it for good",
                careful=True,
            ):
                return
            try:
                file.unlink()
            except OSError as e:
                QMessageBox.warning(
                    window, "Could not delete", f"{file}: {e.strerror or e}"
                )
                return
            where = f"{file} is gone for good."
        here = window.tab
        for tab in window.tabs_open():
            bench = self._benches.get(tab)
            if bench is not None and bench.told in gone:
                bench.told = ""
            if bench is not None and bench.file == file and not tab.dirty:
                window.close_tab(tab)
        if here in window.tabs_open():
            window.show_tab(here)
        window.reload_library()
        self._show_banner()
        window._say(f"Deleted {what}. {where}")

    def all_users_of(self, name: str) -> list[str]:
        """:meth:`users_of`, and what uses the steps among those."""
        found = self.users_of(name)
        for own, file in self.window.my_steps.items():
            if own != name and name in {f.stem for f in files_beside(file)}:
                found += self.users_of(own)
        return found

    def save_step(self) -> bool:
        """Save the kept step open in front, under its name or a new one."""
        window, bench = self.window, self.bench()
        if bench.kept is None or bench.file is None:
            return False
        window.inspector.commit()
        kept, name = bench.kept, bench.kept.name
        try:
            line, own = self._step_now()
            text = write_step(
                name, kept.about, line, own, (), kept.gives, into=bench.text
            )
        except CannotKeep as e:
            QMessageBox.information(window, "Save the step", str(e))
            return False
        with contextlib.suppress(OSError, UnicodeDecodeError):
            if bench.file.read_text(encoding="utf-8") != bench.text:
                QMessageBox.warning(
                    window,
                    "The file has changed",
                    f"{bench.file.name} was changed outside the composer while it was "
                    "open here, so it was not saved: that would undo the change. "
                    "Close this tab and open the step again, or use Keep as a Step… "
                    "to save these steps under another name.",
                )
                return False
        failed = next((r.failed for r in bench.rows.values() if r.failed), "")
        if (
            failed
            and window.confirm_discard
            and not self._agreed(
                f"Save {title_of(name)}",
                f"It stopped when it was last run: {failed}\n\nSave it anyway?",
                "Save it anyway",
            )
        ):
            return False
        users = self.users_of(name)
        if users and window.confirm_discard:
            box = QMessageBox(window)
            box.setWindowTitle(f"Save {title_of(name)}")
            box.setText(
                f"Analyses opened here that use it: {', '.join(users)}.\n\n"
                "Updating it changes what they do, and what scripts and functions you "
                "exported do. Exported folders have their own copy: export them again. "
                "Saved as a new step, all stay as they are."
            )
            update = box.addButton("Update it", QMessageBox.ButtonRole.AcceptRole)
            new = box.addButton(
                "Save as a new step…", QMessageBox.ButtonRole.ActionRole
            )
            box.addButton(QMessageBox.StandardButton.Cancel)
            box.exec()
            if box.clickedButton() is new:
                self.keep(list(window.workflow.nodes))
                return False
            if box.clickedButton() is not update:
                return False
        if not self._write(name, text):
            return False
        bench.kept, bench.text = read_step(text, bench.file.parent), text
        self._renumber(bench.kept, line)
        window.dirty = False
        window._update_title()
        window.reload_library()
        window._say(f"Saved {title_of(name)}.")
        return True

    def describe_step(self) -> None:
        """Change what the kept step open in front says of itself, and which of
        its settings can be changed."""
        window, bench = self.window, self.bench()
        kept = bench.kept
        if kept is None:
            return
        window.inspector.commit()
        try:
            line, own = self._step_now()
        except CannotKeep as e:
            QMessageBox.information(window, "Describe the step", str(e))
            return
        known = {(s.step, s.param): s for s in own}
        offered = [known.pop((s.step, s.param), s) for s in settings_offered(line)]
        offered = [*known.values(), *offered]

        def write(name: str, about: str, chosen: list[Setting], _: bool) -> str:
            return write_step(
                kept.name, about, line, chosen, (), kept.gives, into=bench.text
            )

        dialog = KeepDialog(
            line,
            offered,
            write,
            (),
            folder=str(settings.my_steps_folder()),
            parent=window,
            ticked=[s.name for s in own],
        )
        dialog.describe(kept)

        def accepted() -> None:
            was = kept.about, kept.settings
            kept.about, kept.settings = dialog.about.text(), dialog.settings.chosen()
            if not self.save_step():
                kept.about, kept.settings = was

        dialog.accepted.connect(accepted)
        self._open(dialog)

    @staticmethod
    def _renumber(step: KeptStep, line: list[Node]) -> None:
        """Settings name the steps of the drawing on the canvas, not of the
        one just read from the file."""
        ids = dict(zip(step.workflow.nodes, (n.id for n in line), strict=True))
        step.settings = [replace(s, step=ids[s.step]) for s in step.settings]

    # -- the line above the canvas -----------------------------------------

    def mark(self) -> str:
        """What tells whether the steps, or what is in them, have changed."""
        mine = set(self.window.my_steps.values())
        own = [Path(m) for m in self.modules_to_run() if Path(m) in mine]
        return mark_of(self.window.workflow, own)

    def _show_banner(self) -> None:
        window, bench = self.window, self.bench()
        if bench.kept is not None and bench.file is not None:
            name = title_of(bench.kept.name)
            rows = bench.rows.get(GIVEN)
            on = (
                f"Run tries it on {how_many(rows.count)}."
                if rows is not None
                else "Type items to try it on under Output."
            )
            different = ", ".join(
                f"<b>{html.escape(s.name)}</b> ({title_of(n.name)}: {s.param})"
                for s in one_each_name(bench.kept.settings)
                if (n := window.workflow.nodes.get(s.step)) is not None
            )
            if different:
                on += (
                    f" Each use can set {different}; what you set here is what it is "
                    "otherwise."
                )
            self.banner.say(
                f"You are inside <b>{name}</b>, a step of your own. {on}",
                ("Save the step", self.save_step),
                ("Description and settings…", self.describe_step),
            )
            return
        if bench.told:
            self._say_kept(bench)
            return
        steps = [
            n for n in window.workflow.nodes.values() if n.kind in ("source", "segment")
        ]
        ids = [n.id for n in steps]
        done = [bench.rows[i] for i in ids if i in bench.rows]
        fresh = len(done) == len(ids) and not any(
            r.stale or r.failed or r.partial for r in done
        )
        exported = window.workflow.settings.get("export") or {}
        last = bench.rows.get(window.workflow.chains()[0][-1].id) if ids else None
        same = exported.get("mark") == self.mark()
        if (
            len(ids) < 2  # data that is only opened is no analysis yet
            or not fresh
            or (last is not None and not last.count)
            or window.tab.mode
            or tuple(ids) == bench.declined
            or same
            or not settings.suggest_export()
        ):
            self.banner.say("")
            return

        def decline() -> None:
            bench.declined = tuple(ids)
            self._show_banner()

        def save_table() -> None:
            window.scene.select(window.workflow.chains()[0][-1].id)
            self.pane.buttons["After"].click()
            self.pane.save.click()

        def stop() -> None:
            settings.set_suggest_export(False)
            self._show_banner()
            window._say("Edit ▸ Settings ▸ Composer brings the suggestion back.")

        if exported:
            self.banner.say(
                f"The folder you exported, <b>{html.escape(str(exported.get('name')))}"
                "</b>, does not have your last changes yet.",
                ("Export again…", window.use_dialog),
                ("Not now", decline),
                stop=stop,
            )
            return
        mine = whole_line(window.workflow)
        keep = (
            len(mine) > 1
            and len(window.workflow.chains()) == 1
            and all(window.workflow.nodes[i].kind == "segment" for i in mine)
        )
        self.banner.say(
            "Working as you want? <b>Export the workflow</b> as code for your own "
            "application."
            + (
                f" Or keep these {len(mine)} steps as one, to use again."
                if keep
                else ""
            ),
            ("Export…", window.show_export),
            *([("Save the table…", save_table)] if last is not None else []),
            *([("Keep as a step…", lambda: self.keep(mine))] if keep else []),
            ("Not now", decline),
            stop=stop,
        )

    def exported(self) -> None:
        """The workflow was taken along: do not suggest it again. A folder
        that was exported is still compared with what is here."""
        if self.window.workflow.settings.get("export"):
            self._show_banner()
            return
        self.bench().declined = tuple(
            n.id
            for n in self.window.workflow.nodes.values()
            if n.kind in ("source", "segment")
        )
        self._show_banner()

    def _say_kept(self, bench: Bench) -> None:
        """A step was kept: where it is, here and for a program."""
        name = bench.told
        code = f"from {name} import {name}\n\nresult = list({name}()(items))\n"

        def read() -> None:
            bench.told = ""
            self._show_banner()

        def copy() -> None:
            QApplication.clipboard().setText(code)
            self.window._say(f"Copied. Keep {name}.py beside your program.")

        self.banner.say(
            f"Kept. <b>{html.escape(title_of(name))}</b> is under My steps on the left, "
            f"for every analysis from now on. It is also a file, <b>{name}.py</b>, that "
            "your own code can import.",
            ("Copy the import", copy),
            (
                "Open its folder",
                lambda: QDesktopServices.openUrl(
                    QUrl.fromLocalFile(str(settings.my_steps_folder()))
                ),
            ),
            ("OK", read),
        )

    # -- a step's menu -----------------------------------------------------

    def step_menu(self, node_id: str, where: QPoint) -> None:
        self.menu = self.menu_for(node_id)
        self.menu.popup(where)

    def menu_for(self, node_id: str) -> QMenu:
        window = self.window
        menu = QMenu(window)
        node = window.workflow.nodes.get(node_id)
        if node is None:
            menu.addAction(window.delete_action)
            return menu
        if node.name in window.my_steps:
            menu.addAction("Look inside", partial(self.open_step, node_id))
        menu.addAction(window.run_from_action)
        if node.kind == "segment" and window.scene.selected_ids() == [node_id]:
            menu.addAction("Keep This Step…", partial(self.keep, [node_id]))
        menu.addAction(window.keep_action)
        others = self.alternatives(node)
        if others:
            instead = menu.addMenu("Replace with")
            for component in others:
                instead.addAction(
                    title_of(component.name, component.kind),
                    partial(self.replace_step, node_id, component.name),
                )
        menu.addSeparator()
        menu.addActions([window.test_step_action, window.delete_action])
        return menu

    def alternatives(self, node: Node) -> list[Component]:
        """Steps that do the same kind of thing and could stand in its place:
        the user's own first."""
        window = self.window
        here = window.component_for(node)
        if here is None or node.kind not in ("source", "segment"):
            return []

        def group(component: Component) -> str:
            return purposes.group_of(component, component.name in window.my_steps)

        feeder = window.workflow.feeder_of(node.id)
        fits = window.fits_after_node(feeder) if feeder else None
        found = []
        for component in window.library.values():
            if component.kind != node.kind or component.name == node.name:
                continue
            if group(component) not in (group(here), purposes.MINE):
                continue
            fit = fits.get(component.name) if fits else None
            if fit is None or fit.status != "no":
                found.append(component)
        found.sort(
            key=lambda c: (c.name not in window.my_steps, purposes.order_of(c), c.name)
        )
        return found[:20]

    def replace_step(self, node_id: str, name: str) -> None:
        """Put another step in a step's place. Settings both have stay."""
        window = self.window
        node = window.workflow.nodes[node_id]
        component = window.library.get((node.kind, name))
        if component is None:
            return
        node.name = name
        node.params = {
            k: v for k, v in node.params.items() if component.param(k) is not None
        }
        window._shown_node = None
        window.scene.rebuild()
        window.scene.select(node_id)
        window._on_workflow_changed()

    # -- working with an assistant -----------------------------------------

    def request_step(self, wanted: str = "") -> None:
        """Put together what an AI assistant needs to know to write a step."""
        window = self.window
        dialog = QDialog(window)
        dialog.setWindowTitle("Ask your AI assistant for a step")
        about = QLabel("<b>1.</b> Copy this and paste it into the assistant you use.")
        about.setWordWrap(True)
        want = QLineEdit(wanted)
        want.setPlaceholderText("What should the step do?")
        node = window.scene.selected_node()
        rows = self.bench().rows.get(node.id) if node is not None else None
        examples = QCheckBox("Include three of your items (they leave this computer)")
        examples.setEnabled(rows is not None and bool(rows.rows))
        text = QPlainTextEdit()

        def fill() -> None:
            shown = rows.rows[:3] if rows is not None and examples.isChecked() else []
            text.setPlainText(
                request_text(want.text(), rows.columns if rows else [], shown)
            )

        want.textChanged.connect(lambda _: fill())
        examples.toggled.connect(lambda _: fill())
        fill()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        copy = QPushButton("Copy")

        def copied() -> None:
            QApplication.clipboard().setText(text.toPlainText())
            window._say("Copied. Paste it to your assistant.")

        copy.clicked.connect(copied)
        buttons.rejected.connect(dialog.reject)
        then = QLabel(
            "<b>2.</b> Paste its whole answer here. The step joins <b>My steps</b>."
        )
        answer = QPlainTextEdit()
        answer.setPlaceholderText("The answer, with or without the talk around it")
        take = QPushButton("Add the step")
        take.setEnabled(False)
        answer.textChanged.connect(
            lambda: take.setEnabled(bool(answer.toPlainText().strip()))
        )

        def taken() -> None:
            before = set(window.my_steps)
            self.take_text(answer.toPlainText(), "The answer")
            if set(window.my_steps) - before:
                dialog.accept()

        take.clicked.connect(taken)
        asking = QHBoxLayout()
        asking.addWidget(examples, 1)
        asking.addWidget(copy)
        for name, ask in window.composer.assistants:
            send = QPushButton(f"Send to {name}")

            def sent(_checked: bool = False, ask: Callable[[str], Any] = ask) -> None:
                request = text.toPlainText()
                dialog.accept()
                ask(request)

            send.clicked.connect(sent)
            asking.addWidget(send)
        layout = QVBoxLayout(dialog)
        layout.addWidget(about)
        layout.addWidget(want)
        layout.addWidget(text, 2)
        layout.addLayout(asking)
        layout.addWidget(then)
        layout.addWidget(answer, 1)
        layout.addWidget(take, 0, Qt.AlignmentFlag.AlignRight)
        layout.addWidget(buttons)
        dialog.resize(680, 620)
        self._open(dialog)

    # -- what a new step reads ---------------------------------------------

    def sensible(self, node: Node, suggested: dict[str, Any]) -> dict[str, Any]:
        """Suggested settings without the one that quietly goes wrong: the
        whole row of a table glued into one text."""
        component = self.window.component_for(node)
        param = component.param("set_as") if component is not None else None
        if (
            param is not None
            and param.default not in ("", "None")
            and "set_as" not in node.params
            # the column it would write is there already
            and param.default in self.columns_before(node.id)
        ):
            name = "by_model" if self._is_model_step(node) else "new"
            suggested = {**suggested, "set_as": f"{name}_{param.default}"}
        if suggested.get("field") != "content":
            return suggested
        feeder = self.window.workflow.feeder_of(node.id)
        before = self.window.workflow.nodes.get(feeder or "")
        if before is not None and before.name in _GLUED:
            return {k: v for k, v in suggested.items() if k != "field"}
        return suggested

    def forgets(self, node: Node) -> dict[str, Any]:
        """A step that asks a model about one row after another must not
        remember the rows before; a conversation typed line by line must."""
        component = self.window.component_for(node)
        path = self.window.workflow.path_to(node.id)
        head = self.window.workflow.nodes.get(path[0]) if path else None
        if (
            component is None
            or component.param("multi_turn") is None
            or "multi_turn" in node.params
            or head is None
            or head.kind != "source"
            or head.name == "prompt"
        ):
            return {}
        return {"multi_turn": False}


def bad_choices(node: Node, component: Component | None) -> list[str]:
    """Settings that hold something else than one of the values they allow."""
    if component is None:
        return []
    found = []
    for name, value in node.params.items():
        param = component.param(name)
        allowed = [str(c) for c in param.choices] if param is not None else []
        if allowed and not isinstance(value, Reference) and str(value) not in allowed:
            found.append(f"{name} is '{value}'. It can be: {', '.join(allowed)}.")
    return found


def one_each_name(settings_: list[Setting]) -> list[Setting]:
    return list({s.name: s for s in reversed(settings_)}.values())[::-1]


def request_text(wanted: str, columns: list[str], rows: list[dict[str, Any]]) -> str:
    """What to ask an AI assistant, so that what comes back fits talkpipe."""
    name = step_name(wanted[:40]) or "my_step"
    said = [
        f"Write a talkpipe segment that does this: {wanted.strip() or '…'}",
        "",
        (
            "talkpipe is a Python library of steps joined into pipelines. Answer with "
            "one Python file in this form:"
        ),
        "",
        "from collections.abc import Iterable, Iterator",
        "from copy import copy",
        "from typing import Annotated, Any",
        "",
        "from talkpipe import register_segment, segment",
        (
            "from talkpipe.util.data_manipulation import "
            "assign_property, extract_property"
        ),
        "",
        "",
        f'@register_segment("{name}")',
        "@segment()",
        f"def {name}(",
        "    items: Iterable[Any],",
        '    field: Annotated[str, "The field to read"],',
        '    set_as: Annotated[str, "The field to put the result in"] = "result",',
        ") -> Iterator[Any]:",
        '    """One sentence saying what it does."""',
        "    for item in items:",
        "        value = extract_property(item, field, fail_on_missing=True)",
        "        new = copy(item)",
        "        assign_property(new, set_as, value)  # what you worked out from it",
        "        yield new",
        "",
        "Rules:",
        (
            "- An item is a dict or an object with fields. Read and set fields with "
            "extract_property and assign_property, as above, which work on both; "
            "item[field] does not. An empty value is None. Do not change the item "
            "you are given: yield a copy, or a new dict."
        ),
        (
            "- Everything that could differ next time is a parameter with a type, a "
            "default and a description. No file names or field names in the code."
        ),
        (
            "- extract_property raises an error for a missing field. If a field holds "
            "the wrong kind of value, raise ValueError saying which field and which "
            "value. Do not skip items silently."
        ),
        "- One step does one thing. If it needs two, write two segments.",
    ]
    if columns:
        said += ["", f"The items have these fields: {', '.join(columns)}"]
    if columns == ["value"]:
        said.append(
            "If they are plain values, such as text, and not dicts, the item itself "
            'is the value: yield {"value": item, set_as: ...}.'
        )
    if numbers := numbers_as_text(rows):
        said.append(f"Numbers written as text: {', '.join(numbers)}")
    if rows:
        said += ["", "Three of them:", *(json.dumps(row) for row in rows)]
    return "\n".join(said) + "\n"
