"""ChatterLang text to a workflow: the reverse of ``script.workflow_script``.

Parsing is talkpipe's own. What the canvas cannot draw (a named fork,
``-> name``, and a fork branch with a source of its own) is refused with a
message that names the construct, never dropped silently: a workflow that
quietly differs from the pasted script would be worse than none.
"""

from __future__ import annotations

import re
from typing import Any

from talkpipe.app.composer.model import (
    MARGIN,
    NODE_HEIGHT,
    ROW_HEIGHT,
    Node,
    Workflow,
    WorkflowError,
)
from talkpipe.app.composer.script import (
    CONFIG_MARK,
    Reference,
    format_value,
    protect_config_keys,
)

_POSITION = re.compile(r" at \d+:\d+$")
#: How a script can begin (after comments and blank lines).
_OPENING = re.compile(r"\s*(INPUT\b|\||CONST\b|SET\b|LOOP\b|NEW\b|@)")


_FENCED = re.compile(r"```[^\n]*\n(.*?)```", re.DOTALL)
_STARTS = re.compile(r"\s*(\||INPUT\s|CONST\s|LOOP\s|NEW\s|\})")


def _failed_line(error: Exception, text: str) -> str:
    """Where talkpipe's parser stopped: `` at line 2 ("| print |")``."""
    index = getattr(error, "index", None)
    stream = getattr(error, "stream", None)
    if not isinstance(index, int) or not isinstance(stream, str):
        return ""
    # comments and $keys are rewritten before parsing, but never across
    # lines. What is missing is missing after the last thing that was read,
    # which is on the line before when the parser stopped at a line's start.
    number = stream[:index].rstrip().count("\n") + 1
    lines = text.splitlines()
    if number > len(lines):
        return f" at line {number}"
    return f' at line {number} ("{lines[number - 1].strip()}")'


def _where(node: Any) -> str:
    pos = getattr(node, "pos", None)
    return f" (line {pos[0]})" if pos else ""


def _value(value: Any, constants: dict[str, Any]) -> Any:
    kind = type(value).__name__
    if isinstance(value, str) and value.startswith(CONFIG_MARK):
        return Reference("$" + value[len(CONFIG_MARK) :])
    if kind == "VariableName":
        return Reference("@" + value.name)
    if kind == "Identifier":
        if value.name not in constants:
            raise WorkflowError(
                f"The script uses the constant {value.name}, which it does not "
                "define with CONST or SET."
            )
        return _value(constants[value.name], constants)
    if isinstance(value, list):
        items = ", ".join(format_value(_value(v, constants)) for v in value)
        return Reference(f"[{items}]")
    return value


def _params(raw: dict[Any, Any], constants: dict[str, Any]) -> dict[str, Any]:
    return {
        getattr(name, "name", name): _value(value, constants)
        for name, value in raw.items()
    }


def _refuse(what: str, where: str = "") -> WorkflowError:
    return WorkflowError(
        f"This script uses {what}{where}. The composer cannot draw that, so "
        "it cannot show this script. Nothing was changed."
    )


class _Builder:
    """Draws a parsed script into a workflow of its own.

    Which loop a pipeline is in is read from where its first step lies, so
    everything is given a rough place here (one pipeline under another, a
    loop's frame around its own); ``Workflow.tidy`` then lays it out.
    """

    def __init__(self) -> None:
        self.workflow = Workflow()
        self._y = 0.0

    def build(self, parsed: Any) -> Workflow:
        self._script(parsed, {})
        links = list(self.workflow.links)
        self.workflow._repair()
        if links != self.workflow.links:  # nothing may be dropped silently
            raise _refuse("forks joined in a way the canvas has no picture for")
        return self.workflow

    def _script(self, parsed: Any, outer: dict[str, Any]) -> None:
        constants = {**outer, **dict(getattr(parsed, "constants", {}) or {})}
        for item in parsed.pipelines:
            if type(item).__name__ == "ParsedLoop":
                loop = self.workflow.add_loop(-1000.0, self._y, int(item.iterations))
                self._y += 50
                self._script(item.pipelines, constants)
                loop.width, loop.height = 100000.0, self._y - loop.y - 100
            else:
                self._pipeline(item, constants)
            self._y += 200

    def _node(
        self, name: str, kind: Any, params: dict[str, Any], after: list[str]
    ) -> str:
        node = self.workflow.add(name, kind, 0.0, self._y, params)
        self._y += 1  # a fork's branches are read top to bottom
        self.workflow.links.extend((tail, node.id) for tail in after)
        return node.id

    def _pipeline(self, pipeline: Any, constants: dict[str, Any]) -> None:
        for name in (pipeline.fork_target, pipeline.fork_source):
            if name:
                raise _refuse(f"a named fork (-> {name})")
        tails: list[str] = []
        source = pipeline.input_node
        if source is not None:
            origin = source.source
            if type(origin).__name__ == "VariableName":
                tails = [self._node(origin.name, "variable", {}, [])]
            elif isinstance(origin, str):
                # INPUT FROM "text" (or $key) emits the text whole: echo,
                # told not to split it at commas
                value = _value(origin, constants)
                data = {"data": value}
                if isinstance(value, Reference) or "," in str(value):
                    data["delimiter"] = ""
                tails = [self._node("echo", "source", data, [])]
            else:
                params = _params(source.params, constants)
                tails = [self._node(origin.name, "source", params, [])]
        self._steps(pipeline.transforms, tails, constants)

    def _steps(
        self, steps: list[Any], tails: list[str], constants: dict[str, Any]
    ) -> list[str]:
        """Draw ``steps`` after the steps ``tails``; returns the steps whose
        items go on from there (several after a fork: its branches' ends)."""
        for step in steps:
            kind = type(step).__name__
            if kind == "VariableName":
                tails = [self._node(step.name, "variable", {}, tails)]
            elif kind == "ForkNode":
                params = _params(step.params, constants)
                fork = self._node("fork", "fork", params, tails)
                tails = []
                for branch in step.branches:
                    if branch.input_node is not None:
                        raise _refuse(
                            "a fork branch with a source of its own (INPUT FROM "
                            "inside fork(...))",
                            _where(branch.input_node),
                        )
                    tails += self._steps(branch.transforms, [fork], constants)
            else:
                params = _params(step.params, constants)
                tails = [self._node(step.operation.name, "segment", params, tails)]
        return tails


def script_in(text: str) -> str:
    """The script in an answer that has more around it, as an AI assistant
    gives: what is in its first code block, or the lines from the first that
    starts a pipeline to the last. ``text`` itself when it is a script."""
    try:
        workflow_from_script(text)
        return text
    except WorkflowError:
        pass
    tried = [m.group(1) for m in _FENCED.finditer(text)]
    lines = text.splitlines()
    starts = [i for i, line in enumerate(lines) if _STARTS.match(line)]
    if starts:
        tried.append("\n".join(lines[starts[0] : starts[-1] + 1]))
    for found in tried:
        try:
            workflow_from_script(found)
            return found
        except WorkflowError:
            continue
    return text  # its own error is the one to show


def python_in(text: str) -> str:
    """The Python file with a step in an answer that has more around it;
    ``text`` itself when it has none."""
    blocks = [m.group(1) for m in _FENCED.finditer(text) if "@segment" in m.group(1)]
    return blocks[0] if blocks else text


def add_script(workflow: Workflow, text: str) -> list[Node]:
    """Add the pipelines and loops of ChatterLang ``text`` to ``workflow``,
    below what is there.

    Returns the new nodes; raises ``WorkflowError`` (and adds nothing) when
    the text does not parse or uses something the canvas cannot draw.
    """
    text = text.lstrip("\ufeff")  # a byte-order mark from a Windows editor
    if not text.strip():
        raise WorkflowError("There is no script to read.")
    try:
        from talkpipe.chatterlang.compiler import remove_comments
        from talkpipe.chatterlang.parsers import script_parser
    except ImportError as e:  # pragma: no cover - talkpipe always has these
        raise WorkflowError(f"talkpipe's ChatterLang parser is missing: {e}") from e
    try:
        parsed = script_parser.parse(protect_config_keys(remove_comments(text)))
    except Exception as e:
        where = _failed_line(e, text)
        # the parser adds a zero-based "at 0:19"; the line is already named
        reason = _POSITION.sub("", str(e)) if where else str(e)
        hint = ""
        if not _OPENING.match(remove_comments(text)):
            hint = (
                " A ChatterLang script starts with INPUT FROM or with |. "
                "Paste the script alone, without a command or quotes around it."
            )
        raise WorkflowError(f"The script does not parse{where}: {reason}.{hint}") from e

    piece = _Builder().build(parsed)
    if not piece.nodes and not piece.loops:
        raise WorkflowError("The script has no pipelines.")
    piece.tidy()
    bottom = workflow.bottom()
    below = 0.0 if bottom is None else bottom + ROW_HEIGHT - NODE_HEIGHT - MARGIN
    return workflow.absorb(piece, below)


def workflow_from_script(text: str) -> Workflow:
    """A new workflow holding the pipelines of ChatterLang ``text``."""
    workflow = Workflow()
    add_script(workflow, text)
    return workflow
