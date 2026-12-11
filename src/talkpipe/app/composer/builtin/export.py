"""Export: the workflow as something to run outside the composer.

The pane shows the workflow in the chosen form and keeps it current as the
workflow changes: the ChatterLang script, Python that builds the same
pipeline, a Python function, a shell command, or a compose service.
"""

from __future__ import annotations

import ast
import builtins
import json
import keyword
import re
import shlex
from importlib import import_module
from pathlib import Path, PureWindowsPath
from typing import Any

from PySide6.QtGui import QFontDatabase, QGuiApplication, QShowEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

import talkpipe
from talkpipe.app.composer import settings
from talkpipe.app.composer.api import Composer
from talkpipe.app.composer.model import Loop, Node, Run, Workflow, branches_at, flatten
from talkpipe.app.composer.script import Reference, _writable, workflow_script

SCRIPT = "ChatterLang script"
PYTHON = "Python (pipe API)"
FUNCTION = "Python function"
SHELL = "Shell command"
COMPOSE = "Compose service"
FORMATS = (SCRIPT, PYTHON, FUNCTION, SHELL, COMPOSE)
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

_CONFIG_KEY = re.compile(r"\$([A-Za-z][A-Za-z0-9_]*)")
_VARIABLE = re.compile(r"@[A-Za-z_][A-Za-z0-9_]*")
_BUILTINS = frozenset(dir(builtins))
#: The options of a fork the pipe API takes, besides its mode.
_FORK_OPTIONS = {"max_queue_size", "num_threads"}


def identifier(name: str) -> str:
    """``name`` as a Python name: ``"My flow.tpflow"`` gives ``my_flow``."""
    stem = re.sub(r"\W+", "_", Path(name).stem).strip("_").lower() or "workflow"
    if stem[0].isdigit() or keyword.iskeyword(stem):
        stem = f"workflow_{stem}"
    return stem


class _NoPipeForm(Exception):
    """Why the workflow cannot be written with the pipe API alone."""


def _pipelines(workflow: Workflow) -> list[Run]:
    """The workflow's pipelines, when it is made of nothing else."""
    joins = workflow.joins()
    return [
        _writable(workflow.run_from(item.id, joins))
        for item in workflow.outline()
        if not isinstance(item, Loop)
    ]


def takes_input(workflow: Workflow) -> bool:
    """Whether the workflow starts with a segment, so is fed items."""
    first = next(iter(workflow.outline()), None)
    return first is not None and not isinstance(first, Loop) and first.kind == "segment"


def config_keys(workflow: Workflow) -> list[str]:
    """The ``$key`` configuration values the workflow's steps refer to."""
    found: dict[str, None] = {}
    for node in (*workflow.nodes.values(), *workflow.loops.values()):
        for value in node.params.values():
            if isinstance(value, Reference) and (match := _CONFIG_KEY.fullmatch(value)):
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


class _Imports:
    """The names the generated code imports, each under a name of its own."""

    def __init__(self) -> None:
        self.names: dict[tuple[str, str], str] = {}

    def name(self, module: str, attribute: str) -> str:
        """The local name for ``module.attribute``, importing it if new."""
        key = (module, attribute)
        if key not in self.names:
            local = attribute + "_" if attribute in _BUILTINS else attribute
            while local in self.names.values():
                local += "_"
            self.names[key] = local
        return self.names[key]

    def lines(self) -> list[str]:
        by_module: dict[str, list[str]] = {}
        for (module, attribute), local in self.names.items():
            by_module.setdefault(module, []).append(
                attribute if local == attribute else f"{attribute} as {local}"
            )
        return [
            f"from {module} import {', '.join(sorted(names))}"
            for module, names in sorted(by_module.items())
        ]


def _location(node: Node) -> tuple[str, str]:
    """The module and name a step's component is imported from."""
    from talkpipe.chatterlang import registry

    found = (
        registry.input_registry if node.kind == "source" else registry.segment_registry
    )
    component = found.all.get(node.name)
    if component is None:
        raise _NoPipeForm(f"{node.name} is not installed here")
    candidates = [(component.__module__, component.__qualname__)]
    entry = found.list_entry_points().get(node.name, "")
    if ":" in entry:
        module, _, attribute = entry.partition(":")
        candidates.append((module, attribute))
    for module, attribute in candidates:
        if not attribute.isidentifier() or keyword.iskeyword(attribute):
            continue
        try:
            if getattr(import_module(module), attribute, None) is component:
                return module, attribute
        except ImportError:
            continue
    raise _NoPipeForm(f"{node.name} cannot be imported by name")


def _value(value: Any, imports: _Imports) -> str:
    """A parameter's value as Python source."""
    if isinstance(value, Reference):
        if key := _CONFIG_KEY.fullmatch(value):
            imports.name("talkpipe.util.config", "get_config")
            return f"config[{key.group(1)!r}]"
        if _VARIABLE.fullmatch(value):
            raise _NoPipeForm("a parameter reads a variable")
        try:
            return repr(ast.literal_eval(value))
        except (ValueError, SyntaxError):
            raise _NoPipeForm("a parameter holds a list ChatterLang reads") from None
    if value == "<content>":
        raise _NoPipeForm('a parameter is "<content>", which ChatterLang resolves')
    return repr(value)


def _call(node: Node, imports: _Imports) -> str:
    local = imports.name(*_location(node))
    arguments = ", ".join(
        f"{name}={_value(value, imports)}"
        for name, value in node.params.items()
        if value is not None
    )
    return f"{local}({arguments})"


def _fork(node: Node, branches: list[Run], imports: _Imports, indent: str) -> str:
    fork = imports.name("talkpipe.pipe.fork", "fork")
    mode = imports.name("talkpipe.pipe.fork", "ForkMode")
    options = {k: v for k, v in node.params.items() if v is not None}
    # ChatterLang's fork broadcasts unless told otherwise
    chosen = str(options.pop("mode", "broadcast")).upper()
    if chosen not in ("BROADCAST", "ROUND_ROBIN") or set(options) - _FORK_OPTIONS:
        raise _NoPipeForm("the fork has options the pipe API does not take")
    inner = indent + "    "
    lines = [f"{fork}("]
    lines += [f"{inner}{_expression(branch, imports, inner)}," for branch in branches]
    lines.append(f"{inner}mode={mode}.{chosen},")
    lines += [f"{inner}{k}={_value(v, imports)}," for k, v in options.items()]
    lines.append(f"{indent})")
    return "\n".join(lines)


def _expression(run: Run, imports: _Imports, indent: str) -> str:
    """A run of steps as one ``a(...) | b(...)`` expression."""
    parts: list[str] = []
    for index, entry in enumerate(run):
        if isinstance(entry, list):
            continue
        if entry.kind == "variable":
            raise _NoPipeForm("it uses variables")
        if entry.kind == "fork":
            parts.append(_fork(entry, branches_at(run, index), imports, indent))
        else:
            parts.append(_call(entry, imports))
    return f"\n{indent}| ".join(parts)


def _pipe_form(workflow: Workflow, imports: _Imports) -> str:
    """The whole workflow as one expression. Raises ``_NoPipeForm``."""
    if workflow.loops:
        raise _NoPipeForm("it has a loop")
    pipelines = [run for run in _pipelines(workflow) if run]
    if len(pipelines) != 1:
        raise _NoPipeForm("it is made of several pipelines")
    return _expression(pipelines[0], imports, "    ")


def _script_literal(script: str) -> str:
    if "\\" in script or '"""' in script or script.endswith('"'):
        return repr(script)
    return f'"""\\\n{script}\n"""'


def _loaders(workflow: Workflow, imports: _Imports) -> list[str]:
    """A line loading each of the workflow's extra modules."""
    return [
        f"{imports.name('talkpipe.util.config', 'load_module_file')}"
        f"({module!r}, fail_on_missing=True)"
        for module in workflow.modules
    ]


def _compiling(workflow: Workflow) -> tuple[_Imports, list[str], str]:
    """New imports, the lines loading the workflow's extra modules, and the
    statement that compiles ``SCRIPT`` into ``pipeline``."""
    imports = _Imports()
    once = _loaders(workflow, imports)
    compiler = imports.name("talkpipe.chatterlang", "compile")
    return imports, once, f"pipeline = {compiler}(SCRIPT)"


def _building(workflow: Workflow) -> tuple[list[str], list[str]]:
    """The import lines, and the statements that set up what the file needs
    and leave the pipeline in ``pipeline``: with the pipe API where the
    workflow allows it, else by compiling its script."""
    imports = _Imports()
    body = _loaders(workflow, imports)
    try:
        expression = _pipe_form(workflow, imports)
    except _NoPipeForm as reason:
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
    return imports.lines(), body


def python_module(workflow: Workflow, name: str = "workflow") -> str:
    """A Python file that builds the workflow's pipeline and runs it."""
    imports, body = _building(workflow)
    if takes_input(workflow):
        imports.insert(0, "import sys\n")
        run = [
            "    # one item for each line of standard input",
            '    lines = (line.rstrip("\\n") for line in sys.stdin)',
            "    for _item in pipeline(lines):",
            "        pass",
        ]
    else:
        run = ["    for _item in pipeline():", "        pass"]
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
            f"run = pipeline.as_function({arguments})",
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
    command.append(f"--script {shlex.quote(workflow_script(workflow).text)}")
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
    script = workflow_script(workflow).text
    service = identifier(name).replace("_", "-")
    serve = takes_input(workflow)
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


class ExportPane(QWidget):
    """The workflow in the chosen form, to copy or save."""

    def __init__(self, composer: Composer) -> None:
        super().__init__()
        self.composer = composer
        self.kind = QComboBox()
        self.kind.addItems(FORMATS)
        self.name = QLineEdit()
        self.name.setPlaceholderText("workflow")
        self.name.setToolTip(
            "What the function, the service and the saved file are called. "
            "Empty: the workflow's file name."
        )
        self.single_in = QCheckBox("Takes one item")
        self.single_in.setToolTip(
            "The function takes one item instead of a list of items "
            "(as_function's single_in)"
        )
        self.single_out = QCheckBox("Returns one item")
        self.single_out.setToolTip(
            "The function returns the one item the workflow emits instead of "
            "a list, and raises ValueError unless there is exactly one "
            "(as_function's single_out)"
        )
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.text.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.copy_button = QPushButton("Copy")
        self.save_button = QPushButton("Save…")
        # the name, then the form under it: each gets the panel's full width
        top = QHBoxLayout()
        top.addWidget(QLabel("Name"))
        top.addWidget(self.name, 1)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.copy_button)
        buttons.addWidget(self.save_button)
        layout = QVBoxLayout(self)
        options = QHBoxLayout()
        options.addWidget(self.single_in)
        options.addWidget(self.single_out)
        options.addStretch(1)
        layout.addLayout(top)
        layout.addWidget(self.kind)
        layout.addLayout(options)
        layout.addWidget(self.text, 1)
        layout.addLayout(buttons)
        self.kind.currentTextChanged.connect(lambda _text: self.refresh())
        self.name.textChanged.connect(lambda _text: self.refresh())
        self.single_in.toggled.connect(lambda _on: self.refresh())
        self.single_out.toggled.connect(lambda _on: self.refresh())
        self.copy_button.clicked.connect(self.copy)
        self.save_button.clicked.connect(self.save_dialog)
        #: The workflow changed while the pane was hidden (behind another tab).
        self._stale = False
        composer.changed.connect(self._on_changed)
        self.refresh()

    def chosen_name(self) -> str:
        """The name typed, else the workflow's file name, else "workflow"."""
        if typed := self.name.text().strip():
            return typed
        path = self.composer.path()
        return Path(path).stem if path else "workflow"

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
        workflow = Workflow.from_dict(self.composer.workflow())
        # the module files Run and Serve load: Settings' extra modules too,
        # or a workflow that runs in the composer exports without them
        modules = list(dict.fromkeys([*settings.global_modules(), *workflow.modules]))
        if modules:
            workflow.settings["modules"] = modules
        function = self.kind.currentText() == FUNCTION
        self.single_in.setVisible(function)
        self.single_out.setVisible(function)
        # a workflow that starts with a source is given nothing
        self.single_in.setEnabled(takes_input(workflow))
        text = export(
            self.kind.currentText(),
            workflow,
            self.chosen_name(),
            self.single_in.isChecked(),
            self.single_out.isChecked(),
        )
        if text != self.text.toPlainText():
            self.text.setPlainText(text)

    def copy(self) -> None:
        self.refresh()  # Settings' modules may have changed since
        QGuiApplication.clipboard().setText(self.text.toPlainText())
        self.composer.say(f"Copied the {self.kind.currentText()}")

    def save_to(self, path: str | Path) -> None:
        self.refresh()
        Path(path).write_text(self.text.toPlainText(), encoding="utf-8")
        self.composer.say(f"Exported {Path(path).name}")

    def save_dialog(self) -> None:
        suggested = FILE_NAMES[self.kind.currentText()].format(
            name=identifier(self.chosen_name())
        )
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
