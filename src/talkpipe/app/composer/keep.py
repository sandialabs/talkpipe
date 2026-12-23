"""Keeping steps as one step of the user's own: a Python file written from
the drawing, and the drawing read back from it. No Qt.

There is no second copy. The file holds a talkpipe segment whose body is the
steps, joined with ``|``, and that is what the composer draws when the step
is opened::

    @register_segment("strong_specimens")
    @segment()
    def strong_specimens(items, limit: Annotated[float, "…"] = 1000):
        \"\"\"Specimens above the limit, averaged by heat treatment.\"\"\"
        steps = (
            keepWhere(field="Yield MPa", compare=">", value=limit)
            | summarizeBy(by="Heat treatment", value="Yield MPa")
        )
        yield from steps(items)

It is an ordinary module: another program imports it, a person or a coding
agent edits it, git keeps it. One edited beyond a line of steps still works
in a workflow; the composer then shows its code instead of a drawing.
"""

from __future__ import annotations

import ast
import hashlib
import json
import keyword
import re
import tokenize
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from importlib import import_module
from io import StringIO
from pathlib import Path
from typing import Any

from talkpipe.app.composer.components import modules
from talkpipe.app.composer.model import Node, Workflow
from talkpipe.app.composer.pipe_form import (
    Imports,
    NoPipeForm,
    call_text,
    files_beside,
    literal,
)
from talkpipe.app.composer.purposes import title_of
from talkpipe.app.composer.script import Reference


class CannotKeep(ValueError):
    """Why steps cannot be kept as one, for the user."""


@dataclass
class Setting:
    """A parameter of one of the steps that the kept step has as its own."""

    #: The setting's name, and the step and parameter it fills.
    name: str
    step: str
    param: str
    value: Any
    about: str = ""


@dataclass
class Checked:
    """How many answers were right when the step was last checked, and what
    exactly was checked."""

    right: int
    of: int
    guessing: int
    data: str
    date: str
    model: str = ""
    fingerprint: str = ""

    @property
    def text(self) -> str:
        said = f"{self.right} of {self.of} right on {self.data} (plain guessing "
        said += f"{self.guessing})"
        return f"{said}{', ' + self.model if self.model else ''}, {self.date}"


@dataclass
class KeptStep:
    name: str
    about: str = ""
    workflow: Workflow = field(default_factory=Workflow)
    settings: list[Setting] = field(default_factory=list)
    examples: list[dict[str, Any]] = field(default_factory=list)
    checked: Checked | None = None
    #: The code has changed since ``checked``.
    changed: bool = False
    #: The type of what it passes on, as its annotation says.
    gives: str = "Any"
    #: Why the file can no longer be drawn; empty when it can.
    not_drawn: str = ""


def python_name(text: str) -> str:
    """``text`` as a Python name: "Strong specimens" → ``strong_specimens``."""
    name = re.sub(r"\W+", "_", text.strip()).strip("_").lower()
    if not name:
        return ""
    if name[0].isdigit() or keyword.iskeyword(name):
        name = f"step_{name}"
    return name


def steps_to_keep(workflow: Workflow, chosen: Iterable[str]) -> list[Node]:
    """The steps ``chosen``, in order, that can become one step. A source
    among them is left out: a kept step is given rows, so that it works on
    the next file too. Raises :class:`CannotKeep`."""
    wanted = set(chosen)
    nodes = [workflow.nodes[i] for i in wanted if i in workflow.nodes]
    if workflow.loops.keys() & wanted or any(n.kind == "variable" for n in nodes):
        raise CannotKeep(
            "A loop or a variable cannot go into a step of your own: they "
            "belong to the whole workflow."
        )
    if any(n.kind == "fork" for n in nodes):
        raise CannotKeep(
            "A fork cannot go into a step of your own yet. Keep what is in one "
            "of its branches instead."
        )
    nodes = [n for n in nodes if n.kind != "source"]
    if not nodes:
        raise CannotKeep("Choose at least one step that works on items.")
    ids = {n.id for n in nodes}
    first = [n for n in nodes if not ids & set(workflow.inputs_of(n.id))]
    line = [n for n in workflow.chain_from(first[0].id) if n.id in ids]
    if len(first) != 1 or len(line) != len(nodes):
        raise CannotKeep(
            "The steps must follow one another with none left out between them."
        )
    return line


def write_step(
    name: str,
    about: str,
    line: Sequence[Node],
    settings: Sequence[Setting] = (),
    examples: Sequence[dict[str, Any]] = (),
    checked: Checked | None = None,
    gives: str = "Any",
    into: str = "",
) -> str:
    """The Python file of a step of the user's own. ``gives`` is the type of
    what it passes on, which tells what can follow it. Steps of the user's own
    among ``line`` are imported from their files, which lie beside this one.

    ``into`` is the file as it is now: only what the drawing stands for is
    written anew in it, and everything else in it stays."""
    imports = Imports(beside=True)
    imports.name("collections.abc", "Iterable")
    imports.name("collections.abc", "Iterator")
    imports.name("typing", "Any")
    imports.name("talkpipe.chatterlang.registry", "register_segment")
    imports.name("talkpipe.pipe.core", "segment")
    if settings:
        imports.name("typing", "Annotated")
    calls = []
    for node in line:
        own = {s.param: s.name for s in settings if s.step == node.id}
        if any(isinstance(v, Reference) for v in node.params.values()):
            raise CannotKeep(
                f"{title_of(node.name)} reads a setting from your configuration "
                "($…) or a variable (@…). Type the value itself to keep the step."
            )
        try:
            calls.append(call_text(node, imports, own))
        except NoPipeForm as e:
            raise CannotKeep(f"It cannot be written as Python: {e}.") from e
    settings = one_each(settings)
    parameters = "".join(
        f"    {s.name}: Annotated[{type(s.value).__name__}, "
        f"{literal(s.about or s.param)}] = {literal(s.value)},\n"
        for s in settings
    )
    # a quote or a backslash in what the user wrote must not end the text
    said = about.strip().replace("\\", "\\\\").replace('"""', '\\"\\"\\"')
    said = said or f"{title_of(name).capitalize()}."
    if said.endswith('"'):
        said += " "
    body = "\n        | ".join(calls)
    text = (
        f'"""A talkpipe step: {title_of(name)}.\n\n'
        f"In Python:       from {name} import {name}\n"
        f"In ChatterLang:  | {name}\n"
        '"""\n\n'
        + "\n".join(imports.lines())
        + f'\n\n\n@register_segment("{name}")\n@segment()\n'
        f"def {name}(\n    items: Iterable[Any],\n{parameters}) -> Iterator[{gives}]:\n"
        f'    """{said}"""\n'
        f"    steps = (\n        {body}\n    )\n    yield from steps(items)\n"
    )
    for file in imports.files:
        if name in (file.stem, *(f.stem for f in files_beside(file))):
            raise CannotKeep(f"{title_of(file.stem)} uses {title_of(name)} itself.")
    folder = imports.files[0].parent if imports.files else None
    if into:
        text = _merged(into, text)
    elif examples:
        rows = ",\n    ".join(literal(row) for row in examples)
        text += f"\n\n#: Items to try it on.\nEXAMPLES = [\n    {rows},\n]\n"
    if checked is not None:
        # one done before the last change keeps the mark of what was checked
        mark = checked.fingerprint or fingerprint(text, folder)
        text = _with_checked(text, replace(checked, fingerprint=mark))
    return text


def one_each(settings: Sequence[Setting]) -> list[Setting]:
    """The settings by name. Several steps may share one, if it is the same
    for all of them; raises :class:`CannotKeep` when it is not."""
    found: dict[str, Setting] = {}
    for setting in settings:
        first = found.setdefault(setting.name, setting)
        if first.value != setting.value:
            raise CannotKeep(
                f"Two settings are called {setting.name}, and one is "
                f"{first.value!r}, the other {setting.value!r}."
            )
        if setting.about and not first.about:
            found[setting.name] = setting
    return list(found.values())


def _with_checked(text: str, checked: Checked) -> str:
    rows = ",\n    ".join(
        f"{literal(k)}: {literal(v)}" for k, v in vars(checked).items()
    )
    said = f"CHECKED = {{\n    {rows},\n}}\n"
    for statement in ast.parse(text).body:
        if isinstance(statement, ast.Assign) and ast.unparse(statement.targets[0]) == (
            "CHECKED"
        ):
            return _spliced(text, [(statement.lineno, statement.end_lineno, said)])
    return (
        text + "\n\n#: How it did when it was last checked. The fingerprint is of the\n"
        "#: function above and the steps it uses: when they differ, it has not been\n"
        f"#: checked since.\n{said}"
    )


def _spliced(text: str, changes: Sequence[tuple[int, int | None, str]]) -> str:
    """``text`` with lines from-to (counted from 1, both included) replaced."""
    lines = text.splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    for start, end, new in sorted(changes, reverse=True):
        lines[start - 1 : end or start] = [new]
    return "".join(lines)


def _merged(old: str, new: str) -> str:
    """The file ``old`` with what the drawing stands for taken from ``new``:
    the settings, the line of steps, and the imports those need."""
    trees = ast.parse(old), ast.parse(new)
    functions = [_function(tree) for tree in trees]
    was, now = functions
    if was is None or now is None:  # nothing in it to keep
        return new
    lines = new.splitlines(keepends=True)
    changes: list[tuple[int, int | None, str]] = []
    for find in (_signature, _steps):
        start, end = find(was)
        first, last = find(now)
        changes.append((start, end, "".join(lines[first - 1 : last])))
        for token in tokenize.generate_tokens(StringIO(old).readline):
            if token.type == tokenize.COMMENT and start <= token.start[0] <= end:
                raise CannotKeep(
                    f'The file has a note between its steps ("{token.string}"), '
                    "which saving the drawing would delete. Move the note above "
                    "the line that starts with steps =, or change the file itself."
                )
    needed, there = _imported(trees[1]), _imported(trees[0])
    missing = [name for name in needed if name not in there]
    # an import that only the old line of steps needed goes with it
    used = {n.id for n in ast.walk(was) if isinstance(n, ast.Name)}
    text = _spliced(old, changes)
    tree = ast.parse(text)
    still = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    changes, last_import = [], 0
    for statement in tree.body:
        if isinstance(statement, ast.Import | ast.ImportFrom):
            last_import = statement.end_lineno or statement.lineno
        if isinstance(statement, ast.ImportFrom):
            names = [
                a
                for a in statement.names
                if (local := a.asname or a.name) in still or local not in used
            ]
            if len(names) < len(statement.names):
                left = ast.unparse(
                    ast.ImportFrom(statement.module, names, statement.level)
                )
                changes.append(
                    (
                        statement.lineno,
                        statement.end_lineno,
                        f"{left}\n" if names else "",
                    )
                )
    if missing:
        added = "".join(
            f"from {module} import {name}{f' as {local}' if local != name else ''}\n"
            for module, name, local in missing
        )
        at = last_import + 1
        kept_line = [*text.splitlines(keepends=True), "\n"][at - 1]
        changes.append((at, at, added + kept_line))
    return _spliced(text, changes)


def without_examples(text: str) -> str:
    """The file of a step without the rows of the user's kept in it."""
    for statement in ast.parse(text).body:
        if isinstance(statement, ast.Assign) and ast.unparse(statement.targets[0]) == (
            "EXAMPLES"
        ):
            return _spliced(
                text, [(statement.lineno, statement.end_lineno, "EXAMPLES = []\n")]
            )
    return text


def _signature(function: ast.FunctionDef) -> tuple[int, int]:
    return function.lineno, function.body[0].lineno - 1


def _steps(function: ast.FunctionDef) -> tuple[int, int]:
    for statement in function.body:
        if isinstance(statement, ast.Assign):
            return statement.lineno, statement.end_lineno or statement.lineno
    raise CannotKeep("Its file has been changed: open the step again.")


def _imported(tree: ast.Module) -> list[tuple[str, str, str]]:
    return [
        (statement.module or "", alias.name, alias.asname or alias.name)
        for statement in tree.body
        if isinstance(statement, ast.ImportFrom)
        for alias in statement.names
    ]


def fingerprint(text: str, folder: Path | None = None) -> str:
    """What identifies the function a step's file defines: its steps, settings
    and their defaults, whatever its layout and documentation; and the steps
    of the user's own in ``folder`` that it uses."""
    tree = ast.parse(text)
    function = _function(tree)
    if function is None:
        return ""
    if ast.get_docstring(function) is not None:
        function.body = function.body[1:]
    whole = ast.dump(function)
    for module in sorted({m for m, _, _ in _imported(tree)}) if folder else ():
        file = folder / f"{module}.py" if folder else Path()
        if module and file.is_file():
            whole += file.read_text(encoding="utf-8")
    return hashlib.sha256(whole.encode()).hexdigest()[:12]


def _function(tree: ast.Module) -> ast.FunctionDef | None:
    """The function registered as a segment."""
    for statement in tree.body:
        if isinstance(statement, ast.FunctionDef):
            for decorator in statement.decorator_list:
                called = decorator.func if isinstance(decorator, ast.Call) else None
                if isinstance(called, ast.Name) and called.id == "register_segment":
                    return statement
    return None


class _NotDrawn(Exception):
    pass


def _registered(module: str, attribute: str) -> str:
    """The name in ChatterLang of the segment ``module.attribute``."""
    from talkpipe.chatterlang import registry

    for own in modules():  # the user's own are loaded under another name
        if Path(own.path).stem == module:
            for (kind, name), found in own.provides.items():
                made = getattr(found, "_original_func", found)
                if kind == "segment" and made.__name__ == attribute:
                    return name
    try:
        component = getattr(import_module(module), attribute, None)
    except ImportError:
        raise _NotDrawn(f"it uses {module}, which is not loaded") from None
    for name, found in registry.segment_registry.all.items():
        if found is component:
            return str(name)
    raise _NotDrawn(f"{attribute} is not a step")


def _pieces(expression: ast.expr) -> list[ast.expr]:
    if isinstance(expression, ast.BinOp) and isinstance(expression.op, ast.BitOr):
        return [*_pieces(expression.left), *_pieces(expression.right)]
    return [expression]


def _draw(function: ast.FunctionDef, tree: ast.Module, step: KeptStep) -> None:
    body = function.body[1:] if ast.get_docstring(function) else function.body
    match body:
        case [
            ast.Assign(targets=[ast.Name(id="steps")], value=expression),
            ast.Expr(
                value=ast.YieldFrom(
                    value=ast.Call(func=ast.Name(id="steps"), args=[ast.Name()])
                )
            ),
        ]:
            pass
        case _:
            raise _NotDrawn("it does more than pass items through a line of steps")
    imported = {
        alias.asname or alias.name: (statement.module or "", alias.name)
        for statement in tree.body
        if isinstance(statement, ast.ImportFrom)
        for alias in statement.names
    }
    defaults: dict[str, tuple[Any, str]] = {}
    arguments = function.args.args[1:]
    for argument, default in zip(arguments, function.args.defaults, strict=False):
        note = argument.annotation
        about = ""
        if isinstance(note, ast.Subscript) and isinstance(note.slice, ast.Tuple):
            texts = [e for e in note.slice.elts if isinstance(e, ast.Constant)]
            about = str(texts[0].value) if texts else ""
        try:
            defaults[argument.arg] = (ast.literal_eval(default), about)
        except ValueError:
            raise _NotDrawn(f"the default of {argument.arg} is worked out") from None
    previous = None
    for index, piece in enumerate(_pieces(expression)):
        if (
            not isinstance(piece, ast.Call)
            or not isinstance(piece.func, ast.Name)
            or piece.func.id not in imported
            or piece.args
        ):
            raise _NotDrawn("one of its steps is written in a way that has no box")
        name = _registered(*imported[piece.func.id])
        node = step.workflow.add(name, "segment", x=40.0 + 280.0 * index, y=40.0)
        for given in piece.keywords:
            if given.arg is None:
                raise _NotDrawn("one of its steps is given settings as **")
            if isinstance(given.value, ast.Name) and given.value.id in defaults:
                value, about = defaults[given.value.id]
                step.settings.append(
                    Setting(given.value.id, node.id, given.arg, value, about)
                )
            else:
                try:
                    value = ast.literal_eval(given.value)
                except ValueError:
                    raise _NotDrawn(f"{given.arg} is worked out in code") from None
            node.params[given.arg] = value
        if previous is not None:
            step.workflow.connect(previous.id, node.id)
        previous = node


def read_step(text: str, folder: Path | None = None) -> KeptStep:
    """A kept step from its file, which lies in ``folder``. ``not_drawn`` says why when the code no
    longer is a line of steps; its name and documentation are read anyway."""
    try:
        tree = ast.parse(text)
    except SyntaxError as e:
        return KeptStep("", not_drawn=f"line {e.lineno} is not Python")
    function = _function(tree)
    if function is None:
        return KeptStep("", not_drawn="it does not define a step")
    step = KeptStep(function.name, ast.get_docstring(function) or "")
    if isinstance(function.returns, ast.Subscript):
        step.gives = ast.unparse(function.returns.slice)
    for statement in tree.body:
        if isinstance(statement, ast.Assign) and isinstance(
            statement.targets[0], ast.Name
        ):
            named = statement.targets[0].id
            try:
                value = ast.literal_eval(statement.value)
            except ValueError:
                continue
            if named == "EXAMPLES" and isinstance(value, list):
                step.examples = value
            elif named == "CHECKED" and isinstance(value, dict):
                try:
                    step.checked = Checked(**value)
                except TypeError:
                    continue
    if step.checked is not None:
        step.changed = step.checked.fingerprint != fingerprint(text, folder)
    try:
        _draw(function, tree, step)
    except (_NotDrawn, ImportError) as e:
        step.workflow, step.settings, step.not_drawn = Workflow(), [], str(e)
    return step


def uses_of(name: str, files: Iterable[str | Path]) -> list[Path]:
    """Which of the workflow files ``files`` use the step ``name``."""
    found = []
    for file in dict.fromkeys(map(Path, files)):
        try:
            saved = json.loads(file.read_text(encoding="utf-8"))
            nodes = saved.get("nodes", [])
        except (OSError, ValueError, AttributeError):
            continue
        if any(isinstance(n, dict) and n.get("name") == name for n in nodes):
            found.append(file)
    return found


def settings_offered(line: Sequence[Node]) -> list[Setting]:
    """Every value set on the steps, as a setting the kept step could have."""
    found: list[Setting] = []
    taken = {"items"}
    for node in line:
        for param, value in node.params.items():
            if value is None or isinstance(value, Reference):
                continue
            name = python_name(param)
            if name in taken:
                name = python_name(f"{node.name}_{param}")
            base, again = name, 2
            while name in taken:
                name, again = f"{base}_{again}", again + 1
            taken.add(name)
            found.append(Setting(name, node.id, param, value))
    return found


def whole_line(workflow: Workflow) -> list[str]:
    """The steps offered when none are chosen: the first pipeline's, without
    what only shows or saves at its end."""
    chains = workflow.chains()
    line = [n for n in chains[0] if n.kind != "source"] if chains else []
    while line and line[-1].name in (
        "print",
        "diagPrint",
        "showTable",
        "compareAnswers",
    ):
        line.pop()
    return [n.id for n in line]
