"""The workflow being edited: steps, the links between them, and loop frames.

Plain data with no dependency on Qt or talkpipe, so it can be tested, saved
and turned into a script on its own. A workflow is a set of *pipelines*.
Following the links from a step with nothing coming in gives one ChatterLang
pipeline. A step has one link in and one link out, with two exceptions that
together draw ChatterLang's ``fork(...)``: a fork step has one link out per
branch, and the step where a fork's branches rejoin has one link in per
branch. A loop is a frame: the pipelines whose first step lies inside it are
its body.
"""

from __future__ import annotations

import itertools
import json
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

#: ``variable`` (``@name``) and ``fork`` are steps; ``loop`` is a frame.
Kind = Literal["source", "segment", "variable", "fork", "loop"]
_KINDS = ("source", "segment", "variable", "fork")

#: The newest file format this version reads. A workflow of straight
#: pipelines is still written as format 1, which every version reads.
FORMAT_VERSION = 2

# Sizes on the canvas, here because which frame a step lies in (and so the
# script) depends on them.
NODE_WIDTH = 210.0
NODE_HEIGHT = 94.0
COLUMN_WIDTH = 280.0
ROW_HEIGHT = 138.0
MARGIN = 40.0
FRAME_TITLE = 30.0
FRAME_PAD = 24.0
FRAME_MIN_WIDTH = 160.0
FRAME_MIN_HEIGHT = 90.0


def _restore(value: Any) -> Any:
    # imported here: script.py imports this module
    from talkpipe.app.composer.script import as_stored

    return as_stored(value)


class WorkflowError(ValueError):
    """A change that would leave the workflow in an impossible state."""


@dataclass
class Node:
    """One step placed on the canvas: a source, a segment, a variable (its
    ``name`` is the variable's) or a fork.

    ``params`` holds only the parameters the user has set; anything absent
    is left to the component's default.
    """

    id: str
    name: str
    kind: Kind
    params: dict[str, Any] = field(default_factory=dict)
    x: float = 0.0
    y: float = 0.0


@dataclass
class Loop(Node):
    """A ``LOOP n TIMES { ... }`` frame. ``params["times"]`` is the count."""

    width: float = 2 * COLUMN_WIDTH
    height: float = FRAME_TITLE + NODE_HEIGHT + 2 * FRAME_PAD

    @property
    def times(self) -> int | None:
        """The count, or None when what is set is not a whole number."""
        value = self.params.get("times")
        whole = isinstance(value, int) and not isinstance(value, bool) and value >= 0
        return value if whole else None

    def contains(self, x: float, y: float) -> bool:
        return (
            self.x <= x <= self.x + self.width and self.y <= y <= self.y + self.height
        )


#: The steps from one point on. A fork is followed by the list of its
#: branches, each a run; the step after that list is where they rejoin.
Run = list["Node | list[Run]"]


def branches_at(run: Run, index: int) -> list[Run]:
    """The branches of the fork at ``run[index]``."""
    following = run[index + 1] if index + 1 < len(run) else []
    return following if isinstance(following, list) else []


def _free_id(prefix: str, taken: dict[str, Any]) -> str:
    """The first of ``prefix1``, ``prefix2``, ... not in ``taken``."""
    return next(i for n in itertools.count(1) if (i := f"{prefix}{n}") not in taken)


def flatten(run: Run) -> list[Node]:
    """The steps of ``run`` in the order they are written."""
    out: list[Node] = []
    for entry in run:
        if isinstance(entry, list):
            for branch in entry:
                out.extend(flatten(branch))
        else:
            out.append(entry)
    return out


@dataclass
class Workflow:
    nodes: dict[str, Node] = field(default_factory=dict)
    #: (upstream node id, downstream node id)
    links: list[tuple[str, str]] = field(default_factory=list)
    loops: dict[str, Loop] = field(default_factory=dict)
    #: What belongs to the workflow besides its steps: ``serve`` (the web
    #: form), and for an export ``modules`` (extra Python files that
    #: register components).
    settings: dict[str, Any] = field(default_factory=dict)

    @property
    def modules(self) -> list[str]:
        """Extra module files to load for this workflow: what an export is
        given, and what a file saved by an earlier composer names. The
        composer itself keeps module files with the project."""
        return [str(m) for m in self.settings.get("modules", []) if m]

    @property
    def serve_settings(self) -> dict[str, Any]:
        serve = self.settings.get("serve")
        return serve if isinstance(serve, dict) else {}

    # -- nodes -------------------------------------------------------------

    def add(
        self,
        name: str,
        kind: Kind,
        x: float = 0.0,
        y: float = 0.0,
        params: dict[str, Any] | None = None,
    ) -> Node:
        node = Node(_free_id("n", self.nodes), name, kind, dict(params or {}), x, y)
        self.nodes[node.id] = node
        return node

    def add_loop(self, x: float = 0.0, y: float = 0.0, times: int = 3) -> Loop:
        loop = Loop(
            _free_id("loop", self.loops), "LOOP", "loop", {"times": times}, x, y
        )
        self.loops[loop.id] = loop
        return loop

    def remove(self, node_id: str) -> None:
        """Take a step (and its links) or a loop frame off the canvas. What
        was inside a frame stays."""
        self.loops.pop(node_id, None)
        if self.nodes.pop(node_id, None) is not None:
            self.links = [link for link in self.links if node_id not in link]
            self._repair()

    # -- links -------------------------------------------------------------

    def inputs_of(self, node_id: str) -> list[str]:
        return [up for up, down in self.links if down == node_id]

    def outputs_of(self, node_id: str) -> list[str]:
        """What ``node_id`` feeds; a fork's branches from the top down."""
        found = [down for up, down in self.links if up == node_id]
        found.sort(key=lambda i: (self.nodes[i].y, self.nodes[i].x))
        return found

    def upstream_of(self, node_id: str) -> str | None:
        """The step linked into ``node_id`` (the first, where branches rejoin)."""
        return next(iter(self.inputs_of(node_id)), None)

    def downstream_of(self, node_id: str) -> str | None:
        """The step ``node_id`` is linked to (a fork's first branch)."""
        return next(iter(self.outputs_of(node_id)), None)

    def feeder_of(self, node_id: str) -> str | None:
        """The step whose items ``node_id`` receives.

        A fork's branch receives what the fork receives; the step where
        branches rejoin receives what the fork emits.
        """
        inputs = self.inputs_of(node_id)
        if not inputs:
            return None
        if len(inputs) > 1:
            return self._common_fork(inputs)
        if self.nodes[inputs[0]].kind == "fork":
            return self.feeder_of(inputs[0])
        return inputs[0]

    def _forks_around(self, node_id: str) -> list[str]:
        """The forks whose branches hold ``node_id``, innermost first."""
        found: list[str] = []
        seen: set[str] = set()
        current: str | None = node_id
        while current is not None and current not in seen:
            seen.add(current)
            inputs = self.inputs_of(current)
            if len(inputs) > 1:
                # past a rejoining step the pipeline is back at its fork's level
                current = self._common_fork(inputs)
            elif inputs:
                current = inputs[0]
                if self.nodes[current].kind == "fork":
                    found.append(current)
            else:
                current = None
        return found

    def _common_fork(self, node_ids: list[str]) -> str | None:
        """The innermost fork that has every one of ``node_ids`` in a branch."""
        if any(self.nodes[i].kind == "fork" for i in node_ids):
            return None  # a fork linked straight to the join: an empty branch
        around = [self._forks_around(i) for i in node_ids]
        return next(
            (f for f in around[0] if all(f in other for other in around[1:])), None
        )

    def joins(self) -> dict[str, str]:
        """For each fork whose branches rejoin, the step where they do."""
        found: dict[str, str] = {}
        for node_id in self.nodes:
            inputs = self.inputs_of(node_id)
            fork = self._common_fork(inputs) if len(inputs) > 1 else None
            if fork is not None:
                found.setdefault(fork, node_id)
        return found

    def _closed_twice(self) -> tuple[str, str, str] | None:
        """A fork whose branches end at two different rejoining steps, with
        both steps. ChatterLang has no way to write that."""
        closers: dict[str, str] = {}
        for node_id in self.nodes:
            inputs = self.inputs_of(node_id)
            fork = self._common_fork(inputs) if len(inputs) > 1 else None
            if fork is None:
                continue
            for tail in inputs:
                around = self._forks_around(tail)
                # a nested fork's branch that reaches this step ends here too
                for closed in around[: around.index(fork) + 1]:
                    if closers.setdefault(closed, node_id) != node_id:
                        return closed, closers[closed], node_id
        return None

    def _reaches(self, start: str, target: str) -> bool:
        pending, seen = [start], {start}
        while pending:
            current = pending.pop()
            if current == target:
                return True
            for following in self.outputs_of(current):
                if following not in seen:
                    seen.add(following)
                    pending.append(following)
        return False

    def _try(self, upstream: str, downstream: str) -> tuple[str | None, list[Any]]:
        """Why ``upstream -> downstream`` is not allowed (or None), and the
        links as they would be with it."""
        if upstream not in self.nodes or downstream not in self.nodes:
            return "Both ends of a link must be on the canvas.", []
        if upstream == downstream:
            return "A component cannot feed itself.", []
        if self.nodes[downstream].kind == "source":
            return "A source starts a pipeline; nothing can be piped into it.", []
        if (upstream, downstream) in self.links:
            return "These two steps are already linked.", []
        if self._reaches(downstream, upstream):
            return (
                "That link would make a loop of links: a step would receive its "
                "own output. To repeat steps, put them in a Loop frame."
            ), []
        name = self.label(downstream)
        before = self.links
        # only a fork has more than one link out: any other step's is replaced
        trial = [
            link
            for link in before
            if link[0] != upstream or self.nodes[upstream].kind == "fork"
        ]
        self.links = trial
        try:
            existing = self.inputs_of(downstream)
            # not one more branch of a fork rejoining here
            if existing and self._common_fork([*existing, upstream]) is None:
                if len(existing) > 1:
                    if self.nodes[upstream].kind == "fork":
                        return (
                            f"{name} is where a fork's branches rejoin. A branch "
                            "needs at least one step, so the fork cannot be "
                            "linked straight to it."
                        ), []
                    return (
                        f"{name} is where a fork's branches rejoin. Only another "
                        "branch of the same fork can be linked into it."
                    ), []
                # a step outside a fork has one input: the old link is replaced
                trial = [link for link in trial if link[1] != downstream]
            trial = [*trial, (upstream, downstream)]
            self.links = trial
            twice = self._closed_twice()
            if twice is not None:
                other = next((i for i in twice[1:] if i != downstream), twice[1])
                return (
                    "The branches of a fork can rejoin at one step only, and "
                    f"this fork's already rejoin at {self.label(other)}."
                ), []
            return None, trial
        finally:
            self.links = before

    def label(self, node_id: str) -> str:
        """How a step is named to the user."""
        node = self.nodes[node_id]
        return f"@{node.name}" if node.kind == "variable" else node.name

    def can_connect(self, upstream: str, downstream: str) -> str | None:
        """Why ``upstream -> downstream`` is not allowed, or None if it is."""
        return self._try(upstream, downstream)[0]

    def connect(self, upstream: str, downstream: str) -> None:
        """Link two steps.

        A fork gains a branch. A link into the step other branches of the
        same fork already lead to makes that step the one where they rejoin.
        Anywhere else a step has one input and one output, and the link
        replaces the one either end already had.
        """
        problem, links = self._try(upstream, downstream)
        if problem:
            raise WorkflowError(problem)
        self.links = links
        self._repair()

    def disconnect(self, upstream: str, downstream: str | None = None) -> None:
        """Remove one link, or every link out of ``upstream``."""
        self.links = [
            link
            for link in self.links
            if link[0] != upstream or downstream not in (None, link[1])
        ]
        self._repair()

    def _repair(self) -> None:
        """Drop the links that taking something away left unwritable.

        A step keeps several inputs only while they are branches of one
        fork. When they no longer are (the fork or a branch link went), the
        topmost input stays and the others become pipelines of their own.
        """
        for _ in range(len(self.links) + 1):
            doomed: list[tuple[str, str]] = []
            for node_id in self.nodes:
                inputs = self.inputs_of(node_id)
                if len(inputs) < 2 or self._common_fork(inputs) is not None:
                    continue
                inputs.sort(
                    key=lambda i: (
                        not self._forks_around(i),
                        self.nodes[i].kind == "fork",
                        self.nodes[i].y,
                        self.nodes[i].x,
                    )
                )
                kept = [inputs[0]]
                for candidate in inputs[1:]:
                    if self._common_fork([*kept, candidate]) is not None:
                        kept.append(candidate)
                doomed = [(i, node_id) for i in inputs if i not in kept]
                break
            if not doomed:
                twice = self._closed_twice()
                if twice is None:
                    return
                # the later of the two steps keeps one input
                doomed = [(i, twice[2]) for i in self.inputs_of(twice[2])[1:]]
            self.links = [link for link in self.links if link not in doomed]

    def loose_ends(self) -> list[tuple[str, str]]:
        """Branch ends that are not linked to the step their fork's branches
        rejoin at, each with that step.

        In ChatterLang everything a fork's branches emit goes on to the step
        after the fork, so these feed that step too, whatever is drawn.
        """
        joins = self.joins()
        found = []
        for node_id in self.nodes:
            if self.outputs_of(node_id):
                continue
            join = next(
                (joins[f] for f in self._forks_around(node_id) if f in joins), None
            )
            if join is not None:
                found.append((node_id, join))
        return found

    # -- pipelines ---------------------------------------------------------

    def run_from(self, start: str, joins: dict[str, str] | None = None) -> Run:
        """The steps from ``start`` on, as they are written: see ``Run``.

        ``joins`` is ``self.joins()``, for a caller walking many pipelines
        to work out once.
        """
        joins = self.joins() if joins is None else joins

        def walk(first: str, branch: bool) -> Run:
            run: Run = []
            current: str | None = first
            rejoined = not branch
            seen: set[str] = set()
            while current is not None and current in self.nodes and current not in seen:
                seen.add(current)
                if not rejoined and len(self.inputs_of(current)) > 1:
                    break  # where branches rejoin: it follows the fork
                node = self.nodes[current]
                run.append(node)
                if node.kind == "fork":
                    branches = [walk(b, True) for b in self.outputs_of(current)]
                    run.append([b for b in branches if b])
                    current = joins.get(current)
                    rejoined = True
                else:
                    current = self.downstream_of(current)
                    rejoined = False
            return run

        return walk(start, False)

    @staticmethod
    def _follow(start: str, step: Callable[[str], str | None]) -> Iterator[str]:
        """``start``, ``step(start)``, and so on, until there is no next step
        or it is one already reached."""
        seen: set[str] = set()
        current: str | None = start
        while current is not None and current not in seen:
            seen.add(current)
            yield current
            current = step(current)

    def path_to(self, node_id: str) -> list[str]:
        """Ids from the head of ``node_id``'s pipeline down to it, inclusive."""
        return list(self._follow(node_id, self.upstream_of))[::-1]

    def chain_from(self, head: str, joins: dict[str, str] | None = None) -> list[Node]:
        """``head`` and every step after it, in the order they are written."""
        return flatten(self.run_from(head, joins))

    def container_of(self, item: Node) -> str | None:
        """The loop frame ``item`` lies in: the smallest one holding its
        centre (for a frame, the smallest larger one)."""
        width, height = NODE_WIDTH, NODE_HEIGHT
        if isinstance(item, Loop):
            width, height = item.width, item.height
        holding = [
            loop
            for loop in self.loops.values()
            if loop is not item
            and loop.contains(item.x + width / 2, item.y + height / 2)
            and (
                not isinstance(item, Loop)
                or (loop.width * loop.height, loop.id) > (width * height, item.id)
            )
        ]
        holding.sort(key=lambda loop: (loop.width * loop.height, loop.id))
        return holding[0].id if holding else None

    def outline(self, container: str | None = None) -> list[Node]:
        """What the script (or the body of the loop ``container``) is made
        of, in order: the first step of each pipeline and the loop frames,
        top to bottom then left to right."""
        heads = [n for n in self.nodes.values() if not self.inputs_of(n.id)]
        found = [
            item
            for item in (*heads, *self.loops.values())
            if self.container_of(item) == container
        ]
        found.sort(key=lambda n: (n.y, n.x, n.id))
        return found

    def contents(self, loop_id: str, joins: dict[str, str] | None = None) -> list[Node]:
        """Every step and frame inside a loop frame, nested ones included."""
        joins = self.joins() if joins is None else joins
        found: list[Node] = []
        for item in self.outline(loop_id):
            if isinstance(item, Loop):
                found += [item, *self.contents(item.id, joins)]
            else:
                found += self.chain_from(item.id, joins)  # starts with item
        return found

    def chains(
        self, container: str | None = None, joins: dict[str, str] | None = None
    ) -> list[list[Node]]:
        """Every pipeline in the order it runs, each as its steps in the
        order they are written (a fork's branches one after another)."""
        joins = self.joins() if joins is None else joins
        found: list[list[Node]] = []
        for item in self.outline(container):
            if isinstance(item, Loop):
                found.extend(self.chains(item.id, joins))
            else:
                found.append(self.chain_from(item.id, joins))
        return found

    def fed(self, setup: Callable[[str], bool]) -> Node | None:
        """The first step of the workflow when it is fed the workflow's
        input (the input box, standard input), else None.

        A script's input goes to its first pipeline, when that starts with
        a segment or a fork. One made only of segments that set something
        up (``setup`` says so by name; ``talkpipe.pipe.category.declare_setup``)
        does nothing with items, so it asks for none.
        """
        chain = next(iter(self.chains()), None)
        if not chain or chain[0].kind not in ("segment", "fork"):
            return None
        return None if self.is_setup(chain, setup) else chain[0]

    @staticmethod
    def is_setup(chain: list[Node], setup: Callable[[str], bool]) -> bool:
        """Whether a pipeline is made only of segments that set something up."""
        return all(n.kind == "segment" and setup(n.name) for n in chain)

    def tail_of(self, node_id: str) -> str:
        """The last node of the chain ``node_id`` is in."""
        return list(self._follow(node_id, self.downstream_of))[-1]

    # -- layout ------------------------------------------------------------

    def tidy(self, top: float = MARGIN, width: float | None = None) -> float:
        """Lay everything out: pipelines left to right one under another, a
        fork's branches stacked between the fork and the step where they
        rejoin, a loop's pipelines inside its frame. Returns the bottom.

        With ``width``, the right edge nothing may cross, a pipeline longer
        than that goes on under itself: its next step starts a row below,
        where the pipeline began. A fork with its branches stays together,
        and at least two steps go in a row however narrow ``width`` is.
        """
        limit = None if width is None else max(width, MARGIN + 2 * COLUMN_WIDTH)

        # what lies where decides the structure: read it all before moving
        joins = self.joins()

        def gather(container: str | None) -> list[tuple[Node, Any]]:
            return [
                (item, gather(item.id))
                if isinstance(item, Loop)
                else (item, self.run_from(item.id, joins))
                for item in self.outline(container)
            ]

        def place_run(
            run: Run, x: float, y: float, edge: float | None = None
        ) -> tuple[float, float]:
            """Place a run from (x, y); return how far right it reaches and
            its bottom. Past ``edge`` it goes on a row below, from x again."""
            start, furthest = x, x
            bottom = y + ROW_HEIGHT

            def place_branches(entry: list[Run], x: float, y: float) -> float:
                nonlocal bottom
                right, branch_top = x, y
                for branch in entry:
                    reached, branch_top = place_run(branch, x, branch_top)
                    right = max(right, reached)
                bottom = max(bottom, branch_top)
                return right

            gap = COLUMN_WIDTH - NODE_WIDTH
            for at, entry in enumerate(run):
                if isinstance(entry, list):
                    x = place_branches(entry, x, y)
                else:
                    # a fork stays with its branches: what must fit after
                    # this step is then the widest of them
                    ends = x + NODE_WIDTH
                    branches = run[at + 1] if at + 1 < len(run) else None
                    if edge is not None and isinstance(branches, list):
                        row_bottom = bottom
                        ends = place_branches(branches, x + COLUMN_WIDTH, y) - gap
                        bottom = row_bottom  # only measured: placed below
                    if edge is not None and x > start and ends > edge:
                        x, y = start, bottom
                        bottom = y + ROW_HEIGHT
                    entry.x, entry.y = x, y
                    x += COLUMN_WIDTH
                furthest = max(furthest, x)
            return furthest, bottom

        def place(
            items: list[tuple[Node, Any]], x: float, y: float, edge: float | None
        ) -> tuple[float, float]:
            right = x
            for item, inside in items:
                if isinstance(item, Loop):
                    item.x, item.y = x, y
                    reached, below = place(
                        inside,
                        x + FRAME_PAD,
                        y + FRAME_TITLE + FRAME_PAD,
                        None if edge is None else edge - FRAME_PAD,
                    )
                    gap_right = COLUMN_WIDTH - NODE_WIDTH
                    gap_below = ROW_HEIGHT - NODE_HEIGHT
                    item.width = max(reached - gap_right + FRAME_PAD - x, 320.0)
                    item.height = max(
                        below - gap_below + FRAME_PAD - y,
                        FRAME_TITLE + NODE_HEIGHT + 2 * FRAME_PAD,
                    )
                    right = max(right, x + item.width + gap_right)
                    y += item.height + gap_below
                else:
                    reached, y = place_run(inside, x, y, edge)
                    right = max(right, reached)
            return right, y

        return place(gather(None), MARGIN, top, limit)[1]

    def absorb(self, other: Workflow, dy: float = 0.0) -> list[Node]:
        """Add everything in ``other``, moved down by ``dy``. Returns the
        new steps."""
        renamed: dict[str, str] = {}
        added = []
        for node in other.nodes.values():
            copy = self.add(node.name, node.kind, node.x, node.y + dy, node.params)
            renamed[node.id] = copy.id
            added.append(copy)
        self.links.extend((renamed[up], renamed[down]) for up, down in other.links)
        for loop in other.loops.values():
            copy_loop = self.add_loop(loop.x, loop.y + dy)
            copy_loop.params = dict(loop.params)
            copy_loop.width, copy_loop.height = loop.width, loop.height
        return added

    def extent(self) -> tuple[float, float]:
        """The right and the bottom edge of everything on the canvas."""
        rights = [n.x + NODE_WIDTH for n in self.nodes.values()]
        rights += [loop.x + loop.width for loop in self.loops.values()]
        return max(rights, default=0.0), self.bottom() or 0.0

    def bottom(self) -> float | None:
        """The lowest edge of anything on the canvas; None when it is empty."""
        edges = [n.y + NODE_HEIGHT for n in self.nodes.values()]
        edges += [loop.y + loop.height for loop in self.loops.values()]
        return max(edges, default=None)

    # -- saving ------------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        # format 1 is what versions before forks, variables and loops read:
        # they would take those for segments, so a file with any says 2
        straight = (
            not self.loops
            and all(n.kind in ("source", "segment") for n in self.nodes.values())
            and len({up for up, _ in self.links}) == len(self.links)
        )
        saved: dict[str, Any] = {
            "format": 1 if straight else FORMAT_VERSION,
            # a step's fields are the ones saved, in the same order
            "nodes": [asdict(n) for n in self.nodes.values()],
            "links": [[up, down] for up, down in self.links],
        }
        if self.loops:
            saved["loops"] = [
                {
                    "id": loop.id,
                    "times": loop.params.get("times"),
                    "x": loop.x,
                    "y": loop.y,
                    "width": loop.width,
                    "height": loop.height,
                }
                for loop in self.loops.values()
            ]
        if self.settings:
            saved["settings"] = self.settings
        return saved

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Workflow:
        if not isinstance(data, dict) or "nodes" not in data:
            raise WorkflowError("This file is not a talkpipe-composer workflow.")
        try:
            return cls._from_saved(data)
        except WorkflowError:
            raise
        except (AttributeError, KeyError, TypeError, ValueError) as e:
            raise WorkflowError(
                "This file is not a talkpipe-composer workflow: its steps or "
                "links are not in the form the composer saves."
            ) from e

    @classmethod
    def _from_saved(cls, data: dict[str, Any]) -> Workflow:
        if int(data.get("format", 1)) > FORMAT_VERSION:
            raise WorkflowError(
                "This workflow was saved by a newer talkpipe-composer; "
                "upgrade to open it."
            )
        workflow = cls()
        settings = data.get("settings")
        if isinstance(settings, dict):
            workflow.settings = json.loads(json.dumps(settings))  # a deep copy
        for raw in data["nodes"]:
            kind: Kind = raw["kind"] if raw.get("kind") in _KINDS else "segment"
            node = Node(
                str(raw["id"]),
                str(raw["name"]),
                kind,
                {str(k): _restore(v) for k, v in (raw.get("params") or {}).items()},
                float(raw.get("x", 0.0)),
                float(raw.get("y", 0.0)),
            )
            workflow.nodes[node.id] = node
        for upstream, downstream in data.get("links", []):
            up, down = str(upstream), str(downstream)
            if (
                {up, down} <= workflow.nodes.keys()
                and up != down
                and workflow.nodes[down].kind != "source"
                and (up, down) not in workflow.links
                and not workflow._reaches(down, up)
                and (workflow.nodes[up].kind == "fork" or not workflow.outputs_of(up))
            ):
                workflow.links.append((up, down))
        workflow._repair()  # a file edited by hand may hold what cannot be written
        for raw in data.get("loops", []):
            loop = Loop(
                str(raw["id"]),
                "LOOP",
                "loop",
                {} if raw.get("times") is None else {"times": _restore(raw["times"])},
                float(raw.get("x", 0.0)),
                float(raw.get("y", 0.0)),
                max(float(raw.get("width", 0.0)), FRAME_MIN_WIDTH),
                max(float(raw.get("height", 0.0)), FRAME_MIN_HEIGHT),
            )
            workflow.loops[loop.id] = loop
        return workflow
