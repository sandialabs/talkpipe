"""Export: the workflow as code to put to work outside the composer.

The pane shows the workflow in the chosen form and keeps it current as the
workflow changes: the ChatterLang script, a Python function, Python that builds
the same pipeline, a shell command, or a compose service. Beside it are the
lines that use it. A folder with a small window is made in a dialog.
"""

from __future__ import annotations

import html
import json
import keyword
import re
import shlex
from pathlib import Path, PureWindowsPath
from typing import Any
from weakref import WeakKeyDictionary

from PySide6.QtCore import QSize
from PySide6.QtGui import QFontDatabase, QGuiApplication, QShowEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QTabBar,
    QVBoxLayout,
    QWidget,
)

import talkpipe
from talkpipe import catalog
from talkpipe.app.composer.api import Composer
from talkpipe.app.composer.model import Loop, Run, Workflow, flatten
from talkpipe.app.composer.pipe_form import (
    CONFIG_KEY,
    Imports,
    NoPipeForm,
    expression,
)
from talkpipe.app.composer.script import Reference, _writable, workflow_script
from talkpipe.app.composer.ui.using import UseDialog
from talkpipe.app.composer.use import FILE_SOURCES, with_models

SCRIPT = "ChatterLang script"
PYTHON = "Python (pipe API)"
FUNCTION = "Python function"
SHELL = "Shell command"
COMPOSE = "Compose service"
FORMATS = (SCRIPT, FUNCTION, PYTHON, SHELL, COMPOSE)
#: Not a text but files, chosen in a dialog of its own.
FOLDER = "Python module"
#: All of them, in the order they are offered.
FORMS = (SCRIPT, FOLDER, FUNCTION, PYTHON, SHELL, COMPOSE)
#: What each form is for.
ABOUT = {
    SCRIPT: "The workflow itself, as text. Any program or computer with talkpipe "
    "runs it.",
    FUNCTION: "A file for your Python program or notebook to import: it calls the "
    "workflow like any function.",
    PYTHON: "The same steps built from talkpipe's Python classes, to read, change "
    "and extend as code.",
    SHELL: "One command, for a terminal or a scheduler.",
    COMPOSE: "Runs in a container: as a web form when the workflow takes input, "
    "else once.",
    FOLDER: "A folder with a small window for people (choose the next file, press "
    "Run, save the table) and a function for programs, which takes a file, a list "
    "of items or a pandas DataFrame. Your own steps and a README are in it.",
}
#: The file name each format is saved under by default.
FILE_NAMES = {
    SCRIPT: "{name}.script",
    PYTHON: "{name}.py",
    FUNCTION: "{name}.py",
    SHELL: "{name}.sh",
    COMPOSE: "compose.yaml",
}
IMAGE_REPOSITORY = "ghcr.io/sandialabs/talkpipe"
IMAGE = f"{IMAGE_REPOSITORY}:latest"
SERVE_PORT = 2025
EMPTY = "There is nothing to export yet: add a source and some segments."


def identifier(name: str) -> str:
    """``name`` as a Python name: ``"My flow.tpflow"`` gives ``my_flow``."""
    stem = re.sub(r"\W+", "_", Path(name).stem).strip("_").lower() or "workflow"
    if stem[0].isdigit() or keyword.iskeyword(stem):
        stem = f"workflow_{stem}"
    return stem


def _pipelines(workflow: Workflow) -> list[Run]:
    """The workflow's pipelines, when it is made of nothing else."""
    joins = workflow.joins()
    return [
        _writable(workflow.run_from(item.id, joins))
        for item in workflow.outline()
        if not isinstance(item, Loop)
    ]


def takes_input(workflow: Workflow) -> bool:
    """Whether the workflow starts with a segment, so is fed items. Not
    when that pipeline only sets something up (``declare_setup``)."""
    first = next(iter(workflow.outline()), None)
    if first is None or isinstance(first, Loop) or first.kind != "segment":
        return False
    return workflow.fed(lambda name: catalog.is_setup(name, "segment")) is not None


def config_keys(workflow: Workflow) -> list[str]:
    """The ``$key`` configuration values the workflow's steps refer to."""
    found: dict[str, None] = {}
    for node in (*workflow.nodes.values(), *workflow.loops.values()):
        for value in node.params.values():
            if isinstance(value, Reference) and (match := CONFIG_KEY.fullmatch(value)):
                found.setdefault(match.group(1))
    return list(found)


# -- Python ----------------------------------------------------------------


def _config_notes(workflow: Workflow) -> list[str]:
    """Comment lines saying where each ``$key`` the workflow reads comes from."""
    return [
        f"# ${key}: set {key} = ... in ~/.talkpipe.toml, or TALKPIPE_{key.upper()} "
        "in the environment."
        for key in config_keys(workflow)
    ]


def _pipe_form(workflow: Workflow, imports: Imports) -> str:
    """The whole workflow as one expression. Raises ``NoPipeForm``."""
    if workflow.loops:
        raise NoPipeForm("it has a loop")
    pipelines = [run for run in _pipelines(workflow) if run]
    if len(pipelines) != 1:
        raise NoPipeForm("it is made of several pipelines")
    return expression(pipelines[0], imports, "    ")


def _file_read(workflow: Workflow) -> str:
    """The file or folder the workflow starts with, if it names one."""
    for node in workflow.nodes.values():
        if node.name in FILE_SOURCES:
            return html.escape(str(node.params.get("path") or ""))
    return ""


def shows_nothing(workflow: Workflow) -> bool:
    """Whether the items reach the end without having been shown or saved: a
    program that runs the workflow would work them out and say nothing."""
    pipelines = [run for run in _pipelines(workflow) if run]
    last = pipelines[-1][-1] if pipelines else None
    if workflow.loops or isinstance(last, list) or last is None:
        return False
    if last.kind not in ("source", "segment"):
        return False
    try:
        kind: catalog.Kind = "source" if last.kind == "source" else "segment"
        return catalog.category_of(last.name, kind).name != "output"
    except KeyError:
        return True


def _command_script(workflow: Workflow) -> str:
    """The script for a program that has nothing else to show the items."""
    script = workflow_script(workflow).text
    return f"{script}\n| print" if shows_nothing(workflow) else script


def _script_literal(script: str) -> str:
    if "\\" not in script and '"""' not in script and not script.endswith('"'):
        return f'"""\\\n{script}\n"""'
    lines = script.splitlines(keepends=True)
    if len(lines) < 2:
        return repr(script)
    # a string for each line: one line of code to a line of the script
    return "(\n" + "".join(f"    {line!r}\n" for line in lines) + ")"


def _loaders(modules: list[str], imports: Imports) -> list[str]:
    """A line loading each of the workflow's extra modules."""
    return [
        f"{imports.name('talkpipe.util.config', 'load_module_file')}"
        f"({module!r}, fail_on_missing=True)"
        for module in modules
    ]


def _compiling(workflow: Workflow) -> tuple[Imports, list[str], str]:
    """New imports, the lines loading the workflow's extra modules, and the
    statement that compiles ``SCRIPT`` into ``pipeline``."""
    imports = Imports()
    once = _loaders(workflow.modules, imports)
    compiler = imports.name("talkpipe.chatterlang", "compile")
    return imports, once, f"pipeline = {compiler}(SCRIPT)"


def _own_steps(workflow: Workflow, imports: Imports) -> list[str]:
    """The lines that let the file import the user's own steps by name."""
    if not imports.files:
        return []
    names = " and ".join(f.name for f in imports.files)
    folders = dict.fromkeys(str(f.parent) for f in imports.files)
    return [
        "import sys",
        "",
        f"# {names}: found there, or beside this file if you copy it",
        *(f"sys.path.append({folder!r})" for folder in folders),
        "",
    ]


def _building(workflow: Workflow) -> tuple[list[str], list[str]]:
    """The import lines, and the statements that set up what the file needs
    and leave the pipeline in ``pipeline``: with the pipe API where the
    workflow allows it, else by compiling its script."""
    imports = Imports(beside=True)
    try:
        expression = _pipe_form(workflow, imports)
        # a step that is imported needs no loading
        there = {str(f) for f in imports.files}
        rest = [m for m in workflow.modules if str(Path(m).expanduser()) not in there]
        body = _loaders(rest, imports)
    except NoPipeForm as reason:
        # start again so the classes the pipe form got as far as are not
        # left imported and unused
        imports, body, compiling = _compiling(workflow)
        body += [
            f"# The workflow is compiled from its script, because {reason}.",
            f"SCRIPT = {_script_literal(workflow_script(workflow).text)}",
            compiling,
        ]
    else:
        if ("talkpipe.util.config", "get_config") in imports.names:
            body.append("config = get_config()")
        body.append(f"pipeline = (\n    {expression}\n)")
        return [*_own_steps(workflow, imports), *imports.lines()], body
    return imports.lines(), body


def python_module(workflow: Workflow, name: str = "workflow") -> str:
    """A Python file that builds the workflow's pipeline and runs it."""
    imports, body = _building(workflow)
    each = "print(_item)" if shows_nothing(workflow) else "pass"
    if takes_input(workflow):
        imports.insert(0, "import sys\n")
        run = [
            "    # one item for each line of standard input",
            '    lines = (line.rstrip("\\n") for line in sys.stdin)',
            "    for _item in pipeline(lines):",
            f"        {each}",
        ]
    else:
        run = ["    for _item in pipeline():", f"        {each}"]
    return "\n".join(
        [
            f'"""{name}: a workflow exported from the ChatterLang Composer."""',
            "",
            *imports,
            "",
            *_config_notes(workflow),
            *body,
            "",
            'if __name__ == "__main__":',
            *run,
            "",
        ]
    )


def python_function(
    workflow: Workflow,
    name: str = "workflow",
    single_in: bool = False,
    single_out: bool = False,
) -> str:
    """The workflow's ChatterLang script, compiled, then ``run``: a
    function made of it with ``as_function``, and an example of calling it.

    ``single_in``: ``run`` takes one item instead of an iterable of items
    (a workflow that starts with a source takes nothing either way).
    ``single_out``: it returns the one item emitted instead of a list.
    """
    imports, once, compiling = _compiling(workflow)
    fed = takes_input(workflow)
    single_in = single_in and fed
    options = [
        "# Optional, for when you want to call the workflow from Python:",
        "# as_function makes a plain function of the compiled script. Its",
        "# options decide what that function takes and returns:",
    ]
    if fed:
        options.append(
            "#   single_in=True   it takes one item; False: an iterable of items"
        )
    options += [
        "#   single_out=True  it returns the one item emitted, and raises",
        "#                    ValueError unless there is exactly one;",
        "#                    False: a list of everything emitted",
    ]
    if not fed:
        options.append(
            "# (single_in does not apply: this workflow starts with a source.)"
        )
    arguments = (f"single_in={single_in}, " if fed else "") + f"single_out={single_out}"
    passed = ('"an item"' if single_in else '["an item", "another"]') if fed else ""
    result = (
        "the one item the workflow emits"
        if single_out
        else "a list of the items the workflow emits"
    )
    return "\n".join(
        [
            f'"""{name}: a workflow exported from the ChatterLang Composer."""',
            "",
            *imports.lines(),
            *(["", *once] if once else []),
            "",
            *_config_notes(workflow),
            "# The workflow, as its ChatterLang script.",
            f"SCRIPT = {_script_literal(workflow_script(workflow).text)}",
            "",
            compiling,
            "",
            *options,
            *(
                [f"run = pipeline.as_function({arguments})"]
                if fed
                else [
                    f"_run = pipeline.as_function({arguments})",
                    "",
                    "",
                    "def run():",
                    '    """Run the workflow, which opens its own data (see SCRIPT)."""',
                    "    return _run()",
                    "",
                ]
            ),
            "",
            "# An example of using it:",
            "#",
            f"#     result = run({passed})",
            f"#     print(result)    # {result}",
            "#",
            f"# or from another file: from {identifier(name)} import run",
            "#",
            "# The pipeline is built once, so a step that remembers (a multi-turn",
            "# llmPrompt, an accumulating step) remembers from one call to the next.",
            "",
        ]
    )


# -- outside Python ----------------------------------------------------------


def shell_command(workflow: Workflow) -> str:
    """The ``chatterlang_script`` command that runs the workflow."""
    lines = ["#!/bin/sh"]
    stdin = takes_input(workflow)
    if stdin:
        lines.append("# Reads its items from standard input, one per line.")
    lines += [
        f"# ${key}: pass --{key} VALUE, or set TALKPIPE_{key.upper()}."
        for key in config_keys(workflow)
    ]
    command = ["chatterlang_script"]
    if stdin:
        command.append("--stdin")
    command += [f"--load-module {shlex.quote(m)}" for m in workflow.modules]
    command.append(f"--script {shlex.quote(_command_script(workflow))}")
    return "\n".join(lines) + "\n" + " \\\n  ".join(command) + "\n"


def _yaml(text: str) -> str:
    """``text`` as a double-quoted YAML scalar."""
    return json.dumps(text, ensure_ascii=False)  # JSON's strings are YAML's too


def image_for(version: str) -> str:
    """The container image that matches a talkpipe version.

    A release has an image tagged with its version; pre-releases are
    published as ``experimental``; a development build has no image of its
    own, so it gets ``latest``, the newest release.
    """
    if re.fullmatch(r"\d+\.\d+\.\d+", version):
        return f"{IMAGE_REPOSITORY}:{version}"
    if re.fullmatch(r"\d+\.\d+\.\d+(a|b|rc)\d+", version):
        return f"{IMAGE_REPOSITORY}:experimental"
    return IMAGE


def compose_service(workflow: Workflow, name: str = "workflow") -> str:
    """A compose file that runs the workflow in talkpipe's container image:
    served behind a web form when it takes input, run once when it does not.
    """
    serve = takes_input(workflow)  # its form shows what comes out
    script = workflow_script(workflow).text if serve else _command_script(workflow)
    service = identifier(name).replace("_", "-")
    port = int(workflow.serve_settings.get("port") or SERVE_PORT)
    if serve:
        command = ["chatterlang_serve", "-o", "0.0.0.0", "-p", str(port)]  # nosec B104
    else:
        command = ["chatterlang_script"]
    mounts = []
    for module in workflow.modules:
        inside = f"/app/modules/{Path(module).name}"
        # compose reads a source that does not start with ".", ".." or "/"
        # (or "~", or a drive) as the name of a volume, not as a file
        local = module.startswith((".", "/", "~")) or PureWindowsPath(module).drive
        host = module if local else f"./{module}"
        mounts.append(f"{host}:{inside}:ro")
        command += ["--load-module", inside]
    for node in workflow.nodes.values():
        # what the workflow reads on this computer, under the same name
        data = str(node.params.get("path") or "")
        if node.name in FILE_SOURCES and Path(data).is_absolute():
            mounts.append(f"{data}:{data}:ro")
    lines = [
        "services:",
        f"  {service}:",
        f"    image: {image_for(talkpipe.__version__)}",
        "    command:",
        *(f"      - {_yaml(part)}" for part in command),
        '      - "--script"',
        "      - |-",
        *(f"        {line}" if line else "" for line in script.split("\n")),
    ]
    if serve:
        lines += ["    ports:", f'      - "127.0.0.1:{port}:{port}"']
    if mounts:
        lines += ["    volumes:", *(f"      - {_yaml(mount)}" for mount in mounts)]
    variables = [f"TALKPIPE_{key.upper()}" for key in config_keys(workflow)]
    environment = [
        "      # where the models are, for example:",
        "      # TALKPIPE_DEFAULT_MODEL_SOURCE: ollama",
        "      # TALKPIPE_OLLAMA_SERVER_URL: http://host.containers.internal:11434",
        *(f"      {variable}: ${{{variable}}}" for variable in variables),
    ]
    lines += (
        ["    environment:", *environment]
        if variables
        else [
            "    # environment:",
            *(line.replace("      # ", "    #   ", 1) for line in environment),
        ]
    )
    return "\n".join(lines) + "\n"


def export(
    kind: str,
    workflow: Workflow,
    name: str = "workflow",
    single_in: bool = False,
    single_out: bool = False,
) -> str:
    """The workflow in one of :data:`FORMATS`. ``single_in`` and
    ``single_out`` are for the Python function: see :func:`python_function`.
    """
    if not any(flatten(run) for run in _pipelines(workflow)) and not workflow.loops:
        return EMPTY
    if kind == PYTHON:
        return python_module(workflow, name)
    if kind == FUNCTION:
        return python_function(workflow, name, single_in, single_out)
    if kind == SHELL:
        return shell_command(workflow)
    if kind == COMPOSE:
        return compose_service(workflow, name)
    return workflow_script(workflow).text + "\n"


#: What the window shows of a step's warnings, code does not by itself.
SEE_WARNINGS = (
    "\n\n# To be told what steps leave out or cannot read, put this first:\n"
    "# import logging; logging.basicConfig()"
)


def how_to_use(kind: str, workflow: Workflow, name: str = "workflow") -> str:
    """The lines that put an export, saved under its own file name, to use."""
    module = identifier(name)
    file = FILE_NAMES[kind].format(name=module)
    fed = takes_input(workflow)
    given = '["an item", "another"]' if fed else ""
    if kind == SCRIPT:
        imports, once, _ = _compiling(workflow)
        compiler = imports.name("talkpipe.chatterlang", "compile")
        return (
            "\n".join(
                [
                    "from pathlib import Path",
                    *imports.lines(),
                    *once,
                    f'pipeline = {compiler}(Path("{file}").read_text(encoding="utf-8"))',
                    f"items = list(pipeline({given}))",
                ]
            )
            + SEE_WARNINGS
        )
    if kind == PYTHON:
        return (
            f"from {module} import pipeline\n\nitems = list(pipeline({given}))"
            + SEE_WARNINGS
        )
    if kind == FUNCTION:
        return f"from {module} import run\n\nresult = run({given})" + SEE_WARNINGS
    if kind == SHELL:
        return f"sh {file}" + (" < items.txt" if fed else "")
    return f"docker compose -f {file} up"


CODE_HEIGHT = 110


class _Code(QPlainTextEdit):
    """It takes the height that is left, and asks for little."""

    def sizeHint(self) -> QSize:
        return QSize(super().sizeHint().width(), CODE_HEIGHT)


class ExportPane(QWidget):
    """The workflow in the chosen form, to copy or save."""

    def __init__(self, composer: Composer) -> None:
        super().__init__()
        self.composer = composer
        #: The forms, all in view: two in a row leave the height to the code.
        self.forms = QButtonGroup(self)
        self.grid = QGridLayout()
        self.grid.setVerticalSpacing(2)
        for at, form in enumerate(FORMS):
            button = QRadioButton(form)
            button.setToolTip(ABOUT[form])
            self.forms.addButton(button, at)
            self.grid.addWidget(button, at // 2, at % 2)
        self.forms.button(0).setChecked(True)
        self.what_for = QLabel()
        self.what_for.setWordWrap(True)
        self.what_for.setObjectName("muted")
        self.name = QLineEdit()
        self.name.setPlaceholderText("workflow")
        self.name.setToolTip(
            "What the function, the service and the saved file are called. "
            "Empty: the workflow's file name."
        )
        self.single_in = QCheckBox("Takes one item")
        self.single_out = QCheckBox("Returns one item")
        self.single_out.setToolTip(
            "The function returns the one item the workflow emits instead of "
            "a list, and raises ValueError unless there is exactly one "
            "(as_function's single_out)"
        )
        self.text = _Code()
        self.text.setReadOnly(True)
        self.text.setMinimumHeight(CODE_HEIGHT)
        self.text.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.text.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        #: Which of the two texts is on view: the code, or how to use it.
        self.view = QTabBar()
        self.view.addTab("The code")
        self.view.addTab("How to use it")
        self.view.setDrawBase(False)
        self.view.setExpanding(False)
        self.copy_button = QPushButton("Copy")
        self.save_button = QPushButton("Save…")
        self.save_button.setObjectName("primary")
        views = QHBoxLayout()
        views.addWidget(self.view)
        views.addStretch(1)
        views.addWidget(self.copy_button)
        saving = QHBoxLayout()
        self.name_label = QLabel("Name")
        saving.addWidget(self.name_label)
        saving.addWidget(self.name, 1)
        saving.addWidget(self.save_button)
        # a short window scrolls: squeezed, the parts would overlap
        inner, scroll, outer = QWidget(), QScrollArea(), QVBoxLayout(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(inner)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(5)
        about = QLabel("<b>Your workflow as code</b>, for another application")
        about.setWordWrap(True)
        about.setToolTip("The items of a run are saved from the Items tab instead.")
        layout.addWidget(about)
        options = QHBoxLayout()
        options.addWidget(self.single_in)
        options.addWidget(self.single_out)
        options.addStretch(1)
        layout.addLayout(self.grid)
        layout.addWidget(self.what_for)
        layout.addLayout(options)
        layout.addLayout(views)
        layout.addWidget(self.text, 1)
        layout.addLayout(saving)
        # takes the room of the text when the form has none
        self.filler = QWidget()
        layout.addWidget(self.filler, 1)
        #: The code, whichever text is on view; and the name typed for each
        #: open workflow.
        self.code = ""
        self._names: WeakKeyDictionary[Any, str] = WeakKeyDictionary()
        self._tab: Any = composer.window.tab
        self.view.currentChanged.connect(lambda _at: self.refresh())
        self.forms.idToggled.connect(lambda _id, on: self.refresh() if on else None)
        self.name.textChanged.connect(self._named)
        self.single_in.toggled.connect(lambda _on: self.refresh())
        self.single_out.toggled.connect(lambda _on: self.refresh())
        self.copy_button.clicked.connect(self.copy)
        self.save_button.clicked.connect(self.save_dialog)
        #: The workflow changed while the pane was hidden (behind another tab).
        self._stale = False
        composer.changed.connect(self._on_changed)
        self.refresh()

    def form(self) -> str:
        """The form chosen: one of :data:`FORMATS`, or :data:`FOLDER`."""
        return FORMS[self.forms.checkedId()]

    def choose(self, form: str) -> None:
        self.forms.button(FORMS.index(form)).setChecked(True)

    def chosen_name(self) -> str:
        """The name typed, else the workflow's file name, else "workflow"."""
        if typed := self.name.text().strip():
            return typed
        path = self.composer.path()
        return Path(path).stem if path else "workflow"

    def _named(self, typed: str) -> None:
        self._names[self._tab] = typed
        self.refresh()

    def _follow_tab(self) -> None:
        """A name is typed for one workflow, not for the next one too."""
        tab = self.composer.window.tab
        if tab is not self._tab:
            self._tab = tab
            self.name.blockSignals(True)
            self.name.setText(self._names.get(tab, ""))
            self.name.blockSignals(False)

    def _on_changed(self) -> None:
        # the workflow changes at every keystroke: write it out only when seen
        if self.isVisible():
            self.refresh()
        else:
            self._stale = True

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if self._stale:
            self.refresh()

    def refresh(self) -> None:
        self._stale = False
        self._follow_tab()
        workflow = Workflow.from_dict(self.composer.workflow())
        # the module files Run and Serve load, or a workflow that runs in
        # the composer exports without them
        modules = self.composer.window.workbench.modules_to_run()
        if modules:
            workflow.settings["modules"] = modules
        # the settings of this computer stay behind, so the model is written in
        asks = self.composer.window.workbench.model_steps()
        for node in with_models(workflow.nodes.values(), asks):
            workflow.nodes[node.id] = node
        models = list(
            dict.fromkeys(
                str(workflow.nodes[i].params.get(named.get("model", "model")) or "")
                for i, named in asks.items()
            )
        )
        form = self.form()
        about = ABOUT[form]
        if form != FOLDER and any(models):
            about += (
                f" It asks <b>{html.escape(', '.join(filter(None, models)))}</b>, "
                "which it must be able to reach where it runs."
            )
        if form == FUNCTION and (reads := _file_read(workflow)):
            about += (
                f" It always reads {Path(reads).name}; for one that takes other files "
                f"or a DataFrame, choose <b>{FOLDER}</b>."
            )
        chains = workflow.chains()
        if (
            form == FOLDER
            and chains
            and chains[0][0].kind == "source"
            and (chains[0][0].name not in FILE_SOURCES)
        ):
            about = (
                "A folder with the workflow as a Python function and a command. This "
                "one gets its data itself; starting with <b>Open a table</b> it would "
                "take the next file or a DataFrame, and have a small window. Your own "
                "steps and a README are in it."
            )
        if form == SCRIPT and modules:
            names = " and ".join(Path(m).name for m in modules)
            about += (
                f" This one also needs {html.escape(names)}, where your own steps "
                "are: <b>How to use it</b> loads it."
            )
        if modules and form not in (SCRIPT, FOLDER):
            about += (
                " It uses your own steps, so it works on this computer only: "
                f"<b>{FOLDER}</b> takes them along."
            )
        self.what_for.setText(about)
        folder = form == FOLDER
        for part in (
            self.name_label,
            self.name,
            self.text,
            self.copy_button,
            self.view,
        ):
            part.setVisible(not folder)
        self.filler.setVisible(folder)
        self.save_button.setText("Make the folder…" if folder else "Save…")
        function = form == FUNCTION
        self.single_in.setVisible(function)
        self.single_out.setVisible(function)
        # a workflow that starts with a source is given nothing
        self.single_in.setEnabled(takes_input(workflow))
        self.single_in.setToolTip(
            "The function takes one item instead of a list of items "
            "(as_function's single_in)"
            if takes_input(workflow)
            else "This workflow opens its own data, so the function is given nothing. "
            "For a function that is given items, delete the first step."
        )
        there = bool(workflow.nodes or workflow.loops)
        self.copy_button.setEnabled(there)
        self.save_button.setEnabled(there)
        if folder:
            return
        name = self.chosen_name()
        single_in, single_out = self.single_in.isChecked(), self.single_out.isChecked()
        self.code = export(form, workflow, name, single_in, single_out)
        self.name.setToolTip(
            f"Saved as {FILE_NAMES[form].format(name=identifier(name))}. Empty: the "
            "workflow's file name."
        )
        text = self.code
        if self.view.currentIndex() == 1:
            text = how_to_use(form, workflow, name) if there else ""
            if function and single_in and takes_input(workflow):
                text = text.replace('["an item", "another"]', '"an item"')
        if text != self.text.toPlainText():
            self.text.setPlainText(text)

    def copy(self) -> None:
        """Copy the text on view."""
        self.refresh()  # Settings' modules may have changed since
        QGuiApplication.clipboard().setText(self.text.toPlainText())
        if self.view.currentIndex() == 1:
            self.composer.say("Copied the lines that use it")
            return
        self.composer.say(f"Copied: {self.form()}")
        self.composer.window.workbench.exported()

    def save_to(self, path: str | Path) -> None:
        self.refresh()
        Path(path).write_text(self.code, encoding="utf-8")
        self.composer.say(f"Exported {Path(path).name}")
        self.composer.window.workbench.exported()

    def save_dialog(self) -> None:
        if self.form() == FOLDER:
            self.composer.window.use_dialog()
            dialog = self.composer.window.workbench.dialog
            if (typed := self.name.text().strip()) and isinstance(dialog, UseDialog):
                dialog.name.setText(typed)
            return
        suggested = FILE_NAMES[self.form()].format(name=identifier(self.chosen_name()))
        chosen, _ = QFileDialog.getSaveFileName(self, "Export", suggested)
        if chosen:
            try:
                self.save_to(chosen)
            except OSError as e:
                self.composer.say(f"Could not save: {e}")


def plugin(composer: Composer) -> ExportPane:
    pane = ExportPane(composer)
    composer.add_pane("Export", pane)
    return pane
