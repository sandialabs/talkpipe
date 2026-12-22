"""What the window does around the drawing: opening data, showing the rows at
every step, running again from a step, keeping steps as one of the user's
own, and taking the result away.

The window owns one :class:`Workbench` and hands it these jobs; everything
here works on the tab in front unless it is given one.
"""

from __future__ import annotations

import json
import pickle  # nosec B403 - items written for this window's own runs
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import date
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QPoint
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
from talkpipe.app.composer.components import Component
from talkpipe.app.composer.examples import EXAMPLES
from talkpipe.app.composer.importer import workflow_from_script
from talkpipe.app.composer.keep import (
    CannotKeep,
    Checked,
    KeptStep,
    Setting,
    python_name,
    read_step,
    settings_offered,
    steps_to_keep,
    uses_of,
    whole_line,
    write_step,
)
from talkpipe.app.composer.model import Loop, Node, Workflow, WorkflowError
from talkpipe.app.composer.purposes import title_of
from talkpipe.app.composer.rows import Score, StepRows, how_many, numbers_as_text
from talkpipe.app.composer.script import (
    can_run_from,
    probe_script,
    script_from,
    script_to_run,
    script_up_to,
)
from talkpipe.app.composer.ui.choose_model import ChooseModel
from talkpipe.app.composer.ui.environment import save_to_file
from talkpipe.app.composer.ui.keep import KeepDialog
from talkpipe.app.composer.ui.rows import RowsPane
from talkpipe.app.composer.ui.start import OpenTable, StartPage, TextToPaste
from talkpipe.app.composer.watch import shown_row
from talkpipe.util.config import get_config
from talkpipe.util.constants import TALKPIPE_MODEL_NAME, TALKPIPE_SOURCE

if TYPE_CHECKING:
    from talkpipe.app.composer.ui.main_window import MainWindow, Tab

DATA_FILTER = "Tables (*.csv *.tsv *.xlsx *.json *.jsonl *.ndjson);;All files (*)"
SENT_FILTER = (
    "Steps and analyses (*.py *.tpflow *.tpproject *.tpgroup *.script);;All files (*)"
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

    rows: dict[str, StepRows] = field(default_factory=dict)
    #: The step last checked against known answers, and how it did.
    checked: tuple[str, Score] | None = None
    #: How the earlier runs of this session did, the latest last.
    scores: list[tuple[str, Score]] = field(default_factory=list)
    runs: int = 0
    #: What each step's rows depended on when it last ran.
    ran: dict[str, str] = field(default_factory=dict)
    #: The last whole run was of a few rows only.
    sampled: bool = False
    #: The step of the user's own that is open here, and its file.
    kept: KeptStep | None = None
    file: Path | None = None
    #: Keeping the steps was offered and declined, for these steps.
    declined: tuple[str, ...] = ()
    #: The empty canvas was asked for.
    blank: bool = False


class Banner(QFrame):
    """One line above the canvas with what there is to do about it."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("banner")
        self.text = QLabel()
        self.text.setWordWrap(True)
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(12, 6, 12, 6)
        self._row.addWidget(self.text, 1)
        self.buttons: list[QPushButton] = []
        self._shown: tuple[str, ...] = ()
        self.hide()

    def say(self, text: str, *actions: tuple[str, Callable[[], object]]) -> None:
        shown = (text, *(name for name, _ in actions))
        if shown == self._shown:
            return
        self._shown = shown
        for button in self.buttons:
            button.deleteLater()
        self.text.setText(text)
        self.buttons = []
        for name, call in actions:
            button = QPushButton(name)
            button.clicked.connect(partial(self._act, call))
            self._row.addWidget(button)
            self.buttons.append(button)
        self.setVisible(bool(text))

    @staticmethod
    def _act(call: Callable[[], object], _checked: bool = False) -> None:
        call()


class Workbench:
    def __init__(self, window: MainWindow) -> None:
        self.window = window
        self.pane = RowsPane()
        self.pane.numbers_wanted.connect(self.read_as_numbers)
        self.pane.run_from_here.connect(self.run_from_selected)
        self.pane.check.answer_chosen.connect(self.choose_answer)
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
            chosen, _ = QFileDialog.getOpenFileName(
                window, "Open a table", "", DATA_FILTER
            )
            if chosen:
                self.open_table(chosen)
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
        elif what == "file":
            chosen, _ = QFileDialog.getOpenFileName(
                window, "A step or analysis someone sent you", "", SENT_FILTER
            )
            if chosen:
                self.open_sent(chosen)

    def _open(self, dialog: QDialog) -> None:
        self.dialog = dialog
        dialog.open()

    def open_table(self, path: str) -> None:
        dialog = OpenTable(path, self.window)

        def accepted() -> None:
            params: dict[str, Any] = {"path": path}
            if dialog.header.value() != 1:
                params["header_row"] = dialog.header.value()
            self.start_with("readTable", params)

        dialog.accepted.connect(accepted)
        self._open(dialog)

    def start_with(self, source: str, params: dict[str, Any]) -> None:
        """Start a workflow from a source, and show what is in it."""
        window = self.window
        if window.workflow.nodes or window.workflow.loops:
            window.new_tab()
        node = window.scene.add_component("source", source)
        node.params.update(params)
        window._shown_node = None
        window._on_workflow_changed()
        self.run()

    def open_example(self, index: int) -> None:
        example = EXAMPLES[index]
        if not self.window._pristine():
            self.window.new_tab()
        self.window.import_script(example.text())
        settings_ = self.window.workflow.settings
        settings_["name"] = example.title
        if example.answer:
            settings_["answer"] = example.answer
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
            elif path.suffix == ".py":
                self.take_in(path)
            else:
                window.open_recent(name)
        except (OSError, UnicodeDecodeError, WorkflowError) as e:
            QMessageBox.warning(window, "Could not open", str(e))

    def take_in(self, path: Path) -> None:
        """Copy a step someone sent into the folder of the user's own."""
        window = self.window
        step = read_step(path.read_text(encoding="utf-8"))
        if not step.name:
            QMessageBox.information(
                window,
                "Not a step",
                f"{path.name} does not define a step: {step.not_drawn}. If it is an "
                "analysis someone made with Use it…, it runs on its own: "
                "double-click the file named after it in its folder.",
            )
            return
        if step.name in self.taken_names():
            QMessageBox.information(
                window,
                "There is one already",
                f"You already have a step called {step.name}. Rename one of them "
                "to have both.",
            )
            return
        if not window._may_load("step", [str(path)]):
            return
        folder = settings.my_steps_folder()
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copy(path, folder / f"{step.name}.py")
        window.reload_library()
        window._say(f"{title_of(step.name)} is now under My steps, on the left.")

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
        if bench.checked is not None:
            bench.scores.append((f"run {bench.runs}", bench.checked[1]))
            bench.checked = None
        bench.runs += 1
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
            probe=self._probe(workflow),
        )
        if stdin == "":
            window.tab.printed = True  # the silence is explained here
            window._append_output(
                "The input box is empty, so this workflow received no items. "
                "Type its input under this output, one item per line, and "
                "run again.\n\n"
            )
        self.refresh()

    @staticmethod
    def _written(workflow: Workflow, node_id: str) -> str:
        """Everything that decides what a step passes on, to know when the
        rows kept of it are from before a change."""
        return script_up_to(workflow, node_id) if node_id in workflow.nodes else ""

    def _probe(self, workflow: Workflow) -> str:
        """What makes sure that no model is told the right answer."""
        answer = workflow.settings.get("answer")
        if not answer:
            return ""
        found = [probe_script(workflow, i, str(answer)) for i in self.model_steps()]
        return ";\n".join(text for text in found if text)

    def model_steps(self) -> list[str]:
        """The steps that ask a language model."""
        found = []
        for node in self.window.workflow.nodes.values():
            component = self.window.component_for(node)
            if component is not None and any(
                p.configured_by == TALKPIPE_MODEL_NAME for p in component.params
            ):
                found.append(node.id)
        return found

    def _needs_model(self, then: Callable[[], None]) -> bool:
        """Ask which model to use, when a step has none set and the settings
        give none either; ``then`` goes on once there is one."""
        window, config = self.window, get_config()
        lacking = []
        for node_id in self.model_steps():
            node = window.workflow.nodes[node_id]
            for name, key in (
                ("model", TALKPIPE_MODEL_NAME),
                ("source", TALKPIPE_SOURCE),
            ):
                if not node.params.get(name) and not config.get(key):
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
                node.params.update(model=model, source=source)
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
            if item.missing or window.component_for(item.node) is None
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
        return [
            path
            for path in self.window.all_modules()
            if Path(path).parent != folder or mine.get(path) in used
        ]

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
            rows[step] = StepRows(tab.runner.folder / f"{step}.jsonl", written)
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
            window.scene.select(list(bench.rows)[-1])
        window.refresh()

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
        for node_id, item in window.scene.items_by_id.items():
            rows = bench.rows.get(node_id)
            if rows is not None:
                rows.stale = rows.step != self._written(workflow, node_id)
            item.set_rows(
                ""
                if rows is None
                else "stopped"
                if rows.failed
                else how_many(rows.count),
                rows is not None and rows.stale,
                item.node.name in window.my_steps,
            )
        cover = window.view.cover
        if cover is not None:
            cover.setVisible(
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

    def _rows_before(self, node: Node) -> StepRows | None:
        bench, workflow = self.bench(), self.window.workflow
        feeder = workflow.feeder_of(node.id)
        return bench.rows.get(feeder or GIVEN)

    def show_rows(self) -> None:
        node, bench = self.window.scene.selected_node(), self.bench()
        if node is None or isinstance(node, Loop):
            self.pane.show_step("", None, None)
            return
        self.pane.check.earlier = bench.scores
        self.pane.show_step(
            title_of(node.name, node.kind),
            self._rows_before(node),
            bench.rows.get(node.id),
            str(self.window.workflow.settings.get("answer", "")),
            self.cannot_start(node.id),
        )
        if self.pane.view == "Check" and self.pane.check.score is not None:
            rows = bench.rows.get(node.id)
            if rows is not None and not rows.stale:
                bench.checked = (node.id, self.pane.check.score)

    def columns_before(self, node_id: str) -> list[str]:
        """The columns of the rows a step is given: the nearest rows seen
        before it, and what the steps in between add."""
        workflow, bench = self.window.workflow, self.bench()
        added: list[str] = []
        at = workflow.feeder_of(node_id)
        while at and at not in bench.rows:
            if set_as := workflow.nodes[at].params.get("set_as"):
                added.append(str(set_as))
            at = workflow.feeder_of(at)
        rows = bench.rows.get(at or GIVEN)
        return list(dict.fromkeys([*(rows.columns if rows else []), *added]))

    def choose_answer(self, column: str) -> None:
        self.window._save_setting("answer", column)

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
                named = f"{there.params.get('columns', '')},{column}".strip(",")
                there.params["columns"] = named
                window._shown_node = None
                window._on_workflow_changed()
                window.scene.select(there.id)
                return
        added = window.scene.add_component(
            "segment", "asNumbers", after=after, before=None if after else node.id
        )
        added.params["columns"] = column
        window._shown_node = None
        window._on_workflow_changed()
        window._say("Added a step that reads it as numbers. Press ▶ Run.")

    # -- steps of the user's own -------------------------------------------

    def taken_names(self) -> set[str]:
        """The names a new step cannot have."""
        folder = settings.my_steps_folder()
        return {name for _, name in self.window.library} | {
            p.stem for p in folder.glob("*.py")
        }

    def status_of(self, name: str) -> str:
        """Whether a step of the user's own has been checked."""
        file = self.window.my_steps.get(name)
        if file is None:
            return ""
        try:
            step = read_step(file.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            return ""
        said = "Double-click it on the canvas to look inside."
        if step.not_drawn:
            said = f"Changed in code: {step.not_drawn}."
        if step.checked is None:
            return f"Not checked against known answers yet. {said}"
        if step.changed:
            return f"Not checked since it was changed. {said}"
        return f"Checked: {step.checked.text}. {said}"

    def checked_now(self, line: list[Node]) -> Checked | None:
        """The last check, if it was of one of the steps ``line``."""
        bench, window = self.bench(), self.window
        if bench.checked is None:
            return None
        node_id, score = bench.checked
        if node_id not in {n.id for n in line}:
            return None
        head = window.workflow.chains()[0][0]
        data = Path(str(head.params.get("path", ""))).name or "rows given by hand"
        models = {
            str(n.params.get("model") or get_config().get(TALKPIPE_MODEL_NAME) or "")
            for n in line
            if n.id in self.model_steps()
        }
        return Checked(
            score.right,
            score.of,
            score.guessing,
            data,
            date.today().isoformat(),
            ", ".join(sorted(models - {""})),
        )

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
        checked = self.checked_now(line)
        before = self._rows_before(line[0])
        samples = [r for r in (before.rows[:3] if before else []) if "value" not in r]

        emitted = window.scene.items_by_id[line[-1].id].emits or ""
        gives = "dict[str, Any]" if emitted.startswith("dict[") else "Any"

        def write(name: str, about: str, chosen: list[Setting], examples: bool) -> str:
            rows = samples if examples else []
            return write_step(
                name, about, line, chosen, rows, checked, window.my_steps, gives
            )

        dialog = KeepDialog(
            line,
            settings_offered(line),
            write,
            self.taken_names(),
            samples,
            checked.text if checked else "",
            str(settings.my_steps_folder()),
            window,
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
        window._say(
            f"Kept. {title_of(name)} is under My steps, on the left, for this and "
            "every other analysis."
        )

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
        rows = self.bench().rows.pop(line[-1].id, None)
        one = workflow.add(name, "segment", line[0].x, line[0].y)
        for node in line:
            workflow.remove(node.id)
        for end in before:
            workflow.connect(end, one.id)
        for start in after:
            workflow.connect(one.id, start)
        if rows is not None and not rows.stale:
            rows.step = self._written(workflow, one.id)
            self.bench().rows[one.id] = rows
        workflow.tidy()
        window.scene.rebuild()
        window.scene.select(one.id)
        window._on_workflow_changed()

    def open_step(self, node_id: str) -> None:
        """Look inside a step of the user's own, in a tab with the rows it is
        given here."""
        window = self.window
        node = window.workflow.nodes.get(node_id)
        file = window.my_steps.get(node.name) if node is not None else None
        if node is None or file is None:
            return
        for tab in window.tabs_open():
            if tab in self._benches and self._benches[tab].file == file:
                window.show_tab(tab)
                return
        step = read_step(file.read_text(encoding="utf-8"))
        if step.not_drawn:
            self._show_code(file, step.not_drawn)
            return
        before = self._rows_before(node)
        window.new_tab(step.workflow)
        bench = self.bench()
        bench.kept, bench.file = step, file
        self._give_rows(before, step.examples)
        window.workflow.settings["name"] = f"Inside: {title_of(step.name)}"
        window.tab._snapshot = window._saved_text()
        window._forget_history()
        window.dirty = False
        window._update_title()
        window.tab.fit_pending = True
        window.fit_opened()
        window.refresh()

    def _give_rows(self, before: StepRows | None, examples: list[Any]) -> None:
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
        self.bench().rows[GIVEN] = StepRows(given, count=count)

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

    def _step_now(self) -> tuple[list[Node], list[Setting], Checked | None]:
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
        return line, own, self.checked_now(line) or kept.checked

    def users_of(self, name: str) -> list[str]:
        """The analyses opened here that use a step, by name."""
        saved = uses_of(name, settings.recent_files())
        open_now = [
            t
            for t in self.window.tabs_open()
            if any(n.name == name for n in t.scene.workflow.nodes.values())
        ]
        paths = {t.path for t in open_now}
        return [t.name for t in open_now] + [p.name for p in saved if p not in paths]

    def save_step(self) -> bool:
        """Save the kept step open in front, under its name or a new one."""
        window, bench = self.window, self.bench()
        if bench.kept is None or bench.file is None:
            return False
        window.inspector.commit()
        kept, name = bench.kept, bench.kept.name
        try:
            line, own, checked = self._step_now()
            others = {k: p for k, p in window.my_steps.items() if k != name}
            text = write_step(
                name,
                kept.about,
                line,
                own,
                kept.examples,
                checked,
                others,
                kept.gives,
            )
        except CannotKeep as e:
            QMessageBox.information(window, "Save the step", str(e))
            return False
        users = self.users_of(name)
        if users and window.confirm_discard:
            box = QMessageBox(window)
            box.setWindowTitle(f"Save {title_of(name)}")
            box.setText(
                f"Analyses opened here that use it: {', '.join(users)}.\n\n"
                "Updating it changes what they do. Saved as a new step, they stay "
                "as they are."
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
        bench.kept = read_step(text)
        self._renumber(bench.kept, line)
        window.dirty = False
        window._update_title()
        window.reload_library()
        window._say(f"Saved {title_of(name)}.")
        return True

    @staticmethod
    def _renumber(step: KeptStep, line: list[Node]) -> None:
        """Settings name the steps of the drawing on the canvas, not of the
        one just read from the file."""
        ids = dict(zip(step.workflow.nodes, (n.id for n in line), strict=True))
        step.settings = [replace(s, step=ids[s.step]) for s in step.settings]

    # -- the line above the canvas -----------------------------------------

    def _show_banner(self) -> None:
        window, bench = self.window, self.bench()
        if bench.kept is not None and bench.file is not None:
            name = title_of(bench.kept.name)
            rows = bench.rows.get(GIVEN)
            on = (
                f"Run tries it on {how_many(rows.count)}."
                if rows is not None
                else "Type rows to try it on under Output."
            )
            self.banner.say(
                f"You are inside <b>{name}</b>, a step of your own. {on}",
                ("Save the step", self.save_step),
            )
            return
        ids = whole_line(window.workflow)
        done = [bench.rows[i] for i in ids if i in bench.rows]
        fresh = len(done) == len(ids) and not any(r.stale or r.failed for r in done)
        if (
            len(ids) < 2
            or not fresh
            or window.tab.mode
            or tuple(ids) == bench.declined
            or len(window.workflow.chains()) != 1
            or any(window.workflow.nodes[i].kind != "segment" for i in ids)
        ):
            self.banner.say("")
            return

        def decline() -> None:
            bench.declined = tuple(ids)
            self._show_banner()

        self.banner.say(
            f"Working as you want? Keep these {len(ids)} steps as one, to use again "
            "on the next file, in another analysis or in your own code.",
            ("Keep as a step…", lambda: self.keep(ids)),
            ("Not now", decline),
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
        about = QLabel(
            "Copy this into the assistant you use. Save the Python it gives back as "
            "a file, and open it here with <b>Open data ▸ Something sent to me</b>."
        )
        about.setWordWrap(True)
        want = QLineEdit(wanted)
        want.setPlaceholderText("What should the step do?")
        node = window.scene.selected_node()
        rows = self.bench().rows.get(node.id) if node is not None else None
        examples = QCheckBox("Include three of your rows (they leave this computer)")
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
        copy = buttons.addButton("Copy", QDialogButtonBox.ButtonRole.ActionRole)

        def copied() -> None:
            QApplication.clipboard().setText(text.toPlainText())
            window._say("Copied. Paste it to your assistant.")

        copy.clicked.connect(copied)
        buttons.rejected.connect(dialog.reject)
        layout = QVBoxLayout(dialog)
        for widget in (about, want, examples, text, buttons):
            layout.addWidget(widget)
        dialog.resize(680, 520)
        self._open(dialog)

    # -- what a new step reads ---------------------------------------------

    def sensible(self, node: Node, suggested: dict[str, Any]) -> dict[str, Any]:
        """Suggested settings without the one that quietly goes wrong: the
        whole row of a table glued into one text."""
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


def request_text(wanted: str, columns: list[str], rows: list[dict[str, Any]]) -> str:
    """What to ask an AI assistant, so that what comes back fits talkpipe."""
    name = python_name(wanted)[:40].strip("_") or "my_step"
    said = [
        f"Write a talkpipe segment that does this: {wanted.strip() or '…'}",
        "",
        (
            "talkpipe is a Python library of steps joined into pipelines. Answer with "
            "one Python file in this form:"
        ),
        "",
        "from collections.abc import Iterable, Iterator",
        "from typing import Annotated, Any",
        "",
        "from talkpipe import register_segment, segment",
        "",
        "",
        f'@register_segment("{name}")',
        "@segment()",
        f"def {name}(",
        "    items: Iterable[Any],",
        '    column: Annotated[str, "What this setting means"] = "",',
        ") -> Iterator[Any]:",
        '    """One sentence saying what it does."""',
        "    for item in items:",
        "        yield item",
        "",
        "Rules:",
        (
            "- Each item is a row: a dict from column name to value. An empty cell is "
            "None. Do not change the row you are given; yield a new dict."
        ),
        (
            "- Everything that could differ next time is a parameter with a type, a "
            "default and a description. No file names or column names in the code."
        ),
        (
            "- If a column is missing or holds the wrong kind of value, raise "
            "ValueError saying which column and which value. Do not skip rows silently."
        ),
        "- One step does one thing. If it needs two, write two segments.",
    ]
    if columns:
        said += ["", f"The rows have these columns: {', '.join(columns)}"]
    if numbers := numbers_as_text(rows):
        said.append(f"Numbers written as text: {', '.join(numbers)}")
    if rows:
        said += ["", "Three of them:", *(json.dumps(row) for row in rows)]
    return "\n".join(said) + "\n"
