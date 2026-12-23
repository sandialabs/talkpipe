"""Turning a workflow into a ChatterLang script, and text into values.

Each step is written on its own line, so a line number reported by
talkpipe's type check identifies the step it is about. A fork is written
inline, ``| fork(`` on the fork's line, then each branch a step per line,
then ``)`` on a line of its own.
"""

from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass, field
from typing import Any

from talkpipe.app.composer.model import (
    Loop,
    Node,
    Run,
    Workflow,
    branches_at,
    flatten,
)

_NUMBER = re.compile(r"-?\d+(\.\d+)?")
_REFERENCE = re.compile(r"[@$][A-Za-z_][A-Za-z0-9_]*|\[.*\]", re.S)

#: Stands in for ``$`` while talkpipe parses, so a configuration key is kept
#: as written instead of being replaced by its value on this machine (or
#: refused because this machine does not define it).
CONFIG_MARK = "\u0001config:"
_TOKEN = re.compile(
    r'"(?:[^"]|"")*"' r"|'(?:[^']|'')*'" r"|\$([A-Za-z][A-Za-z0-9_]*)", re.S
)


def protect_config_keys(text: str) -> str:
    """``text`` with every ``$key`` outside a string made a marked string."""

    def swap(match: re.Match[str]) -> str:
        key = match.group(1)
        return f'"{CONFIG_MARK}{key}"' if key else match.group(0)

    return _TOKEN.sub(swap, text)


class Reference(str):
    """A value written as-is in the script: ``@variable``, ``$config_key`` or
    an array ``[1, "two"]``."""

    __slots__ = ()


def as_stored(value: Any) -> Any:
    """A value read back from a saved workflow, references restored."""
    if isinstance(value, str) and _REFERENCE.fullmatch(value):
        return Reference(value)
    return value


def format_value(value: Any) -> str:
    """``value`` as a ChatterLang literal."""
    if isinstance(value, Reference):
        return str(value)
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, int | float):
        return repr(value)
    return '"' + str(value).replace('"', '""') + '"'


def parse_value(text: str, annotation: str = "") -> Any:
    """What the user typed for a parameter, as the value to store.

    Empty text means "not set" (``None``); ``""`` is the empty string, for a
    parameter such as echo's ``delimiter`` where that differs. ``@name`` and
    ``$name`` are kept as references. Otherwise the parameter's type decides: a number or a
    boolean when it takes one and the text is one, else the text itself.
    """
    stripped = text.strip()
    if not stripped:
        return None
    if stripped == '""':
        return ""
    if _REFERENCE.fullmatch(stripped):
        return Reference(stripped)
    kinds = {part.strip() for part in annotation.replace("Optional", "").split("|")}
    if "bool" in kinds and stripped.lower() in ("true", "false"):
        return stripped.lower() == "true"
    # a number unless the parameter takes text and not a number
    if _NUMBER.fullmatch(stripped) and (kinds & {"int", "float"} or "str" not in kinds):
        if "." in stripped or ("float" in kinds and "int" not in kinds):
            return float(stripped)
        return int(stripped)
    return stripped


def value_text(value: Any) -> str:
    """The text to show in an editor for a stored value."""
    if value is None:
        return ""
    if value == "":
        return '""'
    return str(value)


def _params_text(node: Node) -> str:
    return ", ".join(
        f"{name}={format_value(value)}"
        for name, value in node.params.items()
        if value is not None
    )


def node_text(node: Node) -> str:
    """One step as it appears in a script: ``name[param=value, ...]``,
    ``@name`` for a variable, and for a fork what opens it."""
    params = _params_text(node)
    if node.kind == "variable":
        return f"@{node.name}"
    if node.kind == "fork":
        # a fork's parameters go inside its parenthesis, before the branches
        return f"fork([{params}]" if params else "fork("
    return f"{node.name}[{params}]" if params else node.name


@dataclass
class Script:
    """A generated script and which node each of its lines came from."""

    text: str = ""
    node_at_line: dict[int, str] = field(default_factory=dict)
    line_of_node: dict[str, int] = field(default_factory=dict)
    #: Step ids in the order talkpipe's type inference lists its stages: as
    #: written, with a fork after its branches.
    order: list[str] = field(default_factory=list)


def _writable(run: Run) -> Run:
    """``run`` without what cannot be written: a fork that has no branches
    yet, and a branch left empty by that."""
    out: Run = []
    for index, entry in enumerate(run):
        if isinstance(entry, list):
            continue
        if entry.kind == "fork":
            branches = [b for b in map(_writable, branches_at(run, index)) if b]
            if branches:
                out.extend((entry, branches))
        else:
            out.append(entry)
    return out


#: talkpipe's comparisons that order text as text, so '872' > '1000'.
_ORDERED = frozenset(["gt", "gte", "lt", "lte"])
#: Sources that end, so a sample can be taken from the whole of what they emit.
_ENDS = frozenset(
    ["readTable", "readDocuments", "readcsv", "readtsv", "readjsonl", "echo", "range"]
)
#: Steps left out when the way of an answer is followed: they only show or
#: save what passes.
_BESIDE = frozenset(
    [
        "print",
        "diagPrint",
        "showTable",
        "showImage",
        "showGauge",
        "showProgress",
        "progressTicks",
        "log",
        "writeCsv",
        "writeString",
        "writePickle",
        "saveAs",
        "sleep",
    ]
)

#: Steps that only work on the items they are given (or read a file), so that
#: running them once more changes nothing. The way of an answer is followed
#: through these alone: any other step might save, send or delete.
_HARMLESS = frozenset(
    [
        *["keepWhere", "sortBy", "asNumbers", "summarizeBy", "firstN", "everyN"],
        *["isTrue", "isFalse", "isIn", "isNotIn", "eq", "neq", "gt", "gte", "lt"],
        *["lte", "toDict", "fillNull", "set", "setAs", "copy", "deepCopy", "cast"],
        *["concat", "formatItem", "fillTemplate", "regexReplace", "htmlToText"],
        *["splitText", "stripBase64", "longestStr", "slice", "scale", "flatten"],
        *["extractProperty", "lambda", "lambdaFilter", "readFile"],
    ]
)


class _Writer:
    def __init__(
        self, workflow: Workflow, watch: bool = False, sample: int = 0
    ) -> None:
        self.workflow = workflow
        #: Follow every step, on its own line, with a segment that keeps
        #: what it emits (``composer.watch``), and stop a comparison of
        #: numbers written as text.
        self.watch = watch
        #: Take this many items of each source; 0 for all.
        self.sample = sample
        self.lines: list[str] = []
        self.script = Script()
        self._line = 1
        self._joins = workflow.joins()

    def _emit(self, text: str, depth: int, node: Node | None = None) -> None:
        self.lines.append("  " * depth + text)
        if node is not None:
            self.script.line_of_node[node.id] = self._line
            if not isinstance(node, Loop):
                self.script.node_at_line[self._line] = node.id
        # a value may span lines (a long prompt): the next step starts after
        self._line += text.count("\n") + 1

    def run(self, run: Run, depth: int, lead: str) -> None:
        """Write steps one per line; ``lead`` goes before the first."""
        for index, entry in enumerate(run):
            if isinstance(entry, list):
                continue
            text = (lead if index == 0 else "| ") + node_text(entry)
            seen = ""
            if self.watch:
                text = (lead if index == 0 else "| ") + self._guard(entry)
                text += node_text(entry)
                if self.sample and entry.kind == "source":
                    anywhere = entry.name in _ENDS
                    text += f" | composerSample[n={self.sample}, anywhere={anywhere}]"
                whole = ", whole=True" if entry.name == "readTable" else ""
                seen = f' | composerWatch[step="{entry.id}"{whole}]'
            # a fork's comes after its closing parenthesis
            self._emit(text + (seen if entry.kind != "fork" else ""), depth, entry)
            if entry.kind == "fork":
                branches = branches_at(run, index)
                for number, branch in enumerate(branches):
                    self.run(branch, depth + 1, "")
                    if number < len(branches) - 1:
                        self.lines[-1] += ","
                self._emit(")" + seen, depth)
            self.script.order.append(entry.id)

    @staticmethod
    def _guard(node: Node) -> str:
        if node.kind != "segment" or node.name not in _ORDERED:
            return ""
        limit = str(node.params.get("n", ""))
        if not _NUMBER.fullmatch(limit.strip()):
            return ""
        read = {k: v for k, v in node.params.items() if k in ("field", "n") and v}
        given = ", ".join(f"{k}={format_value(v)}" for k, v in read.items())
        return f"composerNumbers[{given}] | "

    def pipeline(self, run: Run, depth: int = 0, head: bool = True) -> bool:
        """Write a pipeline (``head``: it starts with its real first step).
        False when there is nothing in it that can be written."""
        run = _writable(run)
        first = run[0] if run else None
        if not isinstance(first, Node):
            return False
        starts = head and first.kind in ("source", "variable")
        self.run(run, depth, "INPUT FROM " if starts else "| ")
        return True

    def items(self, items: list[Node], depth: int = 0) -> None:
        """Write pipelines (given by their first step) and loops, ``;``
        between them."""
        for item in items:
            before = len(self.lines)
            if before:
                self.lines[-1] += ";"
            if isinstance(item, Loop):
                # a count that is not a number is listed as a problem
                times = 1 if item.times is None else item.times
                self._emit(f"LOOP {times} TIMES {{", depth, item)
                inside = len(self.lines)
                self.items(self.workflow.outline(item.id), depth + 1)
                if len(self.lines) > inside:
                    self.lines[inside - 1] = self.lines[inside - 1].removesuffix(";")
                self._emit("}", depth)
            elif (
                not self.pipeline(self.workflow.run_from(item.id, self._joins), depth)
                and before
            ):
                self.lines[-1] = self.lines[-1].removesuffix(";")

    def done(self) -> Script:
        self.script.text = "\n".join(self.lines)
        return self.script


def workflow_script(workflow: Workflow) -> Script:
    """The whole workflow: its pipelines and loops in order, separated by
    ``;``."""
    writer = _Writer(workflow)
    writer.items(workflow.outline())
    return writer.done()


def _run_to(workflow: Workflow, node_id: str, include: bool) -> tuple[Run, Node]:
    """The straight line of steps whose items reach ``node_id`` (with the
    step itself when ``include``), and the first step of its pipeline.

    A step in a fork's branch receives what the fork receives, so the fork
    and its other branches are left out. The step where branches rejoin
    receives what the whole fork emits, so there the fork is kept entire.
    """
    run: Run = [workflow.nodes[node_id]] if include else []
    current = node_id
    seen = {node_id}
    while True:
        inputs = workflow.inputs_of(current)
        before = inputs[0] if inputs else None
        if len(inputs) > 1:
            before = workflow.feeder_of(current)  # the fork that rejoins here
            if before is not None:
                run[:0] = workflow.run_from(before)[:2]
        elif before is not None and workflow.nodes[before].kind != "fork":
            run.insert(0, workflow.nodes[before])
        if before is None or before in seen:
            return run, workflow.nodes[current]
        seen.add(before)
        current = before


def _before(workflow: Workflow, head: Node) -> list[Node]:
    """What runs before the pipeline starting at ``head``, as far as a
    variable it reads is concerned: everything above it, and the whole of
    the loop it is in (a loop's variables carry from one pass to the next).
    """
    found: list[Node] = []
    for item in workflow.outline():
        if item is head:
            break
        found.append(item)
        if isinstance(item, Loop) and head in workflow.contents(item.id):
            break
    return found


def _script_to(workflow: Workflow, node_id: str, include: bool) -> str:
    run, head = _run_to(workflow, node_id, include)
    writer = _Writer(workflow)
    starts = bool(run) and run[0] is head
    if starts and head.kind == "variable":
        # what the variable holds is set by the pipelines before this one
        writer.items(_before(workflow, head))
        if writer.lines:
            writer.lines[-1] += ";"
    writer.pipeline(run, head=starts)
    return writer.done().text


def script_to_run(workflow: Workflow, sample: int = 0) -> Script:
    """The script Run is given: the whole workflow, or what ``sample`` items
    of each source make of it. Every step keeps what it emits for the
    composer to show."""
    writer = _Writer(workflow, watch=True, sample=sample)
    writer.items(workflow.outline())
    return writer.done()


def can_run_from(workflow: Workflow, node_id: str) -> str:
    """Why a run cannot start at a step, from the items an earlier run left
    before it; empty when it can."""
    run = workflow.run_from(node_id)
    if workflow.nodes[node_id].kind == "source" or not workflow.feeder_of(node_id):
        return "It has no step before it."
    if workflow.loops or any(n.kind == "variable" for n in flatten(run)):
        return "It uses a loop or a variable, which only a whole run fills."
    if workflow.container_of(workflow.nodes[node_id]):
        return "It is in a loop."
    return ""


def script_from(workflow: Workflow, node_id: str) -> Script:
    """What Run is given to start at ``node_id``: its items are the ones the
    last run kept after the step before it."""
    writer = _Writer(workflow, watch=True)
    writer.run(
        _writable(workflow.run_from(node_id)),
        0,
        f'INPUT FROM composerKept[step="{workflow.feeder_of(node_id)}"] | ',
    )
    return writer.done()


def probe_script(
    workflow: Workflow, model_step: str, answer: str, own: Collection[str] = ()
) -> str:
    """A script that raises ``watch.AnswerReachesModel`` when the text that
    ``model_step`` sends its model holds the value of the column ``answer``.

    It follows a few rows through the steps before the model with a mark in
    place of the answer. Empty when the rows do not come from a file that can
    be read twice, another path than a straight line leads there, or a step on
    the way may do more than work on its items: ``own`` are the names that
    module files define, whose code is not known.
    """
    run, head = _run_to(workflow, model_step, include=False)
    steps = [entry for entry in run if isinstance(entry, Node)]
    if head.name not in _ENDS or len(steps) != len(run) or not steps:
        return ""
    if any(n.kind in ("fork", "variable") for n in steps):
        return ""
    way = [n for n in steps[1:] if n.name not in _BESIDE]
    if any(n.name not in _HARMLESS for n in way) or any(n.name in own for n in steps):
        return ""
    node = workflow.nodes[model_step]
    parts = [
        node_text(head),
        "composerSample[n=5, anywhere=False]",
        f"composerMark[column={format_value(answer)}]",
        *(node_text(n) for n in way),
    ]
    given = {"step": node.name, "column": answer}
    if node.params.get("field"):
        given["field"] = node.params["field"]
    told = ", ".join(f"{k}={format_value(v)}" for k, v in given.items())
    return "INPUT FROM " + " | ".join([*parts, f"composerRefuse[{told}]"])


def script_up_to(workflow: Workflow, node_id: str) -> str:
    """The pipeline whose output a step added after ``node_id`` would
    receive. After a fork that is a new branch, which receives what the
    fork does."""
    return _script_to(workflow, node_id, workflow.nodes[node_id].kind != "fork")


def script_into(workflow: Workflow, node_id: str) -> str:
    """The pipeline whose output ``node_id`` receives; empty for a first
    step."""
    return _script_to(workflow, node_id, False)
