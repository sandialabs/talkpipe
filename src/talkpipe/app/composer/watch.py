"""What a run in the composer keeps of the items at each step.

The composer runs a workflow as an ordinary script with one addition: after
every step comes a :class:`Watch`, a segment that passes each item on and
writes a copy of it to the run's folder. That is how the window can show the
rows before and after any step, name the step a run failed at, and start the
next run in the middle from the rows already there. An exported or served
workflow has none of it.

A step called ``n3`` leaves two files: ``n3.jsonl``, a line per item for the
window to show, and ``n3.pickle``, the items themselves for a run that starts
after it. Both are written as the item passes, since a later step may change
the same item in place.

This module runs in the child process; ``talkpipe.app.composer.rows`` reads
what it wrote.
"""

from __future__ import annotations

import atexit
import dataclasses
import json
import os
import pickle  # nosec B403 - reads back only what this run's folder holds
import random
import threading
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path
from typing import IO, Annotated, Any

from talkpipe.pipe import core
from talkpipe.pipe.interact import Show, SocketHost, get_host
from talkpipe.pipe.signature import declare_io, same
from talkpipe.pipe.tables import cell, is_blank, is_number, to_number
from talkpipe.util.data_manipulation import extract_property

#: The widget its reports are sent as.
WIDGET = "composer_items"
#: The environment variable that names the run's folder.
FOLDER_VARIABLE = "TALKPIPE_COMPOSER_RUN"
#: How much of a step is kept: items to show, and bytes to run on from.
ROW_LIMIT = 100_000
BYTE_LIMIT = 200_000_000
#: How much of one value's text is kept, and how many fields of one item.
TEXT_LIMIT = 20_000
FIELD_LIMIT = 100
#: Seconds between two reports, so a fast pipeline is not held up by them.
INTERVAL = 0.1


def shown_value(value: Any) -> Any:
    """A value as JSON holds it: an empty cell, a number and a truth value
    stay what they are, and anything else is text, cut short if it is long."""
    if value is None or isinstance(value, bool):
        return value
    if is_number(value):
        if is_blank(value):  # not-a-number, which JSON has no word for
            return None
        return value if isinstance(value, int) else float(value)
    if isinstance(value, bytes | bytearray):
        text = f"{bytes(value[:200])!r}" + ("…" if len(value) > 200 else "")
    elif isinstance(value, list | tuple) and len(value) > 8:
        first = ", ".join(str(v)[:200] for v in value[:6])
        text = f"[{first}, … {len(value)} in all]"
    else:
        try:
            text = str(value)
        except Exception as e:  # an item's own __str__ must not end the run
            text = f"<{type(value).__name__}: {e}>"
    return text if len(text) <= TEXT_LIMIT else text[:TEXT_LIMIT] + "…"


def fields_of(item: Any) -> Mapping[Any, Any] | None:
    """The fields of an item that has named ones."""
    if isinstance(item, Mapping):
        return item
    if dataclasses.is_dataclass(item) and not isinstance(item, type):
        return {f.name: getattr(item, f.name, None) for f in dataclasses.fields(item)}
    declared = getattr(type(item), "model_fields", None)  # a pydantic model
    if isinstance(declared, dict):
        extra = getattr(item, "model_extra", None) or {}
        return {name: getattr(item, name, None) for name in (*declared, *extra)}
    return None


def shown_row(item: Any) -> dict[str, Any]:
    """An item as the window shows it: its fields, or itself as ``value``."""
    fields = fields_of(item)
    if fields is None:
        return {"value": shown_value(item)}
    names = list(fields)[:FIELD_LIMIT]
    return {str(name): shown_value(fields[name]) for name in names}


def _folder() -> Path | None:
    named = os.environ.get(FOLDER_VARIABLE)
    return Path(named) if named else None


class _Step:
    """What has passed one step."""

    def __init__(self, name: str, folder: Path) -> None:
        self.count = 0
        self.failed = ""
        #: Why the next run cannot start from these items; empty when it can.
        self.not_kept = ""
        self.changed = True  # reached: a step nothing came out of says 0
        self._lock = threading.Lock()  # a fork's branches rejoin in threads
        # open for as long as the run: its end closes them
        self._rows: IO[str] = open(  # noqa: SIM115
            folder / f"{name}.jsonl", "w", encoding="utf-8"
        )
        self._items: IO[bytes] = open(  # noqa: SIM115
            folder / f"{name}.pickle", "wb"
        )

    def take(self, item: Any) -> None:
        with self._lock:
            self.count += 1
            self.changed = True
            if self.count <= ROW_LIMIT:
                self._rows.write(json.dumps(shown_row(item)) + "\n")
            if self.not_kept:
                return
            try:
                pickle.dump(item, self._items)
            except Exception as e:  # whatever a class of the user's raises
                self.not_kept = f"its items cannot be copied ({type(e).__name__})"
            if self._items.tell() > BYTE_LIMIT:
                self.not_kept = "its items are too large to keep"

    def flush(self) -> None:
        with self._lock:
            self._rows.flush()
            self._items.flush()


_steps: dict[str, _Step] = {}
_lock = threading.Lock()
_reporting = False


def _report() -> None:
    """Send what is new at every step, once it can be read."""
    with _lock:
        due = [(name, step) for name, step in _steps.items() if step.changed]
        for _, step in due:
            step.changed = False
    for name, step in due:
        step.flush()
        props = {"count": step.count, "failed": step.failed, "not_kept": step.not_kept}
        get_host().show(Show(name, WIDGET, props))


def _report_for_ever() -> None:
    pause = threading.Event()
    while not pause.wait(INTERVAL):
        _report()


def _step(name: str) -> _Step | None:
    """The step called ``name`` of this run; None for a run no window watches."""
    global _reporting
    folder = _folder()
    if folder is None:
        return None
    with _lock:
        if not _reporting:
            host = get_host()
            if not isinstance(host, SocketHost) or WIDGET not in host.widgets:
                return None
            _reporting = True
            atexit.register(_report)  # what came since the last report
            threading.Thread(target=_report_for_ever, daemon=True).start()
        if name not in _steps:  # a loop comes past the same step again
            _steps[name] = _Step(name, folder)
        return _steps[name]


def _already_told(error: BaseException | None) -> bool:
    while error is not None:
        if getattr(error, "_composer_told", False):
            return True
        error = error.__cause__ or error.__context__
    return False


@declare_io(same())
class Watch(core.AbstractSegment[Any, Any]):
    """Passes every item on, keeping a copy of it for the step ``step``."""

    def __init__(self, step: str, whole: bool = False) -> None:
        super().__init__(process_metadata=True)  # signals pass through as well
        self.step = step
        #: Take everything in before passing it on: a table that was read is
        #: shown whole, also when a later step stops at its first row.
        self.whole = whole

    def transform(self, input_iter: Iterable[Any]) -> Iterator[Any]:
        step = _step(self.step)
        if step is None:
            yield from input_iter
            return
        try:
            if self.whole:
                items = list(input_iter)
                for item in items:
                    if not core.is_metadata(item):
                        step.take(item)
                yield from items
                return
            for item in input_iter:
                if not core.is_metadata(item):
                    step.take(item)
                yield item
        except Exception as e:
            # the first watch an error reaches is the one after its step
            if not _already_told(e):
                e._composer_told = True  # type: ignore[attr-defined]  # a mark of ours
                # an error given its cause as well says it all twice
                said = e.args[0] if len(e.args) == 2 else e
                step.failed = str(said if isinstance(said, str) else e)[:2000]
                step.changed = True
            raise


@declare_io(emits=Any)
class Kept(core.AbstractSource[Any]):
    """The items an earlier run kept after the step ``step``, each a fresh
    copy, so that every run from them starts from the same rows."""

    def __init__(self, step: str) -> None:
        super().__init__()
        self.step = step

    def generate(self) -> Iterator[Any]:
        folder = _folder()
        if folder is None:
            return
        with open(folder / f"{self.step}.pickle", "rb") as items:
            while True:
                try:
                    yield pickle.load(items)  # nosec B301 - written by our own run
                except EOFError:
                    return


@declare_io(same())
@core.segment()
def sample(
    items: Iterable[Any],
    n: Annotated[int, "How many items"] = 20,
    anywhere: Annotated[bool, "Taken from the whole input, not its start"] = True,
) -> Iterator[Any]:
    """A few items to try a workflow on: picked at random over the whole input
    but the same ones each time, in the order they came in."""
    if not anywhere:
        for count, item in enumerate(items, 1):
            yield item
            if count >= n:
                return
        return
    pick = random.Random(1)  # nosec B311 - a fair sample, not a secret
    chosen: list[tuple[int, Any]] = []
    for index, item in enumerate(items):
        if index < n:
            chosen.append((index, item))
        elif (slot := pick.randint(0, index)) < n:
            chosen[slot] = (index, item)
    yield from (item for _, item in sorted(chosen, key=lambda pair: pair[0]))


@declare_io(same())
@core.segment()
def numbers_only(
    items: Iterable[Any],
    field: Annotated[str | None, "What the next step compares"] = None,
    n: Annotated[Any, "What it compares with"] = None,
) -> Iterator[Any]:
    """Stops the run where talkpipe's own comparison (``gt`` and its kin)
    would put '872' after '1000', which is the order of text."""
    for item in items:
        value = extract_property(item, field) if field else item
        if isinstance(value, str) and to_number(value) is not None:
            raise ValueError(
                f"'{field or 'the item'}' holds text, not numbers: {value!r} "
                f"would be compared with {n!r} as text, where '872' comes after "
                "'1000'. Put a step that reads it as numbers before this one."
            )
        yield item


# -- does the answer reach the model? ------------------------------------------

#: No letters, so that writing it large or small does not hide it.
_MARK = "\u2063⁂8317⁂\u2063"


class AnswerReachesModel(ValueError):
    """The text a model would read holds the answer it is checked against."""


@declare_io(same())
@core.segment()
def mark_answer(
    items: Iterable[Any], column: Annotated[str, "The column with the right answer"]
) -> Iterator[Any]:
    """Puts a mark in place of the answer, in its column and in the text
    ``readcsv`` and its kin make of the whole row."""
    for item in items:
        try:
            answer = cell(item, column)
        except ValueError:
            continue
        glued = extract_property(item, "content")
        if isinstance(glued, str) and column != "content":
            marked = glued.replace(f"{column}: {answer}", f"{column}: {_MARK}")
            _put(item, "content", marked)
        _put(item, column, _MARK)
        yield item


def _put(item: Any, name: str, value: Any) -> None:
    if isinstance(item, dict):
        item[name] = value
    else:
        setattr(item, name, value)


@declare_io(same())
@core.segment()
def refuse_answer(
    items: Iterable[Any],
    step: Annotated[str, "The model step's name, as the user sees it"],
    column: Annotated[str, "The column with the right answer"],
    field: Annotated[str | None, "What the model reads"] = None,
) -> Iterator[Any]:
    """Stops when the mark is in what the model would be sent."""
    for item in items:
        if _MARK in str(extract_property(item, field) if field else item):
            what = f"'{field}'" if field else "the whole row"
            raise AnswerReachesModel(
                f"{step} reads {what}, which has the right answer ('{column}') "
                "in it, so it could copy the answer instead of working it out. "
                "Choose the column with only the text."
            )
        yield item


def register() -> None:
    """Make these known to this process's ChatterLang."""
    from talkpipe.chatterlang import registry

    registry.input_registry.register(Kept, "composerKept")
    for name, made in (
        ("composerWatch", Watch),
        ("composerSample", sample),
        ("composerNumbers", numbers_only),
        ("composerMark", mark_answer),
        ("composerRefuse", refuse_answer),
    ):
        registry.segment_registry.register(made, name)
