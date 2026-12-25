"""Utility segments and sources for io operations."""

import csv
import json
import logging
import os
import pickle  # nosec B403 - Used only for write operations, not loading untrusted data
import sys
from collections.abc import Iterable, Iterator
from pprint import pformat
from typing import TYPE_CHECKING, Annotated, Any, TextIO

from prompt_toolkit import PromptSession
from prompt_toolkit.history import FileHistory

import talkpipe.chatterlang.registry as registry
from talkpipe.chatterlang.registry import register_segment, register_source
from talkpipe.pipe import interact
from talkpipe.pipe.category import declare_category
from talkpipe.pipe.core import (
    AbstractSegment,
    AbstractSource,
    Pipeline,
    _check_pipe,
    _reject_uncalled,
    field_segment,
    segment,
    source,
)
from talkpipe.pipe.signature import (
    INPUT,
    IO,
    PATH,
    UNKNOWN,
    Params,
    PathOf,
    PathStr,
    Requires,
    also_reads,
    declare_io,
    need,
    same,
    union,
)
from talkpipe.util import data_manipulation

if TYPE_CHECKING:
    from _csv import Writer as CsvWriter

logger = logging.getLogger(__name__)


class ErrorResilientPromptPipeline(Pipeline):
    """A special pipeline that handles errors in interactive prompt workflows.

    The lines typed are one stream through the downstream segments, as with any
    other source. When a segment raises an exception, this pipeline catches it,
    displays the error, and starts the segments again with the next line, so
    whatever they were counting or collecting starts over.
    """

    def __init__(
        self,
        prompt_source: AbstractSource[Any],
        *operations: AbstractSource[Any] | AbstractSegment[Any, Any],
    ) -> None:
        super().__init__(prompt_source, *operations)
        self.prompt_source = prompt_source

    def transform(self, input_iter: Iterable[Any] | None = None) -> Iterator[Any]:
        """Execute pipeline with error resilience for prompt-based workflows."""
        prompts = iter(self.prompt_source())
        steps = [op for op in self.operations if op is not self.prompt_source]
        asking = ended = False
        lines_read = 0

        def lines() -> Iterator[Any]:
            # One generator per run of the steps, all drawing on the same
            # prompt: closing one after an error leaves the prompt open.
            nonlocal asking, ended, lines_read
            while True:
                asking = True
                try:
                    line = next(prompts)
                except StopIteration:
                    asking, ended = False, True
                    return
                asking = False
                lines_read += 1
                yield line

        while not ended:
            before = lines_read
            try:
                current_iter: Iterator[Any] = lines()
                for op in steps:
                    current_iter = (
                        op() if isinstance(op, AbstractSource) else op(current_iter)
                    )
                yield from current_iter
                return  # the input ended, or a step wants no more of it
            except Exception as e:
                # The prompt itself failed, or the steps fail without reading
                # a line: starting them again would only fail again.
                if asking or (lines_read == before and not ended):
                    raise
                # Show the user a one-line error (this source is an interactive
                # prompt, so stderr is its UI) and log the same line. The
                # traceback is a debug record: a per-item error's message
                # says what went wrong, and 25 lines of frames bury the prompt.
                print(f"Error: {e}", file=sys.stderr)
                logger.error(f"Error while processing prompt input: {e}")
                logger.debug("Traceback for the prompt input error", exc_info=True)

    def __or__(
        self, other: AbstractSource[Any] | AbstractSegment[Any, Any]
    ) -> "ErrorResilientPromptPipeline":
        """Support chaining additional operations to the error-resilient pipeline."""
        _reject_uncalled(other)
        _check_pipe(self, other)
        # Add the new operation to our operations list
        return ErrorResilientPromptPipeline(
            self.prompt_source, *self.operations[1:], other
        )


@registry.register_segment(name="print")
@declare_category("output", title="Print", words="show display output see")
@declare_io(also_reads(same(), "field_list"))
class Print(AbstractSegment[Any, Any]):
    """
    An operation prints and passes on each item from the input stream.
    """

    def __init__(
        self,
        pprint: Annotated[
            bool | None, "If True, uses pformat for pretty printing"
        ] = False,
        field_list: Annotated[
            str | None, "Comma-separated list of fields to extract and print"
        ] = None,
    ):
        super().__init__()
        self.pprint = pprint
        self.field_list = field_list

    def transform(
        self, input_iter: Annotated[Iterable[Any], "Iterable input data"]
    ) -> Iterator[Any]:
        """Execute the operation on an iterable input.

        Yields:
            Each element of the input iterable, unchanged
        """
        for x in input_iter:
            to_print: Any = x
            if self.field_list is not None:
                to_print = data_manipulation.toDict(x, self.field_list)
            # flush so output stays in order with unbuffered/stderr progress
            # output when stdout is redirected to a file or pipe
            print(pformat(to_print) if self.pprint else to_print, flush=True)
            yield x


@registry.register_segment(name="log")
@declare_category("output", title="Write to the log", words="logger record")
@declare_io(also_reads(same(), "field_list"))
class Log(AbstractSegment[Any, Any]):
    """
    An operation that logs each item from the input stream.
    """

    def __init__(
        self,
        level: Annotated[
            str | None, "Logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL)"
        ] = "INFO",
        field_list: Annotated[
            str | None, "Comma-separated list of fields to extract and log"
        ] = None,
        log_name: Annotated[str | None, "Name of the logger to use"] = None,
    ):
        super().__init__()
        self.level = level
        self.field_list = field_list
        self.log_name = log_name
        self.logger = logging.getLogger(log_name)

    def transform(
        self, input_iter: Annotated[Iterable[Any], "Iterable input data"]
    ) -> Iterator[Any]:
        """Execute the operation on an iterable input.

        Yields:
            Each element of the input iterable, unchanged
        """
        for x in input_iter:
            to_log: Any = x
            if self.field_list is not None:
                to_log = data_manipulation.toDict(x, self.field_list)
            self.logger.log(
                logging.getLevelNamesMapping()[self.level or "INFO"], pformat(to_log)
            )
            yield x


@register_source("prompt")
@declare_category("input", title="Type lines while it runs", words="chat type input")
@interact.declare_interaction("asks")
@declare_io(emits=str)
class Prompt(AbstractSource[str]):
    """A source that generates input from a prompt.

    This source will generate input from a prompt until the user enters an EOF.
    It is for creating interactive pipelines.  It uses prompt_toolkit under the
    hood to provide a nice prompt experience.

    Where something other than a terminal hosts the run (the ChatterLang
    Composer), the line is asked for there instead.

    The lines are one stream: ``firstN`` stops the script after the first line, and
    a segment that needs all of its input, such as ``sortBy``, answers when the input
    ends. After an error in a later segment, the segments start again with the next
    line.

    To enable error recovery (continue prompting after downstream errors), this source
    needs to actively consume the downstream pipeline with error handling. This is done
    by overriding the __or__ method to wrap the downstream in error handling.
    """

    def __init__(
        self,
        error_resilient: Annotated[
            bool, "If True, catches downstream errors and continues prompting"
        ] = True,
        history_file: Annotated[PathStr | None, "File to store prompt history"] = None,
    ):
        super().__init__()
        self.history_file = os.path.expanduser(history_file) if history_file else None
        history = FileHistory(self.history_file) if self.history_file else None
        # prompt_toolkit wants a terminal; another host asks in its own way
        self.session: PromptSession[str] | None = (
            PromptSession(history=history)
            if isinstance(interact.get_host(), interact.TerminalHost)
            else None
        )
        self.error_resilient = error_resilient

    def generate(self) -> Iterator[str]:
        if self.session is None:
            while True:
                try:
                    yield interact.ask("line", prompt="> ")
                except interact.InteractionCancelled:
                    return
        while True:
            try:
                user_input = self.session.prompt("> ")
                yield user_input
            except EOFError:
                break
            except KeyboardInterrupt:
                print("\nInterrupted. Press Ctrl+D to exit or continue entering input.")
                continue

    def __or__(self, other: AbstractSegment[Any, Any]) -> Pipeline:
        """Override to add error handling when chaining with other segments."""
        _reject_uncalled(other)
        if self.error_resilient:
            _check_pipe(self, other)
            # Register the downstream relationship
            self.registerDownstream(other)
            other.registerUpstream(self)

            # Return an error-resilient pipeline instead of a regular one
            return ErrorResilientPromptPipeline(self, other)
        # Use default behavior
        return super().__or__(other)


@register_source("echo")
@declare_category("input", title="Fixed values", words="text paste example sample test")
@source(delimiter=",", n=1)
def echo(
    data: Annotated[str, "The input string to split and generate items from"],
    delimiter: Annotated[
        str | None,
        'The delimiter to split the string on; "" (or None) emits the whole string',
    ] = ",",
    n: Annotated[int, "Number of times to emit the data"] = 1,
) -> Iterator[str]:
    """A source that generates input from a string.

    This source will generate input from a string, splitting it on a delimiter,
    and optionally repeating the output n times. With ``delimiter=""`` the
    string is emitted whole, commas and all.
    """
    items = [data] if not delimiter else data.split(delimiter)

    for _ in range(n):
        yield from items


@register_segment("readJsonl")
@declare_category("files", title="Read JSON Lines files", words="json records load")
@field_segment(multi_emit=True)
def readJsonl(
    item: Annotated[PathStr, "The path to the jsonl file"],
) -> Iterator[Any]:
    """Reads each item from the input stream as a path to a jsonl file. Loads each line of
    each file as a json object and yields each individually: a line becomes an
    item, and the keys of an object its fields.

    Not to be confused with the lower-case ``readjsonl`` segment, which yields an
    ``ExtractionResult`` per line like the other ``read<format>`` file readers;
    this segment yields the raw parsed JSON value.

    """
    with open(item) as f:
        for line in f:
            yield json.loads(line)


@register_segment("loadsJsonl")
@declare_category("convert", title="Read JSON Lines text", words="json parse")
@segment()
def loadsJsonl(data: Iterable[str]) -> Iterator[Any]:
    """Deserialize JSONL (JSON Lines) strings from the input stream.

    JSON Lines is a format where each line is a valid JSON object. This segment
    interprets each input string as a single JSON line and parses it into a Python object.
    Useful for processing line-delimited JSON data from files or network streams.

    Each line is expected to be valid JSON; invalid lines will raise an exception.

    Yields:
        Parsed JSON objects from each input line.
    """
    for line in data:
        yield json.loads(line)


@register_segment("dumpsJsonl")
@declare_category("convert", title="Turn into JSON Lines", words="json serialize text")
@segment()
def dumpsJsonl(data: Iterable[Any]) -> Iterator[str]:
    """Serialize items from the input stream as JSON Lines strings.

    JSON Lines is a format where each line is a valid JSON object. This segment
    converts each input item (typically a dict or list) into a JSON string and yields
    one JSON object per line. Useful for writing line-delimited JSON data to files or
    for streaming JSON data across network connections.

    Non-JSON-serializable objects will raise a TypeError; use a preprocessing
    segment if needed to convert objects to JSON-compatible types.

    Yields:
        JSON-serialized strings (one per input item, no trailing newline).
    """
    for item in data:
        yield json.dumps(item)


def _written_io(p: Params) -> IO:
    """Shared by writePickle and writeString: with ``field`` they emit the
    value they wrote; only the first item is replaced with ``first_only``."""
    if p["field"] is None:
        return same()
    written = PathOf(INPUT, p["field"])
    return IO(emits=union(written, INPUT) if p["first_only"] else written)


@register_segment("writePickle")
@declare_category("output", title="Save as a pickle file", words="write python store")
@declare_io(also_reads(_written_io, "field"))
@segment()
def writePickle(
    data: Iterable[Any],
    fname: Annotated[PathStr, "The name of the file to write"],
    field: Annotated[
        str | None, "Field to extract from each item before writing"
    ] = None,
    first_only: Annotated[
        bool, "If True, only the first item in the input stream is written"
    ] = False,
) -> Iterator[Any]:
    """Write items to a pickle file while passing them through the pipeline.

    This segment is a passthrough - it writes to disk as a side effect but yields
    all input items unchanged, allowing further processing downstream. With
    ``field`` it yields the value it wrote (that field of the item) instead of
    the item.

    Pickle format is Python-specific and best used for caching within Python
    applications. For interoperability with other tools, consider JSON or CSV.

    All input items are yielded, regardless of first_only setting. When first_only
    is True, only the first item is written to the file (and, with ``field``,
    replaced by the value written), but all items are still yielded for
    downstream processing.

    The output file is not opened (and any existing file is not truncated) until
    there is something to write, so an upstream failure leaves a pre-existing
    file intact. An input stream that completes without items still produces an
    empty file.
    """
    first = True
    f = None
    path = os.path.expanduser(fname)
    try:
        for item in data:
            if not first_only or first:
                if field is not None:
                    item = data_manipulation.extract_property(
                        item, field, fail_on_missing=True
                    )
                if f is None:
                    f = open(path, "wb")  # noqa: SIM115 -- opened lazily, closed in `finally`
                pickle.dump(item, f)
                first = False
            yield item
        if f is None:
            f = open(path, "wb")  # noqa: SIM115 -- opened lazily, closed in `finally`
    finally:
        if f is not None:
            f.close()


@register_segment("writeString")
@declare_category("output", title="Save as text", words="write file store")
@declare_io(also_reads(_written_io, "field"))
@segment()
def writeString(
    data: Iterable[Any],
    fname: Annotated[PathStr, "The name of the file to write"],
    field: Annotated[
        str | None, "Field to extract from each item before writing"
    ] = None,
    new_line: Annotated[
        bool, "If True, a new line will be written after each item"
    ] = True,
    first_only: Annotated[
        bool, "If True, the segment will write only the first item in the input stream"
    ] = False,
) -> Iterator[Any]:
    """Write string representations of items to a text file while passing them through.

    This segment is a passthrough - it writes to disk as a side effect but yields
    all input items unchanged, allowing further processing downstream. With
    ``field`` it yields the value it wrote (that field of the item) instead of
    the item.

    Each item is converted to a string using str() before writing. Optionally appends
    a newline after each item for line-delimited output.

    All input items are yielded, regardless of first_only setting. When first_only
    is True, only the first item is written to the file (and, with ``field``,
    replaced by the value written), but all items are still yielded for
    downstream processing.

    The output file is not opened (and any existing file is not truncated) until
    there is something to write, so an upstream failure leaves a pre-existing
    file intact. An input stream that completes without items still produces an
    empty file.
    """
    first = True
    f = None
    path = os.path.expanduser(fname)
    try:
        for item in data:
            if not first_only or first:
                if field is not None:
                    item = data_manipulation.extract_property(
                        item, field, fail_on_missing=True
                    )
                if f is None:
                    f = open(path, "w")  # noqa: SIM115 -- opened lazily, closed in `finally`
                f.write(str(item))
                if new_line:
                    f.write("\n")
                first = False
            yield item
        if f is None:
            f = open(path, "w")  # noqa: SIM115 -- opened lazily, closed in `finally`
    finally:
        if f is not None:
            f.close()


def _item_fields(item: Any) -> list[str]:
    """The column names writeCsv takes from an item when no fields are given."""
    if isinstance(item, dict):
        return [str(key) for key in item]
    if hasattr(item, "model_dump"):
        return list(item.model_dump())
    if hasattr(item, "__dict__"):
        return [name for name in vars(item) if not name.startswith("_")]
    raise ValueError(
        f"writeCsv cannot find column names in an item of type "
        f"'{type(item).__name__}'; pass fields, e.g. fields=\"name,size\""
    )


def _csv_io(p: Params) -> IO:
    """Passes items on; reads each column ``fields`` names (a string or a list).

    A missing column is only doubtful when ``fail_on_missing`` is off.
    """
    fields = p["fields"]
    names = fields.split(",") if isinstance(fields, str) else fields or ()
    lenient = p["fail_on_missing"] is False
    return IO(
        tuple(
            Requires(UNKNOWN, name.strip(), "fields", lenient)
            for name in names
            if name.strip() not in ("", "_")
        ),
        INPUT,
    )


@register_segment("writeCsv")
@declare_category(
    "output", title="Save as CSV", words="write export excel spreadsheet file"
)
@declare_io(_csv_io)
@segment()
def writeCsv(
    data: Iterable[Any],
    fname: Annotated[PathStr, "The name of the file to write"],
    fields: Annotated[
        str | list[str] | None,
        "The columns, in order: a comma-separated string or a list. "
        "Each may be a dotted path. Default: the keys of the first item",
    ] = None,
    header: Annotated[bool, "If True, the first row names the columns"] = True,
    delimiter: Annotated[
        str, 'The character between columns; "\\t" (or a tab) writes TSV'
    ] = ",",
    fail_on_missing: Annotated[
        bool, "If True, an item without one of the fields raises an error"
    ] = True,
    default: Annotated[
        Any | None, "The value written for a missing field when not failing"
    ] = "",
) -> Iterator[Any]:
    """Write items as rows of a CSV file while passing them through.

    This segment is a passthrough - it writes to disk as a side effect but yields
    all input items unchanged, allowing further processing downstream.

    Each item is one row. The value of each column is read from the item with
    the field's name, from a dictionary key or an object attribute, the way
    ``fillTemplate`` reads its placeholders; dotted paths reach nested values.
    Without ``fields``, the columns are the keys of the first item (or its
    fields, for a pydantic model). Values containing the delimiter, quotes or
    newlines are quoted by Python's ``csv`` module, so ``readcsv`` reads the
    file back unchanged. Every value is written as ``str`` writes it, and
    ``None`` as an empty cell. ChatterLang strings take no escapes, so
    ``delimiter="\\t"`` (backslash, t) stands for a tab and writes TSV for
    ``readtsv``.

    It declares that it emits the items it receives and reads each of
    ``fields`` from them, so the type check reports a column the incoming
    items do not have: as a mismatch, or as only possible with
    ``fail_on_missing=False``, when ``default`` is written in its place.
    Without ``fields`` it accepts any item whose columns it can name (a
    dictionary, a pydantic model or an object with attributes); anything else
    raises ``ValueError`` on the first item.

    The output file is not opened (and any existing file is not truncated) until
    there is something to write, so an upstream failure leaves a pre-existing
    file intact. An input stream that completes without items produces a file
    holding only the header (an empty file without ``header`` or ``fields``).

    Example:
        ``INPUT FROM "people.csv" | readcsv
        | writeCsv[fname="names.tsv", fields="name,city", delimiter="\\t"]``

        In Python, ``writeCsv(fname="people.csv", fields=["name", "address.city"])``.
    """
    if delimiter == "\\t":
        delimiter = "\t"
    columns: list[str] | None
    if isinstance(fields, str):
        columns = [name.strip() for name in fields.split(",") if name.strip()]
    else:
        columns = list(fields) if fields is not None else None
    f: TextIO | None = None
    writer: CsvWriter | None = None
    path = os.path.expanduser(fname)

    def open_writer() -> "CsvWriter":
        nonlocal f
        f = open(path, "w", newline="", encoding="utf-8")  # noqa: SIM115 -- opened lazily, closed in `finally`
        opened = csv.writer(f, delimiter=delimiter)
        if header and columns is not None:
            opened.writerow(columns)
        return opened

    try:
        for item in data:
            if columns is None:
                columns = _item_fields(item)
            row = [
                data_manipulation.extract_property(
                    item, column, fail_on_missing=fail_on_missing, default=default
                )
                for column in columns
            ]
            if writer is None:
                writer = open_writer()
            writer.writerow(row)
            yield item
        if writer is None:
            open_writer()
    finally:
        if f is not None:
            f.close()


def _path_field_io(p: Params) -> IO:
    """Passes items on; reads a file path from the field ``path_field`` names."""
    return IO((need(p, "path_field", PATH),), INPUT)


@register_segment("fileExistsFilter")
@declare_category("files", title="Keep files that exist", words="filter missing path")
@declare_io(_path_field_io)
@segment()
def FileExistsFilter(
    items: Any,
    path_field: Annotated[str, "Field name containing the file path to check"] = "path",
) -> Iterator[Any]:
    """
    Segment that filters out items where the file path doesn't exist.

    Expects input items (dicts or objects) with a field containing a file path;
    for items that are paths themselves, set ``path_field="_"``.
    Only yields items where the file exists on the filesystem.

    This is useful for handling race conditions where files are deleted
    between watchdog detection and processing, or for filtering out
    temporary files that may have been cleaned up.

    Yields items where the specified path field points to an existing file.
    """
    for item in items:
        path = data_manipulation.extract_property(
            item, path_field, fail_on_missing=isinstance(item, str)
        )
        if path and os.path.exists(path):
            yield item


@register_segment("deleteFile")
@declare_category("files", title="Delete each file", words="remove clean up")
@declare_io(_path_field_io)
@segment()
def DeleteFile(
    items: Any,
    path_field: Annotated[
        str, "Field name containing the file path to delete"
    ] = "source",
) -> Iterator[Any]:
    """
    Segment that deletes source files after yielding items.

    Expects input items as dicts or pydantic objects with a field containing a file path.
    Yields all items unchanged, but deletes the source file after each item is yielded.

    This is useful for cleaning up source files after they've been successfully
    indexed into the vault. Use with caution as deletion is permanent.

    Silently skips deletion if the file doesn't exist or can't be deleted.
    """
    for item in items:
        yield item
        # Delete the file after yielding to ensure downstream processing can complete
        path = data_manipulation.extract_property(
            item, path_field, fail_on_missing=True
        )
        if path and os.path.exists(path):
            try:
                os.remove(path)
            except (OSError, PermissionError) as e:
                # Log but don't fail if we can't delete

                logger.warning(f"Failed to delete {path}: {e}")
