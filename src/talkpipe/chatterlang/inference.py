"""Type inference over pipelines, without constructing anything.

Walks a chain of components, or a parsed ChatterLang script, asking each
component class for its signature (:mod:`talkpipe.pipe.signature`) and
threading the item type from one stage to the next. The result is the type
after every stage plus any findings: a segment that cannot work with what it
receives, or might not.

Nothing is instantiated, so this is safe to run on a script whose components
would open databases or resolve models when built.
"""

from __future__ import annotations

import functools
import types
import typing
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from talkpipe.chatterlang import registry
from talkpipe.chatterlang.parsers import (
    ConfigRef,
    ForkNode,
    Identifier,
    InputNode,
    ParsedLoop,
    ParsedPipeline,
    ParsedScript,
    SegmentNode,
    VariableName,
)
from talkpipe.pipe.core import AbstractSource, component_io
from talkpipe.pipe.signature import (
    CONTENT,
    IO,
    STR,
    UNKNOWN,
    UNRESOLVED,
    ContentUnresolved,
    Type,
    check,
    content_as_text,
    content_path,
    substitute,
    union,
)

__all__ = [
    "ChainTypes",
    "ScriptTypes",
    "StageType",
    "TypeIssue",
    "infer_chain",
    "infer_script",
]


@dataclass(frozen=True)
class TypeIssue:
    """A finding about one component in a pipeline.

    ``severity`` is ``"mismatch"`` when the component cannot work with what
    it receives and ``"possible"`` when it might not. ``line`` and ``column``
    are 1-indexed and present when the component came from a parsed script.
    """

    severity: Literal["mismatch", "possible"]
    message: str
    component: str = ""
    param: str | None = None
    line: int | None = None
    column: int | None = None


@dataclass(frozen=True)
class StageType:
    """One source or segment and the type of the items leaving it.

    ``resolved`` maps each parameter given as ``"<content>"`` to the path it
    stands for at this stage; it is ``None`` when the stage has no such
    parameter.
    """

    name: str
    kind: Literal["source", "segment", "variable", "fork"]
    emits: Type
    signature: IO = field(default_factory=IO)
    line: int | None = None
    column: int | None = None
    resolved: Mapping[str, str] | None = None


@dataclass
class ChainTypes:
    """Result of :func:`infer_chain`."""

    stages: list[StageType] = field(default_factory=list)
    issues: list[TypeIssue] = field(default_factory=list)
    output: Type = UNKNOWN


@dataclass
class ScriptTypes:
    """Result of :func:`infer_script`.

    ``stages`` lists every source and segment in script order (fork branches
    inline). ``output`` is what the script's last pipeline emits.
    ``variables`` maps each ``@variable`` to the type of the items stored in
    it when the script ends. ``unresolved`` are the issues (also in
    ``issues``) about a ``"<content>"`` parameter that could not be resolved:
    unlike the others they stop a compile in every ``type_check`` mode.
    ``resolved`` is for the compiler: the paths found, by ``id()`` of the
    segment node. ``plain_content`` are the issues (in ``issues`` as
    ``"possible"``) about the text ``"<content>"`` given for a parameter that
    is not a path: it stays plain text, and this only says so.
    """

    stages: list[StageType] = field(default_factory=list)
    issues: list[TypeIssue] = field(default_factory=list)
    output: Type = UNKNOWN
    variables: dict[str, Type] = field(default_factory=dict)
    unresolved: list[TypeIssue] = field(default_factory=list)
    resolved: dict[int, dict[str, str]] = field(default_factory=dict)
    plain_content: list[TypeIssue] = field(default_factory=list)

    @property
    def mismatches(self) -> list[TypeIssue]:
        return [i for i in self.issues if i.severity == "mismatch"]


def infer_chain(
    stages: Sequence[tuple[type, Mapping[str, Any]] | type],
    input_type: Type = UNKNOWN,
    names: Sequence[str] | None = None,
) -> ChainTypes:
    """Infer types along a chain of component classes and their parameters.

    Each stage is a class, or a ``(class, params)`` pair. A source resets
    the stream to what it emits; a segment is checked against what reaches
    it.
    """
    out = ChainTypes(output=input_type)
    current = input_type
    for index, stage in enumerate(stages):
        cls, params = stage if isinstance(stage, tuple) else (stage, {})
        name = names[index] if names else _display_name(cls)
        params = dict(params)
        is_source = isinstance(cls, type) and issubclass(cls, AbstractSource)
        resolved = None
        if not is_source:
            try:
                resolved, plain = _content_paths(cls, params, current, name)
            except ContentUnresolved as e:
                out.issues.append(TypeIssue("mismatch", str(e), name))
                current = UNKNOWN
                out.stages.append(StageType(name, "segment", current))
                continue
            out.issues.extend(TypeIssue("possible", m, name, k) for k, m in plain)
            params.update(resolved or {})
        signature = component_io(cls, params)
        if not is_source:
            out.issues.extend(_issues(current, signature, name, None))
        current = substitute(signature.emits, UNKNOWN if is_source else current)
        out.stages.append(
            StageType(
                name,
                "source" if is_source else "segment",
                current,
                signature,
                resolved=resolved,
            )
        )
    out.output = current
    return out


def infer_script(
    script: ParsedScript,
    *,
    constants: Mapping[str, Any] | None = None,
    input_type: Type = UNKNOWN,
    variables: Mapping[str, Type] | None = None,
) -> ScriptTypes:
    """Infer types through a parsed ChatterLang script.

    ``constants`` are values known besides the script's own ``CONST``
    definitions (the runtime's constant store). A parameter that names an
    unknown constant leaves its component unknown rather than failing: the
    compiler reports that. So does an unconfigured ``$key`` in a script
    parsed with :func:`talkpipe.chatterlang.parsers.parse_for_analysis`. ``input_type`` is what a script with no source of
    its own is fed. ``variables`` are types of variables set before the
    script runs.
    """
    walker = _Walker({**script.constants, **(constants or {})}, dict(variables or {}))
    walker.script(script, input_type)
    seen: set[tuple[Any, ...]] = set()
    issues: list[TypeIssue] = []
    for issue in walker.issues:
        key = (issue.message, issue.line, issue.column)
        if key not in seen:
            seen.add(key)
            issues.append(issue)
    return ScriptTypes(
        walker.stages,
        issues,
        walker.output,
        walker.env,
        [issue for issue in issues if issue in walker.unresolved],
        walker.resolved,
        [issue for issue in issues if issue in walker.plain_content],
    )


def _display_name(cls: Any) -> str:
    func = getattr(cls, "_original_func", None)
    return str(getattr(func, "__name__", getattr(cls, "__name__", cls)))


def _issues(
    current: Type, signature: IO, name: str, pos: tuple[int, int] | None
) -> list[TypeIssue]:
    line, column = pos if pos else (None, None)
    return [
        TypeIssue(d.severity, d.message, name, d.param, line, column)
        for d in check(current, signature, name)
    ]


def _content_paths(
    cls: Any, params: Mapping[str, Any], current: Type, name: str
) -> tuple[dict[str, str] | None, list[tuple[str, str]]]:
    """The path each ``"<content>"`` path parameter of a segment stands for,
    given the type of the items that reach it (``None`` when it has none),
    and a ``(parameter, note)`` for each other parameter holding that text,
    where it is plain text. Raises ``ContentUnresolved`` when a path
    parameter cannot be resolved."""
    marked = [k for k, v in params.items() if isinstance(v, str) and v == CONTENT]
    if not marked:
        return None, []
    signature = component_io(cls, dict(params))
    resolved: dict[str, str] = {}
    plain: list[tuple[str, str]] = []
    for k in marked:
        path = content_path(current, signature, k, name)
        if path is None:
            plain.append((k, content_as_text(signature, k, name)))
        else:
            resolved[k] = path
    return resolved or None, plain


@functools.cache
def _simple_param_types(cls: Any) -> dict[str, tuple[type, ...]]:
    """The parameters of ``cls`` annotated ``int``, ``float``, ``bool`` or
    ``str``, alone or with ``| None``, and those annotated as a number,
    ``int | float``. Anything else is left out."""
    target = getattr(cls, "_original_func", None) or getattr(cls, "__init__", None)
    try:
        hints = typing.get_type_hints(target)
    except Exception:  # an annotation that cannot be evaluated here
        return {}
    simple: dict[str, tuple[type, ...]] = {}
    for name, hint in hints.items():
        members = [hint]
        if typing.get_origin(hint) in (typing.Union, types.UnionType):
            members = [m for m in typing.get_args(hint) if m is not type(None)]
        if (len(members) == 1 and members[0] in (int, float, bool, str)) or set(
            members
        ) == {int, float}:
            simple[name] = tuple(members)
    return simple


_BOOL_WORDS = frozenset({"true", "yes", "on", "1"})
_FALSE_WORDS = frozenset({"false", "no", "off", "0"})


def _literal_fits(value: Any, expected: type) -> bool:
    """False only for a quoted string that cannot be the number or boolean
    its parameter is declared as. ``"false"`` is one: any text counts as true.

    Everything else passes. A number where text is declared, or text that
    reads as a number, may well be converted by the component, and a
    configured ``$key`` has become its value by now and is often text.
    """
    if not isinstance(value, str) or expected is str:
        return True
    text = value.strip().lower()
    if expected is bool:
        return text in _BOOL_WORDS
    try:
        float(text)
    except ValueError:
        return False
    return True


def _param_issues(
    cls: Any, raw: Mapping[Any, Any], name: str, pos: tuple[int, int] | None
) -> list[TypeIssue]:
    """Literal parameter values that cannot be what the parameter declares.

    Only the values written in the script are looked at: a constant, a
    ``@variable``, a list and an unconfigured ``$key`` are not literals.
    """
    try:
        declared = _simple_param_types(cls)
    except TypeError:  # an unhashable component
        return []
    line, column = pos if pos else (None, None)
    found = []
    for key, value in raw.items():
        expected = declared.get(str(key))
        if expected is None or _literal_fits(value, expected[0]):
            continue
        hint = ""
        if expected == (bool,) and value.strip().lower() in _FALSE_WORDS:
            hint = " Text in quotes counts as true: write false."
        found.append(
            TypeIssue(
                "mismatch",
                f"{name}: parameter {key} expects "
                f"{' or '.join(t.__name__ for t in expected)}, "
                f'but got "{value}".{hint}',
                name,
                str(key),
                line,
                column,
            )
        )
    return found


class _Walker:
    def __init__(self, constants: dict[str, Any], env: dict[str, Type]) -> None:
        self.constants = constants
        self.env = env
        self.stages: list[StageType] = []
        self.issues: list[TypeIssue] = []
        self.output: Type = UNKNOWN
        self.unresolved: list[TypeIssue] = []
        self.resolved: dict[int, dict[str, str]] = {}
        self.plain_content: list[TypeIssue] = []
        self._record = True

    # -- parameters --------------------------------------------------------

    def _value(self, value: Any) -> Any:
        if isinstance(value, Identifier):
            if value.name in self.constants:
                return self._value(self.constants[value.name])
            return UNRESOLVED
        if isinstance(value, ConfigRef):  # a $key with no value on this machine
            return UNRESOLVED
        if isinstance(value, list):
            return [self._value(v) for v in value]
        return value

    def _params(self, params: Mapping[Any, Any]) -> dict[str, Any]:
        return {str(k): self._value(v) for k, v in params.items()}

    # -- lookups -----------------------------------------------------------

    @staticmethod
    def _lookup(reg: Any, name: str) -> Any:
        try:
            return reg.get(name)
        except Exception:  # unknown names are the compiler's to report
            return None

    def _add(self, stage: StageType) -> None:
        if self._record:
            self.stages.append(stage)

    # -- structure ---------------------------------------------------------

    def script(self, script: ParsedScript, input_type: Type) -> None:
        items = list(script.pipelines)
        pending = [p for p in items if isinstance(p, ParsedPipeline) and p.fork_source]
        forks: dict[str, list[Type]] = {}
        producers: dict[str, int] = {}
        for item in items:
            if isinstance(item, ParsedPipeline) and item.fork_target:
                producers[item.fork_target] = producers.get(item.fork_target, 0) + 1

        first = True
        for item in items:
            if isinstance(item, ParsedLoop):
                self.loop(item)
                first = False
                continue
            if item.fork_source:
                continue
            feed = input_type if first else UNKNOWN
            first = False
            self._finish(item, self.pipeline(item, feed), forks)

        # Consumers of a named fork receive what all of its producers emit.
        # A consumer may feed another fork, so keep going until none is ready.
        progressed = True
        while pending and progressed:
            progressed = False
            for item in list(pending):
                name = item.fork_source or ""
                if len(forks.get(name, [])) < producers.get(name, 0):
                    continue
                pending.remove(item)
                progressed = True
                feed = union(*forks[name]) if forks.get(name) else UNKNOWN
                self._finish(item, self.pipeline(item, feed), forks)
        for item in pending:  # a cycle, or a fork nothing produces into
            self._finish(item, self.pipeline(item, UNKNOWN), forks)

    def _finish(
        self, item: ParsedPipeline, emitted: Type, forks: dict[str, list[Type]]
    ) -> None:
        if item.fork_target:
            forks.setdefault(item.fork_target, []).append(emitted)
        self.output = emitted

    def loop(self, loop: ParsedLoop) -> None:
        # No stream crosses an iteration, only variables. Walk the body once
        # for real, then once more against the variables it left behind; a
        # variable still changing is widened to unknown.
        body = loop.pipelines
        script = body if isinstance(body, ParsedScript) else ParsedScript(list(body))
        self.script(script, UNKNOWN)
        after_first = dict(self.env)
        recording, self._record = self._record, False
        try:
            self.script(script, UNKNOWN)
        finally:
            self._record = recording
        for name, value in list(self.env.items()):
            if after_first.get(name) != value:
                self.env[name] = UNKNOWN

    def pipeline(self, pipe: ParsedPipeline, current: Type) -> Type:
        if pipe.input_node is not None:
            current = self.source(pipe.input_node)
        for transform in pipe.transforms:
            if isinstance(transform, VariableName):
                self.env[transform.name] = current
                self._add(StageType(f"@{transform.name}", "variable", current))
            elif isinstance(transform, ForkNode):
                branches = [self.pipeline(b, current) for b in transform.branches]
                current = union(*branches) if branches else UNKNOWN
                line, column = transform.pos if transform.pos else (None, None)
                self._add(StageType("fork", "fork", current, IO(), line, column))
            elif isinstance(transform, SegmentNode):
                current = self.segment(transform, current)
        return current

    def source(self, node: InputNode) -> Type:
        line, column = node.pos if node.pos else (None, None)
        if isinstance(node.source, str):
            self._add(StageType("echo", "source", STR, IO(emits=STR), line, column))
            return STR
        if isinstance(node.source, VariableName):
            emitted = self.env.get(node.source.name, UNKNOWN)
            self._add(
                StageType(
                    f"@{node.source.name}", "variable", emitted, IO(), line, column
                )
            )
            return emitted
        name = node.source.name
        cls = self._lookup(registry.input_registry, name)
        signature = (
            IO() if cls is None else component_io(cls, self._params(node.params))
        )
        if cls is not None:
            self.issues.extend(_param_issues(cls, node.params, name, node.pos))
        emitted = substitute(signature.emits, UNKNOWN)
        self._add(StageType(name, "source", emitted, signature, line, column))
        return emitted

    def segment(self, node: SegmentNode, current: Type) -> Type:
        name = node.operation.name
        line, column = node.pos if node.pos else (None, None)
        cls = self._lookup(registry.segment_registry, name)
        if cls is None:
            self._add(StageType(name, "segment", UNKNOWN, IO(), line, column))
            return UNKNOWN
        params = self._params(node.params)
        try:
            found, plain = _content_paths(cls, params, current, name)
            resolved = found or {}
            # A loop body is walked twice, but the segment is built once.
            earlier = self.resolved.setdefault(id(node), resolved) if resolved else {}
            for param, path in resolved.items():
                if earlier[param] != path:
                    raise ContentUnresolved(
                        f'{name}: {param}="{CONTENT}" could not be resolved: it '
                        f"stands for '{earlier[param]}' on the first pass of the "
                        f"loop and '{path}' on a later one. Name the field "
                        f'explicitly instead ({param}="...").'
                    )
        except ContentUnresolved as e:
            issue = TypeIssue("mismatch", str(e), name, None, line, column)
            self.issues.append(issue)
            self.unresolved.append(issue)
            self._add(StageType(name, "segment", UNKNOWN, IO(), line, column))
            return UNKNOWN
        for param, note in plain:
            said = TypeIssue("possible", note, name, param, line, column)
            self.issues.append(said)
            self.plain_content.append(said)
        params.update(resolved)
        signature = component_io(cls, params)
        self.issues.extend(_issues(current, signature, name, node.pos))
        self.issues.extend(_param_issues(cls, node.params, name, node.pos))
        emitted = substitute(signature.emits, current)
        self._note_variable(cls, params, emitted)
        self._add(
            StageType(
                name, "segment", emitted, signature, line, column, resolved or None
            )
        )
        return emitted

    def _note_variable(self, cls: Any, params: dict[str, Any], emitted: Type) -> None:
        """``accum[variable="x"]`` appends what passes through it to ``@x``."""
        param = getattr(cls, "_accumulates_into", None)
        if not isinstance(param, str):
            return
        target = params.get(param)
        name = target.name if isinstance(target, VariableName) else target
        if isinstance(name, str) and name:
            known = self.env.get(name)
            self.env[name] = emitted if known is None else union(known, emitted)
