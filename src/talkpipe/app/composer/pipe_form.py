"""Steps as Python source: calls of talkpipe's pipe API joined with ``|``.
No Qt."""

from __future__ import annotations

import ast
import builtins
import keyword
import re
import sys
from collections.abc import Mapping
from importlib import import_module
from pathlib import Path
from typing import Any

from talkpipe.app.composer.model import Node, Run, branches_at
from talkpipe.app.composer.script import Reference

CONFIG_KEY = re.compile(r"\$([A-Za-z][A-Za-z0-9_]*)")
VARIABLE = re.compile(r"@[A-Za-z_][A-Za-z0-9_]*")
_BUILTINS = frozenset(dir(builtins))
#: What talkpipe.pipe.fork.fork takes besides the mode.
_FORK_OPTIONS = {"max_queue_size", "num_threads"}


class NoPipeForm(Exception):
    """Why the workflow cannot be written with the pipe API alone."""


class Imports:
    """The names the generated code imports, each under a name of its own."""

    def __init__(self, beside: bool = False, package: str = "") -> None:
        self.names: dict[tuple[str, str], str] = {}
        #: The files of the user's own components will lie beside the code, in
        #: the folder ``package`` when that is given: import from them.
        #: ``files`` are the ones that takes.
        self.beside = beside
        self.package = package
        self.files: list[Path] = []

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
        stems = {f.stem for f in self.files} if self.package else set()
        self._from_files = {k: v for k, v in self.names.items() if k[0] in stems}
        for (module, attribute), local in self.names.items():
            if module in stems:
                continue
            by_module.setdefault(module, []).append(
                attribute if local == attribute else f"{attribute} as {local}"
            )
        python: list[str] = []
        others: list[str] = []
        for module, names in sorted(by_module.items()):
            ours = module.partition(".")[0] not in sys.stdlib_module_names
            (others if ours else python).append(
                f"from {module} import {', '.join(sorted(names))}"
            )
        # Python's own first, as a formatter would have them
        return [*python, *([""] if python and others else []), *others, *self._own()]

    def _own(self) -> list[str]:
        """The imports from ``package``. It is found beside the file, whether
        that is a program or part of a package itself."""
        if not self.package or not self.files:
            return []
        lines = [
            f"from {{}}{self.package}.{module} import "
            + (attribute if local == attribute else f"{attribute} as {local}")
            for (module, attribute), local in sorted(self._from_files.items())
        ]
        return [
            "",
            "try:  # the steps that go with this file, in the folder beside it",
            *(f"    {line.format('.')}" for line in lines),
            "except ImportError:",
            *(f"    {line.format('')}" for line in lines),
        ]


def files_beside(file: Path) -> list[Path]:
    """The Python files in the same folder that ``file`` imports, and the ones
    those import."""
    found: list[Path] = []
    todo = [file]
    while todo:
        at = todo.pop()
        try:
            tree = ast.parse(at.read_text(encoding="utf-8"))
        except (OSError, SyntaxError, UnicodeDecodeError):
            continue
        names = []
        for statement in ast.walk(tree):
            if isinstance(statement, ast.ImportFrom):
                names.append(statement.module or "")
            elif isinstance(statement, ast.Import):
                names += [alias.name for alias in statement.names]
        for name in names:
            path = file.parent / f"{name}.py"
            if name and path != file and path not in found and path.is_file():
                found.append(path)
                todo.append(path)
    return found


def _own_file(kind: str, name: str) -> Path | None:
    from talkpipe.app.composer import components

    for module in components.modules():
        if (kind, name) in module.provides:
            return Path(module.path).expanduser()
    return None


def _location(node: Node, imports: Imports) -> tuple[str, str]:
    """The module and name a step's component is imported from."""
    from talkpipe.chatterlang import registry

    found = (
        registry.input_registry if node.kind == "source" else registry.segment_registry
    )
    component = found.all.get(node.name)
    if component is None:
        raise NoPipeForm(f"{node.name} is not installed here")
    own = _own_file(node.kind, node.name) if imports.beside else None
    if own is not None:
        defined = getattr(component, "_original_func", component)
        name = str(defined.__name__)
        if not own.stem.isidentifier() or own.stem in sys.stdlib_module_names:
            raise NoPipeForm(f"{own.name} cannot be imported under that name")
        if own not in imports.files:
            imports.files.append(own)
        return own.stem, name
    candidates = [(component.__module__, component.__qualname__)]
    defined = getattr(component, "_original_func", None)
    if defined is not None:
        candidates.append((defined.__module__, defined.__name__))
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
    raise NoPipeForm(f"{node.name} cannot be imported by name")


def _value(value: Any, imports: Imports) -> str:
    """A parameter's value as Python source."""
    if isinstance(value, Reference):
        if key := CONFIG_KEY.fullmatch(value):
            imports.name("talkpipe.util.config", "get_config")
            return f"config[{key.group(1)!r}]"
        if VARIABLE.fullmatch(value):
            raise NoPipeForm("a parameter reads a variable")
        try:
            return repr(ast.literal_eval(value))
        except (ValueError, SyntaxError):
            raise NoPipeForm("a parameter holds a list ChatterLang reads") from None
    if value == "<content>":
        raise NoPipeForm('a parameter is "<content>", which ChatterLang resolves')
    return literal(value)


def literal(value: Any) -> str:
    """``value`` as Python source, laid out as a formatter would leave it."""
    if isinstance(value, dict):
        inside = ", ".join(f"{literal(k)}: {literal(v)}" for k, v in value.items())
        return f"{{{inside}}}"
    if isinstance(value, str) and "'" not in repr(value)[1:-1]:
        text = repr(value)
        if '"' not in text:
            return f'"{text[1:-1]}"'
    return repr(value)


def call_text(
    node: Node, imports: Imports, own: Mapping[str, str] | None = None
) -> str:
    """A step as Python calls it, importing what that needs. ``own`` names the
    variable to pass for a parameter instead of its value."""
    local = imports.name(*_location(node, imports))
    own = own or {}
    arguments = ", ".join(
        f"{name}={own.get(name) or _value(value, imports)}"
        for name, value in node.params.items()
        if value is not None
    )
    return f"{local}({arguments})"


def _fork(node: Node, branches: list[Run], imports: Imports, indent: str) -> str:
    fork = imports.name("talkpipe.pipe.fork", "fork")
    mode = imports.name("talkpipe.pipe.fork", "ForkMode")
    options = {k: v for k, v in node.params.items() if v is not None}
    # ChatterLang's fork broadcasts unless told otherwise
    chosen = str(options.pop("mode", "broadcast")).upper()
    if chosen not in ("BROADCAST", "ROUND_ROBIN") or set(options) - _FORK_OPTIONS:
        raise NoPipeForm("the fork has options the pipe API does not take")
    inner = indent + "    "
    lines = [f"{fork}("]
    lines += [f"{inner}{expression(branch, imports, inner)}," for branch in branches]
    lines.append(f"{inner}mode={mode}.{chosen},")
    lines += [f"{inner}{k}={_value(v, imports)}," for k, v in options.items()]
    lines.append(f"{indent})")
    return "\n".join(lines)


def expression(run: Run, imports: Imports, indent: str) -> str:
    """A run of steps as one ``a(...) | b(...)`` expression."""
    parts: list[str] = []
    for index, entry in enumerate(run):
        if isinstance(entry, list):
            continue
        if entry.kind == "variable":
            raise NoPipeForm("it uses variables")
        if entry.kind == "fork":
            parts.append(_fork(entry, branches_at(run, index), imports, indent))
        else:
            parts.append(call_text(entry, imports))
    return f"\n{indent}| ".join(parts)
