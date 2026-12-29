"""Taking an analysis out of the composer: a Python function in a file, and
the folder around it for someone who will not write any. No Qt.

The drawing is where an analysis is built and checked; this is what it is
built for. The code imports talkpipe and the user's own steps, never the
composer.
"""

from __future__ import annotations

import ast
import hashlib
import inspect
import json
import re
import shutil
import stat
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from typing import Any, Literal

from talkpipe.app.composer.items import Row
from talkpipe.app.composer.keep import (
    CannotKeep,
    Setting,
    one_each,
    read_step,
    settings_offered,
    without_examples,
)
from talkpipe.app.composer.model import Node, Workflow
from talkpipe.app.composer.pipe_form import (
    Imports,
    NoPipeForm,
    call_text,
    files_beside,
    literal,
)
from talkpipe.app.composer.purposes import title_of
from talkpipe.app.composer.script import Reference, node_text
from talkpipe.pipe.tables import answers_agree
from talkpipe.pipe.values import result_columns
from talkpipe.util.config import get_config
from talkpipe.util.constants import TALKPIPE_MODEL_NAME, TALKPIPE_SOURCE

#: Sources that read the file or folder named by ``path``.
FILE_SOURCES = ("readTable", "readDocuments")
#: Steps that show what passes, for the person at the composer.
SHOWS = frozenset(
    [
        "print",
        "diagPrint",
        "showTable",
        "showImage",
        "showGauge",
        "showProgress",
        "progressTicks",
        "log",
    ]
)
#: Steps that are about checking the analysis, not part of it.
CHECKS = frozenset(["compareAnswers"])

Start = Literal["file", "items", "own"]


class CannotUse(ValueError):
    """Why the workflow cannot become a function, for the user."""


@dataclass
class Part:
    """A step, and whether it goes with the analysis."""

    node: Node
    taken: bool
    why: str = ""


def line_of(workflow: Workflow) -> list[Node]:
    """The steps of a workflow that is one straight line."""
    chains = workflow.chains()
    if not chains:
        raise CannotUse("There is nothing to use yet: add some steps first.")
    several = "This workflow is not one line of steps"
    if workflow.loops or len(chains) > 1:
        raise CannotUse(f"{several}: it has a loop or several pipelines.")
    if any(n.kind in ("fork", "variable") for n in chains[0]):
        raise CannotUse(f"{several}: it has a fork or a variable.")
    return chains[0]


def start_of(line: Sequence[Node]) -> Start:
    """What the function is given: a file, items, or nothing, when the
    workflow gets its data itself (a news feed, say)."""
    if line[0].kind != "source":
        return "items"
    return "file" if line[0].name in FILE_SOURCES else "own"


def parts_of(workflow: Workflow) -> list[Part]:
    """Each step, and a guess whether it is part of the analysis: what only
    shows rows here, or compares them with known answers, is not."""
    found = []
    line = line_of(workflow)
    for at, node in enumerate(line):
        if node.name in SHOWS:
            why = "only shows the items here; the function returns them"
        elif node.name in CHECKS and at == len(line) - 1:
            why = "checks the analysis; it is not part of it"
        else:
            why = ""
        found.append(Part(node, not why, why))
    return found


@dataclass
class Analysis:
    """What is to be taken out, and under what name."""

    name: str
    about: str
    line: list[Node]
    settings: list[Setting] = field(default_factory=list)
    #: The file it was built on.
    data: str = ""
    #: The language models that steps of the user's own ask, inside them.
    inner_models: list[str] = field(default_factory=list)

    @property
    def start(self) -> Start:
        return start_of(self.line)

    @property
    def models(self) -> list[str]:
        """The language models it asks."""
        found = [
            f"{n.params['model']} ({n.params.get('source') or 'source not set'})"
            for n in self.line
            if n.params.get("model")
        ]
        return list(dict.fromkeys([*found, *self.inner_models]))


def mark_of(workflow: Workflow, own: Iterable[Path] = ()) -> str:
    """What tells whether the steps have changed since they were taken out,
    the files of the user's ``own`` ones among them. Another file to work on
    is no change, nor are the example items kept in a step."""
    steps = [
        (n.name, {k: str(v) for k, v in sorted(n.params.items()) if k != "path"})
        for n in workflow.nodes.values()
    ]
    for file in dict.fromkeys(f for one in own for f in (one, *files_beside(one))):
        text = without_examples(own_step(file.read_text(encoding="utf-8")))
        steps.append((file.name, {"code": text}))
    return hashlib.sha256(json.dumps(steps).encode()).hexdigest()[:16]


def with_models(
    line: Iterable[Node], model_steps: Iterable[str] | Mapping[str, Mapping[str, str]]
) -> list[Node]:
    """``line`` with the model and source that the settings of this computer
    give written on the steps that ask one: the settings stay behind.
    ``model_steps`` are those steps; given as a mapping, each says what the
    step calls its ``model`` and its ``source`` parameter (a plugin's step
    may call them ``chat_model`` and ``chat_source``)."""
    asks = set(model_steps)
    named = model_steps if isinstance(model_steps, Mapping) else {}
    config = get_config()
    found = []
    for node in line:
        params = dict(node.params)
        if node.id in asks:
            for role, key in (
                ("model", TALKPIPE_MODEL_NAME),
                ("source", TALKPIPE_SOURCE),
            ):
                name = named.get(node.id, {}).get(role, role)
                if not params.get(name) and config.get(key):
                    params[name] = str(config[key])
        found.append(replace(node, params=params))
    return found


def settings_for(
    line: Sequence[Node], defaults: Mapping[str, Mapping[str, Any]] | None = None
) -> list[Setting]:
    """The settings a caller could be given. How the file is read is always
    among them, the file itself never: it is what the function is given.
    ``defaults`` are settings, by step, that have a value without being set."""
    whole = [
        replace(n, params={**(defaults or {}).get(n.id, {}), **n.params}) for n in line
    ]
    return [s for s in settings_offered(whole) if not _is_path(s, line)]


def _is_path(setting: Setting, line: Sequence[Node]) -> bool:
    return setting.step == line[0].id and setting.param == "path"


def files_needed(analysis: Analysis) -> dict[str, Path]:
    """The files that steps after the first read, by the value of the setting
    that names them. They go with the workflow, or it stops elsewhere."""
    found: dict[str, Path] = {}
    for node in analysis.line[1:]:
        for value in node.params.values():
            if isinstance(value, str) and "\n" not in value and len(value) < 1000:
                file = Path(value).expanduser()
                if file.suffix and file.is_file():
                    found[value] = file
    if len({f.name for f in found.values()}) < len({*found.values()}):
        raise CannotUse("Two files that its steps read have the same name.")
    return found


def files_inside(files: Iterable[Path]) -> list[str]:
    """The files that steps inside the user's own ones read, and which step."""
    return [
        f"{Path(value).name} (in {title_of(file.stem)})"
        for file in files
        for n in read_step(
            file.read_text(encoding="utf-8"), file.parent
        ).workflow.nodes.values()
        for value in n.params.values()
        if isinstance(value, str)
        and "\n" not in value
        and len(value) < 1000
        and Path(value).suffix
        and Path(value).expanduser().is_file()
    ]


def _beside(value: Any, needed: Mapping[str, Path]) -> str:
    """``value`` as code; a file that goes with it is found where the code is."""
    if isinstance(value, str) and value in needed:
        return f"str(Path(__file__).with_name({literal(needed[value].name)}))"
    return literal(value)


def analysis_code(analysis: Analysis) -> tuple[str, list[Path]]:
    """The Python file, and the files of the user's own steps it imports,
    which must lie in the folder ``<name>_steps`` beside it."""
    name, start = analysis.name, analysis.start
    # a setting that was left at its default is given to the step as well
    chosen: dict[str, dict[str, Any]] = {}
    for setting in analysis.settings:
        chosen.setdefault(setting.step, {})[setting.param] = setting.value
    line = [
        replace(n, params={**n.params, **chosen.get(n.id, {})}) for n in analysis.line
    ]
    imports = Imports(beside=True, package=f"{name}_steps")
    imports.name("typing", "Any")
    if any(isinstance(v, Reference) for n in line for v in n.params.values()):
        raise CannotUse(
            "A step reads a setting from your configuration ($…), which stays "
            "behind. Type the value itself on the step."
        )

    needed = files_needed(analysis)
    if needed:
        imports.name("pathlib", "Path")

    def own(node: Node) -> dict[str, str]:
        files = {
            k: _beside(v, needed)
            for k, v in node.params.items()
            if node is not line[0] and isinstance(v, str) and v in needed
        }
        named = {s.param: s.name for s in analysis.settings if s.step == node.id}
        return files | named

    try:
        calls = [call_text(n, imports, own(n)) for n in line if n.kind != "source"]
        first = line[0]
        if start == "file" and first.name == "readTable":
            imports.name("talkpipe.pipe.tables", "as_rows")
            read = {**{k: literal(v) for k, v in first.params.items()}, **own(first)}
            read.pop("path", None)
            given = "".join(f", {k}={v}" for k, v in read.items())
            rows = f"as_rows(data{given})"
        elif start == "file":
            rows = call_text(first, imports, {**own(first), "path": "data"}) + "()"
        elif start == "own":
            rows = call_text(first, imports, own(first)) + "()"
        else:
            rows = "[data] if isinstance(data, str) else data"
    except NoPipeForm as e:
        raise CannotUse(f"It cannot be written as Python: {e}.") from e

    takes = {
        "file": "a file, a list of items or a pandas DataFrame"
        if first.name == "readTable"
        else "a folder or a file",
        "items": "one text, or a list of items",
        "own": "",
    }[start]
    parameters = [] if start == "own" else ["data: Any"]
    try:
        settings = one_each(analysis.settings)
    except CannotKeep as e:
        raise CannotUse(str(e)) from None
    parameters += [
        f"{s.name}: {type(s.value).__name__} = {_beside(s.value, needed)}"
        for s in settings
    ]
    about = analysis.about.strip().replace("\\", "\\\\").replace('"""', "'''")
    said = [about or f"{title_of(name).capitalize()}."]
    if takes:
        said.append(
            f"    ``data`` is {takes}. Returns the items of the result. What it\n"
            "    leaves out or cannot read is logged: ``logging.basicConfig()`` shows it."
        )
    said += [f"    {s.name}: {s.about}" for s in settings if s.about]
    if calls:
        steps = "    steps = (\n        " + "\n        | ".join(calls) + "\n    )\n"
        steps += f"    return list(steps({rows}))\n"
    else:
        steps = f"    return list({rows})\n"

    ending = ""
    if start == "file":
        imports.name("talkpipe.app.items_app", "items_command")
        folder = first.name != "readTable"
        ending = f"    items_command({name}{', folder=True' if folder else ''})\n"
        given = "a_folder" if folder else "a_file"
        how = (
            f"In a program or notebook:  from {name} import {name}\n"
            f'                           items = {name}("{given}")\n'
            f"As a command:              python {name}.py {given} -o result.csv\n"
            f"In a small window:         python {name}.py --window\n"
        )
    elif start == "own":
        imports.name("talkpipe.app.items_app", "items_command")
        ending = f"    items_command({name}, data=False)\n"
        how = (
            f"In a program or notebook:  from {name} import {name}\n"
            f"                           items = {name}()\n"
            f"As a command:              python {name}.py -o result.csv\n"
        )
    else:
        how = (
            f"In a program or notebook:  from {name} import {name}\n"
            f'                           items = {name}("some text")\n'
        )
        lines = 'line.rstrip("\\n") for line in sys.stdin'
        ending = f"    for item in {name}({lines}):\n        print(item)\n"
    if any(re.search(rf"import .*\b{name}\b", line) for line in imports.lines()):
        raise CannotUse(
            f"One of its steps is called {title_of(name)} too. Give it another name, "
            f"such as {title_of(name)} analysis."
        )
    text = (
        f'"""{title_of(name).capitalize()}.\n\n{how}'
        '"""\n\n'
        + ("import sys\n" if start == "items" else "")
        + "\n".join(imports.lines())
        + f"\n\n\ndef {name}({', '.join(parameters)}) -> list[Any]:\n"
        + '    """'
        + "\n\n".join(said[:2])
        + ("\n\n" + "\n".join(said[2:]) if said[2:] else "")
        + ('\n    """\n' if len(said) > 1 else '"""\n')
        + steps
        + f'\n\nif __name__ == "__main__":\n{ending}'
    )
    return text, list(imports.files)


def _inside(node: Node, files: Iterable[Path]) -> list[str]:
    """The steps inside one of the user's own, with their settings."""
    for file in files:
        if file.stem == node.name:
            step = read_step(file.read_text(encoding="utf-8"), file.parent)
            return [
                f"{title_of(n.name, n.kind)}: `{' '.join(node_text(n).split())}`"
                for n in step.workflow.nodes.values()
            ]
    return []


def parameters_of(analysis: Analysis) -> list[str]:
    """What its function takes besides the data."""
    return [s.name for s in one_each(analysis.settings)]


def parameters_in(file: Path, name: str) -> list[str]:
    """What the function ``name`` in a file written before takes besides the data."""
    try:
        tree = ast.parse(file.read_text(encoding="utf-8"))
    except (OSError, ValueError, SyntaxError):
        return []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return [a.arg for a in node.args.args if a.arg != "data"]
    return []


def called_as(analysis: Analysis) -> str:
    """An example of calling the function, with the settings it takes."""
    given = {
        "file": '"your_file.csv"'
        if analysis.line[0].name == "readTable"
        else '"your_folder"',
        "items": '"some text"',
        "own": "",
    }[analysis.start]
    also = [f"{s.name}={literal(s.value)}" for s in one_each(analysis.settings)]
    return f"{analysis.name}({', '.join(filter(None, [given, *also]))})"


def page_text(
    analysis: Analysis, version: str, module: str = "", files: Iterable[Path] = ()
) -> str:
    """The README.md that goes with the folder, for whoever opens it."""
    name, title = analysis.name, title_of(analysis.name).capitalize()
    module = module if module.isidentifier() else name
    # without it pip takes the last full release, which may lack what is used
    early = "--pre " if re.search(r"\d(a|b|rc)\d", version) else ""
    said = [f"# {title}", ""]
    if analysis.about.strip():
        said += [analysis.about.strip(), ""]
    said += ["## What it does, step by step", ""]
    for number, node in enumerate(analysis.line, 1):
        # not where the data was on this computer
        needed = files_needed(analysis)
        given = {
            k: needed[v].name if isinstance(v, str) and v in needed else v
            for k, v in node.params.items()
            if k != "path" or number > 1
        }
        step = " ".join(node_text(replace(node, params=given)).split())
        marks = "``" if "`" in step else "`"
        shown = title_of(node.name, node.kind)
        said.append(f"{number}. {shown}: {marks}{step}{marks}")
        said += [f"    - {inner}" for inner in _inside(node, files)]
    if with_it := [f.name for f in files_needed(analysis).values()]:
        said += [
            "",
            f"It also reads {', '.join(with_it)}, in this folder: keep it here.",
        ]
    if inside := files_inside(files):
        said += [
            "",
            f"It also needs {', '.join(inside)}, which is **not** in this folder.",
        ]
    said += ["", "Look at a few of its results by hand before relying on them.", ""]
    if analysis.models:
        said += [
            (
                f"It asks a language model: {', '.join(analysis.models)}. The model must "
                "be reachable from the computer it runs on, what it reads is sent "
                "there, and it may not answer the same way twice."
            ),
            "",
        ]
        if any("(ollama)" in model for model in analysis.models):
            said += [
                (
                    "If Ollama is on another computer, set `TALKPIPE_OLLAMA_SERVER_URL` "
                    "to its address wherever this runs."
                ),
                "",
            ]
    # the composer extra brings Ollama's package, but not the others'
    providers = [
        name
        for name in ("openai", "anthropic")
        if any(model.endswith(f"({name})") for model in analysis.models)
    ]
    said += [
        "## How to use it",
        "",
        (
            "It needs Python (from python.org, if the computer has none) and "
            "talkpipe. Once per computer, in a terminal:"
        ),
        "",
        "```",
        f'pip install {early}"talkpipe[{",".join(["composer", *providers])}]"',
        "```",
        "",
    ]
    if analysis.start == "file":
        given_a = "file" if analysis.line[0].name == "readTable" else "folder"
        said += [
            (
                f'**In a small window:** double-click "{title}" in this folder, choose '
                f"your {given_a} and press Run. (`.bat` is for Windows, `.command` for a "
                "Mac, `.sh` for Linux.)"
            ),
            "",
            "**In a terminal**, in this folder:",
            "",
            "```",
            f"python {name}.py your_{given_a} -o result.csv",
            "```",
            "",
        ]
    said += [
        (
            f"**In a Python program or a notebook:** this folder, `{module}`, is a Python "
            "module. Copy it into your project or beside your notebook. Then:"
        ),
        "",
        "```python",
        "import logging",
        "",
        f"from {module} import {name}",
        "",
        "logging.basicConfig()",
        f"items = {called_as(analysis)}",
        "```",
        "",
        (
            "`logging.basicConfig()` makes it say how many items it left out and what it "
            "could not read. `pandas.DataFrame(map(dict, items))` makes a table of the "
            "items."
        ),
        "",
        f"Made with talkpipe {version} on {date.today().isoformat()}.",
        "",
    ]
    return "\n".join(said)


def write_folder(
    analysis: Analysis, folder: Path, version: str, mine: bool = False
) -> Path:
    """Write everything into ``folder``: the function, the user's own steps,
    a page about it, and what to double-click. Returns the function's file.

    ``mine``: the folder stays on this computer, so what is double-clicked can
    name the Python the composer runs on."""
    text, files = analysis_code(analysis)
    folder.mkdir(parents=True, exist_ok=True)
    code = folder / f"{analysis.name}.py"
    code.write_text(text, encoding="utf-8")
    # the folder is a module: it can be copied into a program as it is
    (folder / "__init__.py").write_text(
        f"from .{analysis.name} import {analysis.name}\n\n"
        f'__all__ = ["{analysis.name}"]\n',
        encoding="utf-8",
    )
    if files:
        write_own_steps(files, folder / f"{analysis.name}_steps", examples=mine)
    for file in files_needed(analysis).values():
        if file.resolve() != (folder / file.name).resolve():
            shutil.copy(file, folder)
    (folder / _README).write_text(
        page_text(analysis, version, folder.name, files), encoding="utf-8"
    )
    if analysis.start == "file":
        write_launchers(analysis.name, folder, sys.executable if mine else "")
    note_written(folder)
    return code


def defaults_of(node: Node) -> dict[str, Any]:
    """The settings of a step that have a value without being set."""
    from talkpipe.chatterlang import registry

    component = registry.segment_registry.all.get(node.name)
    made = getattr(component, "_original_func", None)
    if made is None:
        return {}
    return {
        name: p.default
        for name, p in inspect.signature(made).parameters.items()
        if isinstance(p.default, int | float | str) and p.default != ""
    }


def own_step(text: str) -> str:
    """The file of a step taken out with an analysis, as it is written in the
    user's own folder."""
    return re.sub(r"(?m)^(\s*from )\.(\w+ import )", r"\1\2", text)


def write_own_steps(
    files: Iterable[Path], folder: Path, examples: bool = True
) -> list[Path]:
    """Copy the user's own steps, and the ones those use, into a package of
    their own. Two analyses in one program then each have the version they
    were made with. Without ``examples``, the rows kept in them stay behind."""
    every = list(
        dict.fromkeys(f for file in files for f in (file, *files_beside(file)))
    )
    beside = "|".join(re.escape(f.stem) for f in every)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "__init__.py").write_text("", encoding="utf-8")
    for file in every:
        text = file.read_text(encoding="utf-8")
        text = text if examples else without_examples(text)
        text = re.sub(rf"(?m)^(\s*from )({beside})( import )", r"\1.\2\3", text)
        (folder / file.name).write_text(text, encoding="utf-8")
    return every


_README = "README.md"
#: What the composer wrote into a folder, to see what was changed since.
_RECORD = ".composer.json"


def _marks(folder: Path) -> dict[str, str]:
    return {
        str(f.relative_to(folder)): hashlib.sha256(f.read_bytes()).hexdigest()
        for f in sorted([*folder.rglob("*.py"), *folder.glob(_README)])
    }


def note_written(folder: Path) -> None:
    (folder / _RECORD).write_text(json.dumps(_marks(folder)), encoding="utf-8")


def changed_since(folder: Path) -> list[str]:
    """The Python files and the page in ``folder`` that somebody changed after the composer
    wrote them, and that writing it again would undo."""
    if not folder.is_dir():
        return []
    try:
        record = json.loads((folder / _RECORD).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        record = {}
    return [name for name, mark in _marks(folder).items() if record.get(name) != mark]


#: A double click shows no error, and talkpipe may be installed as a tool with
#: a Python of its own, which the first line of its command names.
_FIND_TALKPIPE = """\
PATH="$HOME/.local/bin:$PATH"
if python3 -c "import talkpipe" 2>/dev/null; then
    exec python3 "{name}.py" --window
fi
tool=$(command -v chatterlang_composer)
python=$([ -n "$tool" ] && head -n 1 "$tool" | sed 's/^#! *//')
case "$python" in
    *python*) exec "$python" "{name}.py" --window ;;
esac
echo "talkpipe is not installed on this computer: README.md in this folder says how."
printf "Press Enter to close. "
read -r _
exit 1
"""


def write_launchers(name: str, folder: Path, python: str = "") -> list[Path]:
    """What a double click starts on each system: the small window, with the
    interpreter ``python``, or else the one that is installed there."""
    title = title_of(name).capitalize()
    windows = f'"{python}"' if python else "py"
    unix = f'"{python}"'
    bat = f'@echo off\r\n{windows} "%~dp0{name}.py" --window\r\n'
    bat += "if errorlevel 1 pause\r\n"
    shell = '#!/bin/sh\ncd "$(dirname "$0")" || exit 1\n'
    if python:
        shell += f'exec {unix} "{name}.py" --window\n'
    else:
        shell += _FIND_TALKPIPE.format(name=name)
    found = []
    for ending, text in ((".bat", bat), (".command", shell), (".sh", shell)):
        path = folder / f"{title}{ending}"
        path.write_text(text, encoding="utf-8", newline="")
        path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        found.append(path)
    return found


def compared(mine: Sequence[Row], copy: Sequence[Row], model: bool) -> tuple[bool, str]:
    """Whether the copy did what the composer did, and how to say so. An
    analysis that asks a model may answer differently each time, so there the
    answers that agree are counted."""
    rows = f"{len(copy):,} item{'' if len(copy) == 1 else 's'}"
    if list(mine) == list(copy):
        return True, f"It gave the same {rows} as here."
    if len(mine) != len(copy):
        return False, f"It gave {rows}, and here there were {len(mine):,}."
    names = result_columns([*mine, *copy])
    same = sum(
        all(
            one.get(n) == other.get(n) or answers_agree(one.get(n), other.get(n))
            for n in names
        )
        for one, other in zip(mine, copy, strict=True)
    )
    if model:
        return True, (
            f"{same} of {len(copy)} items agree with the ones here. A model does "
            "not always answer the same way twice."
        )
    return False, f"Only {same} of {len(copy)} items are the same as here."


def new_folder(where: Path, name: str) -> Path:
    """A folder for the analysis that is not there yet, or that an earlier
    copy of the same analysis is in."""
    folder, again = where / name, 2
    while folder.exists() and not (folder / f"{name}.py").exists():
        folder, again = where / f"{name}_{again}", again + 1
    return folder
