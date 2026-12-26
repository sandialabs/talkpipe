"""Export as a folder: the workflow to hand on, and the ways to use it.

The analysis is saved as a folder; then the ways to use it are on offer, and
running the copy on its own, outside the composer, to see that it gives what
was seen here. What was chosen is saved with the drawing, so that exporting
again changes the same folder and leaves the function's settings alone.
"""

from __future__ import annotations

import contextlib
import json
import shutil
import sys
import tempfile
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QProcess, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QFontDatabase
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from talkpipe.app.composer import __version__, settings
from talkpipe.app.composer.items import Row
from talkpipe.app.composer.keep import python_name, step_name
from talkpipe.app.composer.model import Workflow
from talkpipe.app.composer.pipe_form import files_beside
from talkpipe.app.composer.purposes import title_of
from talkpipe.app.composer.ui.keep import SettingsTable, scrolled
from talkpipe.app.composer.use import (
    CHECKS,
    FILE_SOURCES,
    Analysis,
    CannotUse,
    analysis_code,
    called_as,
    changed_since,
    compared,
    defaults_of,
    files_inside,
    files_needed,
    new_folder,
    parameters_in,
    parameters_of,
    parts_of,
    settings_for,
    with_models,
    write_folder,
)
from talkpipe.util.config import get_config
from talkpipe.util.constants import OLLAMA_SERVER_URL

if TYPE_CHECKING:
    from talkpipe.app.composer.ui.main_window import MainWindow

_USE = "from talkpipe.app.composer.child import use; use()"
#: How long the copy may take before the composer stops waiting for it.
PATIENCE_MS = 10 * 60 * 1000


def _heading(text: str, about: str) -> QLabel:
    label = QLabel(f'<b style="font-size:14px">{text}</b><br>{about}')
    label.setWordWrap(True)
    return label


class UseDialog(QDialog):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self.window_ = window
        self.setWindowTitle("Export as a folder")
        workflow = window.workflow
        #: Why there can be no Python function; empty when there can.
        self.refused = ""
        try:
            self.parts = parts_of(workflow)
        except CannotUse as e:
            self.parts, self.refused = [], str(e)
        about = QLabel(
            "<b>The workflow, packed to hand on:</b> a folder with it as a Python "
            "function, a small window for other files and a page that explains it. It "
            "runs without the composer. The items of your run are not in it."
        )
        about.setWordWrap(True)
        #: What was chosen the last time.
        last = workflow.settings.get("export") or self._in_folder()
        given = str(last.get("name") or workflow.settings.get("name") or "")
        given = given or (window.path.stem if window.path else "my analysis")
        if python_name(given) in window.my_steps:  # it may use that very step
            given = f"{given} analysis"
        self.name = QLineEdit(given)
        self.about = QLineEdit(str(workflow.settings.get("about", "")))
        self.about.setPlaceholderText("What it does, in one sentence")
        self.about.setCursorPosition(0)
        top = QGridLayout()
        top.addWidget(QLabel("Name"), 0, 0)
        top.addWidget(self.name, 0, 1)
        top.addWidget(QLabel("About"), 1, 0)
        top.addWidget(self.about, 1, 1)

        self.ticks: list[QCheckBox] = []
        steps = QWidget()
        column = QVBoxLayout(steps)
        column.setContentsMargins(0, 0, 0, 0)
        for part in self.parts:
            title = title_of(part.node.name, part.node.kind)
            tick = QCheckBox(title + (f"   ({part.why})" if part.why else ""))
            tick.setChecked(last.get("steps", {}).get(part.node.id, part.taken))
            tick.toggled.connect(lambda _: self._changed())
            column.addWidget(tick)
            self.ticks.append(tick)
        line = [p.node for p in self.parts]
        mine = window.my_steps
        defaults = {n.id: defaults_of(n) for n in line if n.name in mine}
        offered = settings_for(line, defaults) if line else []
        named = {(s["step"], s["param"]): s for s in last.get("settings", [])}
        offered = [
            replace(s, name=was["name"], about=was["about"])
            if (was := named.get((s.step, s.param)))
            else s
            for s in offered
        ]
        ticked = [s.name for s in offered if (s.step, s.param) in named]
        self.settings = SettingsTable(offered, line, ticked)
        self.settings.on_change(self._changed)

        self.where = QLabel()
        self.where.setObjectName("muted")
        self.where.setWordWrap(True)
        change = QPushButton("Change…")
        change.setAutoDefault(False)  # Enter in a field is for Export
        change.clicked.connect(self._choose_folder)
        self._parent = settings.my_analyses_folder()
        place = QHBoxLayout()
        place.addWidget(self.where, 1)
        place.addWidget(change)
        self.save = QPushButton("Export")
        self.save.setObjectName("primary")
        self.save.setDefault(True)
        self.save.clicked.connect(self.save_it)
        self.verdict = QLabel()
        self.verdict.setWordWrap(True)
        self.verdict.hide()
        self.problem = QLabel()
        self.problem.setObjectName("issue")
        self.problem.setWordWrap(True)
        self.problem.hide()

        #: Before it is saved: what goes with it. After: the ways to use it.
        self.form, self.ways = QWidget(), QWidget()
        form = QVBoxLayout(self.form)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(9)
        form.addLayout(top)
        if self.refused:
            note = QLabel(
                f"{self.refused} It can be saved as a ChatterLang script, which "
                "talkpipe runs, but not as a Python function here. The "
                "Export panel has other forms."
            )
            note.setObjectName("warning")
            note.setWordWrap(True)
            form.addWidget(note)
        else:
            form.addWidget(QLabel("<b>These steps go with it:</b>"))
            form.addWidget(scrolled(steps, 190))
            path = str(line[0].params.get("path", ""))
            always = (
                f" It always asks for the data, now {Path(path).name}."
                if path and line[0].name in FILE_SOURCES
                else ""
            )
            if offered:
                different = QLabel(
                    f"<b>What may be different the next time?</b>{always} Tick what "
                    "else."
                )
                different.setWordWrap(True)
                form.addWidget(different)
                form.addWidget(scrolled(self.settings, 230))
        form.addLayout(place)
        form.addWidget(self.problem)
        form.addWidget(self.save)
        form.addStretch(1)
        self._build_ways()

        layout = QVBoxLayout(self)
        layout.setSpacing(9)
        for widget in (about, self.form, self.verdict, self.ways):
            layout.addWidget(widget)
        layout.addStretch(1)
        close = QPushButton("Close")
        close.clicked.connect(self.reject)
        self.back = QPushButton("← Change what goes with it")
        self.back.clicked.connect(self._changed)
        self.try_it = QPushButton("Try the copy")
        self.try_it.setToolTip(
            "Runs every step again, outside the composer, and compares the items "
            "with the ones here."
        )
        self.try_it.clicked.connect(self.try_copy)
        end = QHBoxLayout()
        end.addWidget(self.back)
        end.addWidget(self.try_it)
        end.addStretch(1)
        end.addWidget(close)
        layout.addLayout(end)
        self.resize(760, 700)

        self.process = QProcess(self)
        self.process.finished.connect(self._tried)
        self.patience = QTimer(self)
        self.patience.setSingleShot(True)
        self.patience.timeout.connect(self.process.kill)
        #: The folder saved to, and what is in it.
        self.folder: Path | None = None
        self.code: Path | None = None
        self.analysis: Analysis | None = None
        self._scratch: tempfile.TemporaryDirectory[str] | None = None
        self.name.textChanged.connect(lambda _: self._changed())
        self.about.textChanged.connect(lambda _: self._changed())
        self._changed()

    # -- the ways to use it ------------------------------------------------

    def _build_ways(self) -> None:
        grid = QGridLayout(self.ways)
        grid.setContentsMargins(0, 6, 0, 0)
        grid.setColumnStretch(1, 1)
        self.snippet, self.command = QPlainTextEdit(), QLineEdit()
        mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        for box in (self.snippet, self.command):
            box.setFont(mono)
            box.setReadOnly(True)
        self.snippet.setFixedHeight(118)
        self.snippet.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.buttons: dict[str, QPushButton] = {}

        def way(row: int, title: str, body: QWidget, button: str, do: Callable) -> None:  # type: ignore[type-arg]  # any call without arguments
            grid.addWidget(QLabel(title), row, 0)
            grid.addWidget(body, row, 1)
            self.buttons[button] = QPushButton(button)
            self.buttons[button].clicked.connect(lambda: do())
            grid.addWidget(self.buttons[button], row, 2)

        serve = self.window_.serve_problem()
        self.web = QLabel(
            self._not_served(serve)
            if serve
            else "A form in the browser: whoever fills it in gets the result. Runs "
            "with talkpipe's chatterlang_serve."
        )
        texts = [
            QLabel(
                "Your steps and a page that explains them, without the data you opened. They "
                "need Python and talkpipe on their computer; the page says how to get "
                "them."
            ),
            QLabel(
                f"A small window: choose a {self._what()}, press Run, save the table. "
                "Double-click it in the folder."
            ),
        ]
        for label in (*texts, self.web):
            label.setWordWrap(True)
        row = 0
        if not self.refused:
            grid.addWidget(
                _heading(
                    "Use it in something else",
                    "It is one part of a larger program, a notebook or a "
                    "colleague's work.",
                ),
                row,
                0,
                1,
                3,
            )
            way(1, "In your code", self.snippet, "Copy the code", self.copy_snippet)
            way(3, "For a colleague", texts[0], "Make a .zip to send…", self.zip_dialog)
            self.model_note = QLabel()
            self.model_note.setObjectName("muted")
            self.model_note.setWordWrap(True)
            grid.addWidget(self.model_note, 2, 1, 1, 2)
            row = 4
        grid.addWidget(
            _heading("It does the whole job", "Run it as it is, with talkpipe."),
            row,
            0,
            1,
            3,
        )
        if not self.refused and self.parts[0].node.name in (
            "readTable",
            "readDocuments",
        ):
            way(
                row + 1, "On other files", texts[1], "Open the window", self.open_window
            )
        way(row + 2, "Every day", self.command, "Copy the command", self.copy_command)
        way(row + 3, "As a web page", self.web, "Serve it", self.serve)
        self.open_folder = QPushButton("Open the folder")
        self.open_folder.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder)))
        )
        grid.addWidget(self.open_folder, row + 4, 2)

    def _what(self) -> str:
        """What the analysis is given: "file" or "folder"."""
        documents = self.parts and self.parts[0].node.name == "readDocuments"
        return "folder" if documents else "file"

    def _show_model_note(self) -> None:
        """What a copy that asks a model needs where it runs."""
        models = self.analysis.models if self.analysis is not None else []
        said = f"It asks {', '.join(models)}, which it must be able to reach."
        address = get_config().get(OLLAMA_SERVER_URL)
        if address and any("(ollama)" in model for model in models):
            said += (
                f" Elsewhere, set TALKPIPE_OLLAMA_SERVER_URL as it is here: {address}"
            )
        self.model_note.setText(said)
        self.model_note.setVisible(bool(models))

    def _not_served(self, why: str) -> str:
        if self.parts and self.parts[0].node.kind == "source":
            return (
                "Not this one: a web page hands over what is typed into it, and "
                "this starts by getting its own data."
            )
        return why

    def _show_ways(self, ready: bool) -> None:
        self.form.setVisible(not ready)
        self.ways.setVisible(ready)
        self.back.setVisible(ready)
        self.try_it.setVisible(ready and self._can_try())
        self.buttons["Serve it"].setEnabled(self.window_.serve_problem() is None)

    def _call(self) -> tuple[str, str]:
        """How the function is called, and the command for a terminal."""
        name = self.step_name() or "my_analysis"
        if self.refused or self.analysis is None:
            folder = self.folder or self._folder()
            modules = "".join(
                f' --load-module "{folder / Path(m).name}"'
                for m in self.window_.workbench.modules_to_run()
            )
            script = folder / f"{name}.script"
            return "", f'chatterlang_script --script "{script}"{modules}'
        what = self._what()
        also = {
            "file": "Give it a file, a list of items or a DataFrame",
            "items": "Give it one text or a list of items",
            "own": "It gets its data itself",
        }[self.analysis.start]
        if self.analysis.start == "file" and what == "folder":
            also = "Give it a folder or one file"
        # a second copy is in a folder with another name than the function
        module = (self.folder or self._folder()).name
        module = module if module.isidentifier() else name
        code = (
            "# Copy the folder into your project or beside your notebook.\n"
            "import logging\n\n"
            f"from {module} import {name}\n\n"
            "logging.basicConfig()  # says what steps leave out or cannot read\n"
            f"items = {called_as(self.analysis)}\n"
            f"# {also}.\n"
            "# pandas.DataFrame(map(dict, items)) makes a table of the result."
        )
        path = (self.folder or self._folder()) / f"{name}.py"
        given = f" your_{what} -o result.csv" if self.analysis.start == "file" else ""
        command = f'"{sys.executable}" "{path}"{given}'
        if self.analysis.start == "own":  # it may name its data from here
            command = f'cd "{Path.cwd()}" && {command}'
        return code, command

    # -- what is asked for -------------------------------------------------

    def step_name(self) -> str:
        return step_name(self.name.text())

    def _folder(self) -> Path:
        return new_folder(self._parent, self.step_name() or "my_analysis")

    def _choose_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "Where to save it", str(self._parent)
        )
        if chosen:
            self._parent = Path(chosen)
            settings.set_my_analyses_folder(chosen)
            self._changed()

    def _asked(self) -> Analysis:
        """What is to be saved; raises :class:`CannotUse`."""
        bench = self.window_.workbench
        line = [
            p.node for p, t in zip(self.parts, self.ticks, strict=True) if t.isChecked()
        ]
        if not line:
            raise CannotUse("Tick at least one step.")
        line = with_models(line, bench.model_steps())
        ids = {n.id for n in line}
        chosen = [s for s in self.settings.chosen() if s.step in ids]
        names = [s.name for s in chosen]
        if "data" in names:
            raise CannotUse(
                "A setting cannot be called data: that is what it is given."
            )
        analysis = Analysis(
            self.step_name(),
            self.about.text(),
            line,
            chosen,
            str(line[0].params.get("path", "")),
            list(
                dict.fromkeys(
                    f"{n.params['model']} ({n.params.get('source') or 'source not set'})"
                    for step in line
                    for n in bench.model_steps_in(step)
                    if n is not step and n.params.get("model")
                )
            ),
        )
        analysis_code(analysis)  # raises when it has no Python form
        return analysis

    def _changed(self) -> None:
        problem, self.analysis = "", None
        if not self.step_name():
            problem = "Give it a name."
        elif not self.refused:
            try:
                self.analysis = self._asked()
            except CannotUse as e:
                problem = str(e)
        self.folder = self.code = None
        self.problem.setText(problem)
        self.problem.setVisible(bool(problem))
        self.save.setEnabled(not problem)
        self.verdict.hide()
        folder = self._folder()
        there = (folder / f"{self.step_name()}.py").exists()
        self.save.setText(f"Update {folder.name}" if there else "Export")
        where = f"{'It is in' if there else 'It goes into'} {folder}"
        if there and self.analysis is not None:
            was = parameters_in(folder / f"{self.step_name()}.py", self.step_name())
            now = parameters_of(self.analysis)
            if gone := [p for p in was if p not in now]:
                where += (
                    f". <b>Its function took {', '.join(gone)}, and no longer will</b>: "
                    "programs that pass that will stop working. Tick it above to keep it."
                )
        self.where.setText(where)
        self._show_calls()
        self._show_ways(False)
        if not self.refused:
            self._show_model_note()

    def _show_calls(self) -> None:
        code, command = self._call()
        self.snippet.setPlainText(code)
        self.command.setText(command)
        self.command.setCursorPosition(0)

    # -- saving and trying -------------------------------------------------

    def _write(self, folder: Path, mine: bool) -> Path | None:
        """Write the folder; the Python file in it, if there is one."""
        code = None
        name = self.step_name()
        if self.analysis is not None:
            code = write_folder(self.analysis, folder, __version__, mine)
        folder.mkdir(parents=True, exist_ok=True)
        drawing = self.window_.workflow.to_dict()
        if not mine:  # what is sent does not say where the file was
            drawing = Workflow.from_dict(drawing).to_dict()
            for node in drawing["nodes"]:
                if node["name"] in FILE_SOURCES:
                    node["params"].pop("path", None)
        (folder / f"{name}.tpflow").write_text(
            json.dumps(drawing, indent=2), encoding="utf-8"
        )
        if code is not None:
            return code
        text = self.window_.script.text
        nodes = self.window_.workflow.chains()[0]
        if nodes[-1].kind == "segment" and nodes[-1].name != "print":
            text += "\n| print"  # which is how the command shows anything
        (folder / f"{name}.script").write_text(text + "\n", encoding="utf-8")
        for module in self.window_.workbench.modules_to_run():
            for file in (Path(module), *files_beside(Path(module))):
                shutil.copy(file, folder)
        return code

    def _in_folder(self) -> dict[str, Any]:
        """What was chosen for the folder exported before, from the drawing in
        it: the workflow itself may not have been saved since."""
        workflow = self.window_.workflow
        path = self.window_.path
        name = python_name(
            str(workflow.settings.get("name") or (path.stem if path else ""))
        )
        with contextlib.suppress(OSError, ValueError, AttributeError):
            drawing = settings.my_analyses_folder() / name / f"{name}.tpflow"
            found = json.loads(drawing.read_text(encoding="utf-8"))
            return dict(found["settings"].get("export") or {})
        return {}

    def save_it(self) -> None:
        folder, name = self._folder(), self.about.text().strip()
        there = (folder / f"{self.step_name()}.py").exists()
        changed = changed_since(folder)
        if (
            changed
            and self.window_.confirm_discard
            and not self.window_.workbench._agreed(
                "Changed since it was saved",
                f"{', '.join(changed)} in {folder} was changed after the composer "
                "wrote it. Saving again undoes that. To keep both, cancel and give "
                "this one another name.",
                "Write over it",
            )
        ):
            return
        if name != self.window_.workflow.settings.get("about", ""):
            self.window_._save_setting("about", name)
        chosen = {
            "name": self.step_name(),
            "steps": {
                p.node.id: t.isChecked()
                for p, t in zip(self.parts, self.ticks, strict=True)
            },
            "settings": [
                {"step": s.step, "param": s.param, "name": s.name, "about": s.about}
                for s in self.settings.chosen()
            ],
            "mark": self.window_.workbench.mark(),
        }
        before = self.window_.workflow.settings.get("export")
        if chosen != before:  # first: the drawing in the folder has it too
            self.window_._save_setting("export", chosen)
        try:
            self.code = self._write(folder, mine=True)
        except (OSError, CannotUse) as e:
            self._say(f"It could not be saved: {e}", "issue")
            if chosen != before:
                self.window_._save_setting("export", before or {})
            return
        self.folder = folder
        self._show_calls()
        self._show_ways(True)
        said = f"Exported to {folder}, with the drawing in it."
        if self.analysis is not None:
            if with_it := [f.name for f in files_needed(self.analysis).values()]:
                said += f" {', '.join(with_it)} went with it, as a step reads it."
            files = analysis_code(self.analysis)[1]
            if inside := files_inside(files):
                said += (
                    f" It also needs {', '.join(inside)}, which did not: keep that step "
                    "with the file as a setting, and it can be chosen."
                )
        if there:
            said += " A .zip you made before still has the old version."
        if self._unchecked():
            said += (
                " A language model's answers go with it that were not compared with "
                "known ones: look at some by hand first."
            )
        if self._can_try():
            said += (
                " Try the copy to see that it gives the same items. That runs every "
                "step again, also one that saves, sends or deletes something."
            )
        self._say(said, "good")

    def _unchecked(self) -> bool:
        """It asks a model, and nothing here counts how often that is right."""
        return bool(self.analysis and self.analysis.models) and not any(
            p.node.name in CHECKS for p in self.parts
        )

    def _can_try(self) -> bool:
        """The copy can be run here: its data is a file, or in it."""
        head = self.parts[0].node.name if self.parts else ""
        return (
            self.code is not None
            and self.analysis is not None
            and self.analysis.start != "items"
            and (self.analysis.start != "own" or head == "echo")
        )

    def try_copy(self) -> None:
        """Run the copy in a process of its own and compare what comes out."""
        analysis = self.analysis
        if analysis is None or not self._can_try():
            return
        self._scratch = tempfile.TemporaryDirectory(prefix="talkpipe-composer-")
        self._out = Path(self._scratch.name) / "rows.jsonl"
        self._say("Trying the copy on its own, outside the composer…", "warning")
        self.try_it.setEnabled(False)
        # where a double click starts it, not where the files lie around here
        self.process.setWorkingDirectory(str(self.folder))
        data = str(Path(analysis.data).expanduser().absolute()) if analysis.data else ""
        self.process.start(
            sys.executable,
            ["-c", _USE, str(self.code), analysis.name, data, str(self._out)],
        )
        self.patience.start(PATIENCE_MS)

    def _tried(self, code: int, _status: object = None) -> None:
        self.patience.stop()
        self.try_it.setEnabled(True)
        if self.analysis is None:
            return  # changed while it ran
        if code != 0 or not self._out.exists():
            said = bytes(self.process.readAllStandardError().data()).decode(
                "utf-8", "replace"
            )
            last = said.strip().splitlines()[-1:] or ["it did not finish"]
            self._say(f"The copy did not work on its own: {last[0]}", "issue")
            return
        copy: list[Row] = [
            json.loads(line)
            for line in self._out.read_text(encoding="utf-8").splitlines()
        ]
        bench = self.window_.workbench.bench()
        mine = bench.rows.get(self.analysis.line[-1].id)
        if mine is None or mine.stale or mine.failed or bench.sampled:
            self._say(
                f"The copy works on its own: {len(copy):,} items came out. To compare "
                "them with the items here, run all of it here first.",
                "good",
            )
            return
        fine, said = compared(mine.rows, copy, bool(self.analysis.models))
        self._say(
            f"The copy works on its own. {said}" if fine else f"Look at this: {said}",
            "good" if fine else "issue",
        )

    def _say(self, text: str, look: str) -> None:
        self.verdict.setObjectName(look)
        self.verdict.setStyleSheet("")  # the style follows the name again
        self.verdict.setText(text)
        self.verdict.show()

    # -- what the buttons do -----------------------------------------------

    def copy_snippet(self) -> None:
        QApplication.clipboard().setText(self.snippet.toPlainText())
        self.window_._say("Copied. Keep the folder beside your program or notebook.")

    def copy_command(self) -> None:
        QApplication.clipboard().setText(self.command.text())
        self.window_._say("Copied. Paste it into a terminal, or into a scheduler.")

    def open_window(self) -> None:
        QProcess.startDetached(sys.executable, [str(self.code), "--window"])

    def serve(self) -> None:
        self.accept()
        self.window_.serve()

    def zip_dialog(self) -> None:
        chosen, _ = QFileDialog.getSaveFileName(
            self,
            "Make a .zip to send",
            str(self._parent / f"{self.step_name()}.zip"),
            "Zip files (*.zip)",
        )
        if chosen:
            try:
                self.zip_to(Path(chosen))
            except OSError as e:
                self._say(f"It could not be saved: {e}", "issue")

    def zip_to(self, path: Path) -> None:
        """Everything in one file, without anything of this computer in it."""
        name = self.step_name()
        with tempfile.TemporaryDirectory() as scratch:
            self._write(Path(scratch) / name, mine=False)
            shutil.make_archive(str(path.with_suffix("")), "zip", scratch, name)
        typed = self.parts[0].node.name == "echo"
        data = "The text you typed is" if typed else "Your data is not"
        self._say(
            f"Made {path.with_suffix('.zip').name}. {data} in it. Whoever gets it "
            "needs Python and talkpipe.",
            "good",
        )

    def done(self, result: int) -> None:
        self.patience.stop()
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.kill()
            self.process.waitForFinished(2000)
        super().done(result)
