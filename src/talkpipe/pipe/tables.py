"""Steps for items with named fields, such as the rows of a table.

``readTable`` emits each row of a CSV, TSV, JSON or Excel file as an item, a
dictionary (``{"heat": "A", "yield": 872}``) whose fields are the columns, with
numbers as numbers and an empty cell as ``None``. The segments here keep, sort,
summarize and compare items, wherever those come from.

They share one rule: **a result that looks right is right.** Where a number
is compared or calculated with, text stops the run with a message naming the
field and the value, a field that is not there stops it with the ones that
are, and an empty value is left out and counted, never taken for zero.
Turning text into numbers is a step of its own, ``asNumbers``.

``as_rows`` lets a function made of these steps take a file, a list of rows or
a DataFrame; ``talkpipe.app.rows_app`` runs such a function from the command
line or in a small window.
"""

import contextlib
import csv
import glob
import io
import json
import logging
import math
import os
import re
import statistics
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Annotated, Any, Literal

from talkpipe.chatterlang.registry import register_segment, register_source
from talkpipe.pipe.category import declare_category
from talkpipe.pipe.core import segment, source
from talkpipe.pipe.signature import (
    INPUT,
    IO,
    Params,
    PathStr,
    as_type,
    declare_io,
    need,
    need_each,
)
from talkpipe.util.data_manipulation import extract_property

logger = logging.getLogger(__name__)

Row = dict[str, Any]
#: File name endings ``read_table`` reads; anything else is taken for CSV.
#: How many items a condition left out: what it is for, so no warning. Whoever
#: runs steps they cannot look into (a window, a command) shows it all the same.
left_out = logging.getLogger(f"{__name__}.left_out")
left_out.setLevel(logging.INFO)  # so that logging.basicConfig() alone shows it

TABLE_SUFFIXES = (".csv", ".tsv", ".tab", ".jsonl", ".ndjson", ".json", ".xlsx")
_NUMBER = re.compile(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?")
#: Digits in groups of three, as in 1,012 or 1,012,500.25.
_GROUPED = re.compile(r"[+-]?\d{1,3}(,\d{3})+(\.\d+)?")
_COMMA = re.compile(r"[+-]?\d+,\d+")
#: The same with points, as in 1.012 or 1.012.500,25: written where the comma
#: is the decimal point.
_POINTED = re.compile(r"[+-]?\d{1,3}(\.\d{3})+(,\d+)?")
_MISSING = object()


# -- values --------------------------------------------------------------------


def is_blank(value: Any) -> bool:
    """An empty cell: ``None``, text with nothing in it, or not-a-number."""
    if isinstance(value, str):
        return not value.strip()
    return value is None or (isinstance(value, float) and math.isnan(value))


def is_number(value: Any) -> bool:
    """A number, a numpy one included; ``True`` and ``False`` are not."""
    if isinstance(value, bool | str) or value is None:
        return False
    try:
        float(value)
    except (TypeError, ValueError):
        return False
    return True


def to_number(value: Any) -> int | float | None:
    """The number ``value`` is, or that its text says; ``None`` if neither.

    ``"007"`` is an identifier, not a number, and ``"1,250"`` is 1250 in one
    country and 1.25 in another, so neither is read as one.
    """
    if is_number(value):
        return value  # type: ignore[no-any-return]  # checked just above
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not _NUMBER.fullmatch(text):
        return None
    digits = text.lstrip("+-")
    if len(digits) > 1 and digits[0] == "0" and digits[1].isdigit():
        return None
    return int(text) if digits.isdigit() else float(text)


def has_comma(value: Any) -> bool:
    """Whether a text would be a number if it was known what its comma means:
    ``"1,012"`` is 1012 where it separates thousands, else 1.012."""
    text = value.strip() if isinstance(value, str) else ""
    return bool(_GROUPED.fullmatch(text) or _COMMA.fullmatch(text))


def _without_comma(value: Any, comma: str) -> Any:
    """The text with its comma read as ``comma`` says; else as it was."""
    text = value.strip() if isinstance(value, str) else ""
    if comma == "thousands" and _GROUPED.fullmatch(text):
        return text.replace(",", "")
    if comma == "decimal" and (_COMMA.fullmatch(text) or _POINTED.fullmatch(text)):
        return text.replace(".", "").replace(",", ".")
    return value


def cell(item: Any, field: str) -> Any:
    """The value of ``field`` in an item. Raises ``ValueError``, naming the
    fields there are, when it has none called that."""
    if isinstance(item, Mapping) and field in item:  # a name may hold a dot
        return item[field]
    value = extract_property(item, field, default=_MISSING)
    if value is _MISSING:
        names = columns_of(item)
        there = f" The fields are: {', '.join(names)}." if names else ""
        if names and any(n.startswith("column ") for n in names):
            there += (
                " If those are not the column names, header_row says on which line "
                "of the file they are."
            )
        raise ValueError(f"There is no field '{field}'.{there}")
    return value


def columns_of(row: Any) -> list[str]:
    """The names of an item's fields; none for a plain value."""
    if isinstance(row, Mapping):
        return [str(name) for name in row]
    fields = getattr(type(row), "model_fields", None)
    if isinstance(fields, dict):
        return [*fields, *(getattr(row, "model_extra", None) or {})]
    return []


def _not_a_number(field: str, value: Any, doing: str) -> ValueError:
    step = f'a "Read as numbers" step (asNumbers) with fields="{field}"'
    if has_comma(value):
        return ValueError(
            f"'{field}' holds text: {value!r}. Put {step} before this one, and "
            "set its comma to thousands or decimal."
        )
    if to_number(value) is not None:
        return ValueError(
            f"'{field}' holds text, not numbers: {value!r} would be {doing} as "
            f"text, where '872' comes after '1000'. Put {step} before this one."
        )
    return ValueError(
        f"'{field}' has a value that is not a number: {value!r}, which cannot "
        f"be {doing}. If it is a unit on a line under the column names, set skip "
        "to 1 where the table is opened. To leave such values out, put "
        f'{step} and otherwise="blank" before this one.'
    )


def _names(listed: str | Iterable[str] | None) -> list[str]:
    if listed is None:
        return []
    parts = listed.split(",") if isinstance(listed, str) else listed
    return [name for part in parts if (name := part.strip())]


# -- reading -------------------------------------------------------------------


def _decoded(path: Path) -> str:
    data = path.read_bytes()
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")  # what Windows programs write


def _grid(path: Path, sheet: str = "") -> list[list[Any]]:
    """The cells of a CSV, TSV or Excel file, line by line."""
    if path.suffix.lower() == ".xlsx":
        try:
            from openpyxl import load_workbook
        except ImportError:
            raise ImportError(
                f"Reading {path.name} needs the openpyxl package. Install it, or "
                "save the sheet as CSV."
            ) from None
        book = load_workbook(path, read_only=True, data_only=True)
        try:
            if sheet and sheet not in book.sheetnames:
                raise ValueError(
                    f"{path.name} has no sheet '{sheet}'. Its sheets are: "
                    f"{', '.join(book.sheetnames)}."
                )
            page = book[sheet] if sheet else book.worksheets[0]
            return [list(line) for line in page.iter_rows(values_only=True)]
        finally:
            book.close()
    text = _decoded(path)
    delimiter = "\t" if path.suffix.lower() in (".tsv", ".tab") else ","
    if delimiter == ",":
        # the separator found on the most lines, a comma when it is a tie
        lines = [line for line in text.splitlines()[:50] if line.strip()]
        delimiter = max(",;\t|", key=lambda d: sum(d in line for line in lines))
    return list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))


def table_files(path: str | Path) -> list[Path]:
    """The tables a path stands for: one file, those in a folder, or those that
    fit a pattern such as ``data/*.csv``, by name. Raises ``FileNotFoundError``
    when there are none."""
    file = Path(path).expanduser()
    if file.is_file():
        return [file]
    several = file.is_dir() or any(sign in str(file) for sign in "*?[")
    found = file.iterdir() if file.is_dir() else map(Path, glob.glob(str(file)))
    files = sorted(
        f
        for f in found
        if f.is_file()
        and f.suffix.lower() in TABLE_SUFFIXES
        and not f.name.startswith((".", "~$"))
    )
    if not files:
        raise FileNotFoundError(
            f"There are no tables in '{file}'."
            if several
            else f"There is no file '{file}'."
        )
    return files


def pattern_of(paths: Sequence[str | Path]) -> str:
    """A pattern for exactly these tables, or their folder when it holds no other;
    empty when there is neither."""
    files = sorted(map(Path, paths))
    names = [f.name for f in files]
    # letter by letter, on purpose: these are names, not paths
    start = os.path.commonprefix(names)  # noqa: RUF071
    ends = [n[len(start) :][::-1] for n in names]
    end = os.path.commonprefix(ends)[::-1]  # noqa: RUF071
    for tried in (files[0].parent, files[0].parent / f"{start}*{end}"):
        with contextlib.suppress(FileNotFoundError):
            if table_files(tried) == files:
                return str(tried)
    return ""


def raw_lines(path: str | Path, sheet: str = "") -> list[list[Any]]:
    """A file's cells line by line, as they are, to choose ``header_row`` by.
    Empty for a file that has no such line (JSON)."""
    file = Path(path).expanduser()
    if file.suffix.lower() in (".jsonl", ".ndjson", ".json"):
        return []
    return _grid(file, sheet)


def guess_header_row(path: str | Path, sheet: str = "") -> int:
    """Which line of a file has the column names, counted from 1.

    Instruments write lines about the test above the table. The names are
    taken to be on the first line that is as wide as the table and holds no
    number. A guess: show it to a person, and keep what they say.
    """
    lines = [
        [c for c in line if not is_blank(c)] for line in raw_lines(path, sheet)[:200]
    ]
    widths = Counter(len(line) for line in lines if len(line) > 1)
    if not widths:
        return 1
    wide = max(widths, key=lambda width: (widths[width], width))
    for number, line in enumerate(lines, 1):
        if len(line) >= wide and all(to_number(c) is None for c in line):
            return number
    return 1


def _header_line(grid: Sequence[Sequence[Any]], header_row: int | str) -> int:
    """The line with the column names, counted from 1: ``header_row`` itself,
    or the first line on which it stands."""
    if isinstance(header_row, int) or header_row.strip().isdigit():
        return int(header_row)
    wanted = " ".join(header_row.split())
    for number, line in enumerate(grid, 1):
        if any(not is_blank(c) and " ".join(str(c).split()) == wanted for c in line):
            return number
    raise ValueError(
        f"No line has '{wanted}' on it, which is how the line with the column names "
        "is found. Set header_row to a column name this file has, or to the number "
        "of the line."
    )


def header_name(path: str | Path, at: int, sheet: str = "") -> str:
    """A column name on line ``at`` by which that line can be found; empty
    when there is none."""
    grid = raw_lines(path, sheet)
    names = grid[at - 1] if at <= len(grid) else []
    for name in names:
        text = "" if is_blank(name) else " ".join(str(name).split())
        if text and not text.isdigit() and _header_line(grid, text) == at:
            return text
    return ""


def units_under(path: str | Path, header_row: int | str = 1, sheet: str = "") -> bool:
    """Whether the line under the column names looks like units: text only,
    in columns that hold numbers from the next line on."""
    grid = raw_lines(path, sheet)
    try:
        at = _header_line(grid, header_row)
    except ValueError:
        return False
    if len(grid) < at + 2:
        return False
    first, second = grid[at], grid[at + 1]
    texts = [i for i, c in enumerate(first) if not is_blank(c)]
    if not texts or any(to_number(first[i]) is not None for i in texts):
        return False
    return any(i < len(second) and to_number(second[i]) is not None for i in texts)


def _header(cells: Sequence[Any], width: int) -> list[str]:
    names: list[str] = []
    for index in range(width):
        given = cells[index] if index < len(cells) else None
        name = "" if is_blank(given) else " ".join(str(given).split())
        name = name or f"column {index + 1}"
        base, again = name, 2
        while name in names:
            name, again = f"{base} ({again})", again + 1
        names.append(name)
    return names


def _typed(rows: list[Row]) -> list[Row]:
    """Text columns that hold only numbers become numbers, column by column:
    one entry that is not a number leaves the whole column as it is."""
    for name in dict.fromkeys(key for row in rows for key in row):
        texts = [row[name] for row in rows if isinstance(row.get(name), str)]
        full = [text for text in texts if text.strip()]
        numeric = bool(full) and all(to_number(text) is not None for text in full)
        for row in rows:
            value = row.get(name)
            if isinstance(value, str):
                if not value.strip():
                    row[name] = None
                elif numeric:
                    row[name] = to_number(value)
    return rows


def read_table(
    path: str | Path, header_row: int | str = 1, sheet: str = "", skip: int = 0
) -> list[Row]:
    """The rows of a CSV, TSV, JSON, JSON Lines or Excel file, or of several.

    See the ``readTable`` source, which emits them one by one.
    """
    files = table_files(path)
    several = files != [Path(path).expanduser()]
    return _read_all(files, header_row, sheet, skip, name_them=several)


def _read_all(
    files: Sequence[Path], header_row: int | str, sheet: str, skip: int, name_them: bool
) -> list[Row]:
    """The rows of these files as one table, saying which file each is from."""
    rows: list[Row] = []
    as_text: list[Row] = []  # JSON says itself what is a number
    for file in files:
        try:
            read = _rows_of(file, header_row, sheet, skip)
        except ValueError as e:
            if len(files) == 1:
                raise
            raise ValueError(f"{file.name}: {e}") from e
        if name_them:
            # a table that has such a column keeps it
            read = [{"file": file.name, **row} for row in read]
        rows += read
        if file.suffix.lower() not in _JSON:
            as_text += read
    _typed(as_text)
    return rows


_JSON = (".jsonl", ".ndjson", ".json")


def _rows_of(file: Path, header_row: int | str, sheet: str, skip: int) -> list[Row]:
    suffix = file.suffix.lower()
    if suffix in (".jsonl", ".ndjson", ".json"):
        text = _decoded(file)
        found = (
            json.loads(text)
            if suffix == ".json"
            else [json.loads(line) for line in text.splitlines() if line.strip()]
        )
        listed = found if isinstance(found, list) else [found]
        return [dict(r) if isinstance(r, dict) else {"value": r} for r in listed]
    grid = _grid(file, sheet)
    header_row = _header_line(grid, header_row)
    if header_row < 1 or skip < 0:
        raise ValueError("header_row counts lines from 1, and skip from 0.")
    if len(grid) < header_row:
        raise ValueError(
            f"{file.name} has {len(grid)} lines, so line {header_row} cannot hold "
            "the column names."
        )
    below = grid[header_row + skip :]
    lines = [line for line in below if not all(map(is_blank, line))]
    width = max((len(line) for line in (grid[header_row - 1], *lines)), default=0)
    names = _header(grid[header_row - 1], width)
    return [
        {n: line[i] if i < len(line) else None for i, n in enumerate(names)}
        for line in lines
    ]


@register_source("readTable")
@declare_category(
    "input",
    title="Open a table",
    words="csv excel xlsx spreadsheet tsv data file files several load concat append",
)
@source()
def readTable(
    path: Annotated[
        PathStr,
        "The file: CSV, TSV, JSON, JSON Lines or Excel (.xlsx). Or a folder of such "
        "files with the same columns, or a pattern such as data/*.csv",
    ],
    header_row: Annotated[
        int | str,
        "The line with the column names: its number, counted from 1, or one of the "
        "names, to find it in every file; what is above is left out",
    ] = 1,
    sheet: Annotated[str, "The sheet of an Excel file; empty: the first one"] = "",
    skip: Annotated[
        int, "How many lines under the column names to leave out, such as units"
    ] = 0,
) -> Iterator[dict[str, Any]]:
    """Read a table from a file: each row becomes an item, each column a field.

    A column that holds only numbers is read as numbers, and an empty cell is
    ``None``. A column with even one entry that is not a number (a unit, a
    note) stays text, so nothing is changed or lost without a word; identifiers
    such as ``007`` stay text as well. The separator of a CSV file (comma,
    semicolon, tab or bar) is worked out. Excel files need the ``openpyxl``
    package.

    Several files, from a folder or a pattern, are read as one table, in the
    order of their names; the field ``file`` says which one a row is from.

    The whole file is read before the first item is emitted. For files too large
    for that, and for items as ``ExtractionResult``, use ``readcsv``.

    Example: ``INPUT FROM readTable[path="tensile.csv"] | print``
    """
    yield from read_table(path, header_row, sheet, skip)


# -- keeping and changing items --------------------------------------------------

Comparison = Literal[
    "is",
    "is not",
    ">",
    ">=",
    "<",
    "<=",
    "contains",
    "does not contain",
    "is blank",
    "is not blank",
]
_SAME_AS = {"=": "is", "==": "is", "!=": "is not", "<>": "is not"}
_ORDER: dict[str, Callable[[Any, Any], bool]] = {
    ">": lambda a, b: a > b,
    ">=": lambda a, b: a >= b,
    "<": lambda a, b: a < b,
    "<=": lambda a, b: a <= b,
}
_COMPARISONS = tuple(Comparison.__args__)  # type: ignore[attr-defined]  # a Literal


def _field_io(p: Params) -> IO:
    return IO((need(p, "field"),), INPUT)


def _fields_io(p: Params) -> IO:
    return IO(need_each(p, "fields"), INPUT)


def _alike(one: Any, other: Any) -> bool:
    """The same number, or the same text whatever its case and spacing."""
    first, second = to_number(one), to_number(other)
    if first is not None and second is not None:
        return first == second
    return (
        " ".join(str(one).split()).casefold() == " ".join(str(other).split()).casefold()
    )


def _spelled(text: str) -> str:
    """What two spellings of one name have in common: not its capitals, nor
    whether spaces, hyphens or underscores are between its words."""
    return " ".join(re.split(r"[\s_-]+", text.strip())).casefold()


def _warn_of_lookalikes(names: Sequence[str], keys: Iterable[tuple[Any, ...]]) -> None:
    """Log the groups that differ only in case or spacing: they are most
    likely one group, and its numbers are then split without a word."""
    for at, name in enumerate(names):
        spelled: dict[str, dict[str, None]] = {}
        for key in keys:
            if isinstance(key[at], str):
                spelled.setdefault(_spelled(key[at]), {})[key[at]] = None
        same = [list(ways) for ways in spelled.values() if len(ways) > 1]
        if same:
            pairs = "; ".join(" and ".join(map(repr, ways)) for ways in same[:3])
            logger.warning(
                f"{name!r} has groups that differ only in capitals, spaces or hyphens, and "
                f"are counted apart: {pairs}"
            )


@register_segment("keepWhere")
@declare_category(
    "items",
    title="Keep items where…",
    words="filter rows select only above below greater less than remove drop exclude where condition search",
)
@declare_io(_field_io)
@segment()
def keepWhere(
    items: Iterable[Any],
    field: Annotated[str, "The field to look at"],
    compare: Annotated[Comparison, "How to compare it with the value"] = "is",
    value: Annotated[
        str | int | float | None, "What to compare with; not used by is blank"
    ] = None,
) -> Iterator[Any]:
    """Keep the items whose field compares as asked, and drop the others.

    ``compare`` is one of ``is``, ``is not``, ``>``, ``>=``, ``<``, ``<=``,
    ``contains``, ``does not contain``, ``is blank`` and ``is not blank``.
    Text is compared whatever its case. An item with an empty value is never more
    or less than anything, so ``>`` and its kin leave it out; how many is
    logged.

    Raises ``ValueError`` when the field is not there, and when text would be
    ordered against a number: ``"872" > "1000"`` is true of text.

    Example: ``| keepWhere[field="Yield MPa", compare=">", value=1000]``
    """
    how = _SAME_AS.get(compare, compare)
    if how not in _COMPARISONS:
        raise ValueError(
            f"compare is {compare!r}. It can be one of: {', '.join(_COMPARISONS)}."
        )
    if value is None and "blank" not in how:
        raise ValueError(f"keepWhere '{how}' needs a value to compare {field!r} with.")
    number = to_number(value)
    # text is ordered as text, which is right for dates written year first
    limit: Any = value if number is None else number
    blanks = others = 0
    for item in items:
        found = cell(item, field)
        blank = is_blank(found)
        if how in _ORDER:
            if blank:
                blanks += 1
                continue
            if is_number(limit) and not is_number(found):
                raise _not_a_number(field, found, "compared")
            if is_number(found) and not is_number(limit):
                raise ValueError(
                    f"'{field}' holds numbers and the value to compare with is "
                    f"the text {value!r}."
                )
            keep = _ORDER[how](found, limit)
        elif "blank" in how:
            keep = blank == (how == "is blank")
        elif "contain" in how:
            inside = not blank and str(value).casefold() in str(found).casefold()
            keep = inside == (how == "contains")
        else:
            keep = (not blank and _alike(found, value)) == (how == "is")
        others += not keep
        if keep:
            yield item
    if others:
        limit = "" if "blank" in how else f" {value!r}"
        left_out.info(
            f"{others} item{'s' if others > 1 else ''} left out: only where "
            f"'{field}' {how}{limit} is kept"
        )
    if blanks:
        logger.warning(
            f"{blanks} item{'s' if blanks > 1 else ''} with no '{field}' left out"
        )


@register_segment("asNumbers")
@declare_category(
    "calculate",
    title="Read as numbers",
    words="convert numeric number text cast units decimal comma european",
)
@declare_io(_fields_io)
@segment()
def asNumbers(
    items: Iterable[Any],
    fields: Annotated[str, "The fields to read as numbers, separated by commas"],
    otherwise: Annotated[
        Literal["stop", "blank"],
        "What to do with an entry that is not a number: stop the run, or leave "
        "the field empty",
    ] = "stop",
    comma: Annotated[
        Literal["ask", "thousands", "decimal"],
        "What a comma means: with thousands 1,012 is 1012, with decimal it is "
        "1.012 and 1.300 is 1300; with ask an entry with a comma stops the run",
    ] = "ask",
) -> Iterator[Any]:
    """Read text as numbers in the fields named, and pass every item on.

    An entry that is not a number stops the run and is named, unless
    ``otherwise`` is ``blank``: the field is then emptied, and which were is
    logged. Empty fields stay empty. A number with a comma always stops the run
    until ``comma`` says what it means, since it is a number.

    Example: ``| asNumbers[fields="Yield MPa,Elongation"]``
    """
    if otherwise not in ("stop", "blank"):
        raise ValueError(f"otherwise is {otherwise!r}. It can be stop or blank.")
    if comma not in ("ask", "thousands", "decimal"):
        raise ValueError(f"comma is {comma!r}. It can be ask, thousands or decimal.")
    names = _names(fields)
    emptied: dict[str, list[str]] = {}
    pointed: dict[str, list[str]] = {}
    for item in items:
        for name in names:
            found = cell(item, name)
            text = _without_comma(found, comma)
            number = None if is_blank(found) else to_number(text)
            if comma == "decimal" and text is not found and "," not in found:
                pointed.setdefault(name, []).append(found.strip())
            if number is None and not is_blank(found):
                if has_comma(found):
                    raise ValueError(
                        f"'{name}' has {found!r}. Set comma to thousands if it "
                        "separates thousands, or to decimal if it is the decimal "
                        "point."
                    )
                if otherwise == "stop":
                    raise ValueError(
                        f"'{name}' has {found!r}, which is not a number. Set "
                        '"otherwise" to "blank" to leave such fields empty.'
                    )
                emptied.setdefault(name, []).append(str(found))
            if isinstance(item, dict):
                item[name] = number
            else:
                setattr(item, name, number)
        yield item
    for name, entries in emptied.items():
        logger.warning(
            f"'{name}': {len(entries)} not a number and left empty: {_some(entries)}"
        )
    for name, entries in pointed.items():
        logger.warning(
            f"'{name}': the point in {_some(entries)} was read as separating "
            "thousands, since a comma is the decimal point here"
        )


def _some(entries: Iterable[str]) -> str:
    """The first few different entries, to name them in a message."""
    different = list(dict.fromkeys(entries))
    more = " and others" if len(different) > 5 else ""
    return ", ".join(repr(e[:40]) for e in different[:5]) + more


@register_segment("sameSpelling")
@declare_category(
    "text",
    title="Make spellings the same",
    words="tidy clean trim strip spaces blanks capital lowercase uppercase case "
    "normalize names groups typos synonym abbreviation merge",
)
@declare_io(_fields_io)
@segment()
def sameSpelling(
    items: Iterable[Any],
    fields: Annotated[str, "The fields to tidy, separated by commas"],
    spelling: Annotated[
        Literal["first", "lower", "upper"],
        "Which spelling they get: the first one seen, which can differ from file "
        "to file, or all lower or upper case, which cannot",
    ] = "first",
    names: Annotated[
        str,
        "Other names for the same thing, such as SR=stress relieved, "
        "STA=solution treated and aged",
    ] = "",
) -> Iterator[Any]:
    """Give texts that differ only in capitals, spaces or hyphens one spelling.

    ``T6``, ``T6`` with a space after it and ``t6`` all become ``T6``, so that
    they are one group; ``as-cast`` and ``As cast`` are one too. Spaces around a
    text go and several become one. To compare or join the results of several
    files, set ``spelling`` to ``lower`` or ``upper``, which also turn hyphens
    and underscores into spaces: which one is seen first depends on the file.

    Example: ``| sameSpelling[fields="Heat treatment"]``

    Example: ``| sameSpelling[fields="Service,Team", spelling="lower"]``
    """
    if spelling not in ("first", "lower", "upper"):
        raise ValueError(f"spelling is {spelling!r}. It can be first, lower or upper.")
    listed = _names(fields)
    also: dict[str, str] = {}
    for pair in _names(names):
        short, equals, means = pair.partition("=")
        if not (short.strip() and equals and means.strip()):
            raise ValueError(f"names has {pair!r}. Write it as: other name=name.")
        also[_spelled(short)] = means.strip()
    first: dict[tuple[str, str], str] = {}
    for item in items:
        for name in listed:
            found = cell(item, name)
            if not isinstance(found, str):
                continue
            plain = " ".join(also.get(_spelled(found), found).split())
            same = _spelled(plain)
            if spelling == "first":
                same = first.setdefault((name, same), plain)
            elif spelling == "upper":
                same = same.upper()
            if isinstance(item, dict):
                item[name] = same
            else:
                setattr(item, name, same)
        yield item


@register_segment("dropRepeats")
@declare_category(
    "items",
    title="Drop repeats",
    words="duplicates duplicate unique distinct dedup repeated twice remove",
)
@declare_io(_fields_io)
@segment()
def dropRepeats(
    items: Iterable[Any],
    fields: Annotated[
        str,
        "The fields that make two items the same, separated by commas; empty: all "
        "of them",
    ] = "",
) -> Iterator[Any]:
    """Pass each item on the first time only.

    Two items are the same when every field is, or every field named. What was
    seen is remembered exactly; for a stream without an end,
    ``distinctBloomFilter`` needs less memory and now and then drops an item
    that is no repeat.

    Example: ``| dropRepeats[fields="Specimen"]``
    """
    names = _names(fields)
    seen: set[str] = set()
    repeats = 0
    for item in items:
        if names:
            key = repr([cell(item, name) for name in names])
        elif isinstance(item, Mapping):
            key = repr(sorted(item.items(), key=lambda pair: str(pair[0])))
        else:
            key = repr(item)
        if key not in seen:
            seen.add(key)
            yield item
        else:
            repeats += 1
    if repeats:
        left_out.info(f"{repeats} repeat{'s' if repeats > 1 else ''} left out")
    elif len(seen) > 1:
        what = f"in {', '.join(names)}" if names else "in every field"
        hint = "" if names else ". Name the fields that make two items the same"
        left_out.info(f"no repeats: no two items are the same {what}{hint}")


def _look_up_io(p: Params) -> IO:
    return IO((need(p, "field"),), as_type(dict[str, Any]))


def _same_key(value: Any) -> Any:
    """What two entries of a key have in common: 7 and "7 " are the same."""
    number = to_number(value)
    return str(value).strip() if number is None else float(number)


@register_segment("lookUp")
@declare_category(
    "items",
    title="Look up in a second table",
    words="join merge vlookup match combine two tables add columns lookup",
)
@declare_io(_look_up_io)
@segment()
def lookUp(
    items: Iterable[Any],
    field: Annotated[str, "The field to look up, such as Batch"],
    path: Annotated[PathStr, "The second table: a CSV, Excel or JSON file"],
    column: Annotated[
        str, "The column of the second table to find it in; empty: the same name"
    ] = "",
    add: Annotated[
        str, "The columns to add, separated by commas; empty: all the others"
    ] = "",
    header_row: Annotated[
        int | str, "The line of the second table with the column names, or one of them"
    ] = 1,
) -> Iterator[Any]:
    """Add columns of a second table to each item, found by a field both have.

    Every item is passed on. One that is not in the second table gets empty
    fields, and the log says how many those were and names some. Capitals and
    spelling must agree (see ``sameSpelling``); ``7`` and ``"7"`` are the same.

    Raises ``ValueError`` when an entry is in the second table twice, or when a
    column to add has the name of a field the item has already.

    Example: ``| lookUp[field="Batch", path="heat_treatments.csv"]``
    """
    column = column or field
    table: dict[Any, Row] = {}
    rows = read_table(path, header_row)
    for row in rows:
        found = cell(row, column)
        if is_blank(found):
            continue
        if table.setdefault(_same_key(found), row) != row:
            raise ValueError(
                f"{found!r} is in '{column}' of {Path(path).name} more than once, with "
                "different entries. Leave one row for each there."
            )
    there = result_columns(rows)
    wanted = _names(add) or [name for name in there if name != column]
    if unknown := [name for name in wanted if name not in there]:
        raise ValueError(
            f"{Path(path).name} has no column {', '.join(map(repr, unknown))}. It has "
            f"{', '.join(there)}."
        )
    missing: Counter[str] = Counter()
    for item in items:
        value = cell(item, field)
        found_row = None if is_blank(value) else table.get(_same_key(value))
        if found_row is None:
            missing["(empty)" if is_blank(value) else str(value)] += 1
        for name in wanted:
            if name in columns_of(item):
                raise ValueError(
                    f"The items have a field '{name}' already. Set add to the columns "
                    "to take from the second table."
                )
        for name in wanted:
            item[name] = None if found_row is None else found_row.get(name)
        yield item
    if missing:
        some = ", ".join(list(missing)[:5]) + (", …" if len(missing) > 5 else "")
        logger.warning(
            f"{missing.total()} items not found in {Path(path).name}, and left without "
            f"its columns: {some}"
        )


@register_segment("sortBy")
@declare_category(
    "items", title="Sort", words="order rank largest smallest arrange top"
)
@declare_io(_field_io)
@segment()
def sortBy(
    items: Iterable[Any],
    field: Annotated[str, "The field to sort by"],
    descending: Annotated[bool, "The largest first"] = False,
) -> Iterator[Any]:
    """Sort the items by a field, once all of them have arrived.

    Items with an empty value come last, either way. Raises ``ValueError`` when
    the field holds both numbers and text.
    """
    full: list[tuple[Any, Any]] = []
    empty = []
    for item in items:
        found = cell(item, field)
        if is_blank(found):
            empty.append(item)
        else:
            full.append((found, item))
    numbers = sum(is_number(found) for found, _ in full)
    if 0 < numbers < len(full):
        raise _not_a_number(
            field, next(f for f, _ in full if not is_number(f)), "sorted"
        )
    full.sort(key=lambda pair: pair[0], reverse=descending)
    yield from (item for _, item in full)
    yield from empty


# -- summing up --------------------------------------------------------------------


def _p95(numbers: list[Any]) -> Any:
    return sorted(numbers)[max(0, math.ceil(0.95 * len(numbers)) - 1)]


_ALSO = {"average": "mean", "std": "sd", "stdev": "sd", "standard deviation": "sd"}
_STATS: dict[str, Callable[[list[Any]], Any]] = {
    "count": len,
    "sum": sum,
    "mean": statistics.fmean,
    "median": statistics.median,
    "min": min,
    "max": max,
    "sd": lambda numbers: statistics.stdev(numbers) if len(numbers) > 1 else None,
    "p95": _p95,
}


def summary_fields(value: str, stats: str) -> dict[str, str]:
    """The field ``summarizeBy`` puts each statistic in: ``mean Yield MPa`` for
    the mean of ``Yield MPa``, and plain ``count``."""
    if not value:
        return {"count": "count"}
    wanted = [_ALSO.get(name.lower(), name) for name in _names(stats)]
    return {name: name if name == "count" else f"{name} {value}" for name in wanted}


def _summary_io(p: Params) -> IO:
    value = p["value"]
    read = need_each(p, "by")
    return IO((*read, need(p, "value")) if value else read, _ROW)


_ROW = as_type(dict[str, Any])


@register_segment("summarizeBy")
@declare_category(
    "calculate",
    title="Average by group",
    words="average mean median group sum total count pivot statistics standard deviation min max percentile p95 aggregate summarize",
)
@declare_io(_summary_io)
@segment()
def summarizeBy(
    items: Iterable[Any],
    by: Annotated[
        str, "The field to group by, or several separated by commas; empty: all items"
    ] = "",
    value: Annotated[
        str, "The field with the numbers to summarize; empty: count items"
    ] = "",
    stats: Annotated[
        str,
        "What to work out, separated by commas: count, sum, mean, median, min, "
        "max, sd (sample), p95 (nearest rank)",
    ] = "count,mean,min,max",
) -> Iterator[dict[str, Any]]:
    """Count, average and the like, one item for each group.

    Each result is named after its field, as in ``mean Yield MPa``. ``count`` is how many numbers went into the result. An empty value is left
    out, never taken for zero, and ``blanks`` says how many were. Groups come
    in the order they were first seen; without ``by`` there is one, of all items.

    Raises ``ValueError`` when ``value`` holds text.

    Example: ``| summarizeBy[by="heat treatment", value="Yield MPa"]``
    """
    groups = _names(by)
    wanted = summary_fields(value, stats)
    unknown = [name for name in wanted if name not in _STATS]
    if unknown:
        raise ValueError(
            f"stats has {', '.join(map(repr, unknown))}. It can be: {', '.join(_STATS)}."
        )
    numbers: dict[tuple[Any, ...], list[Any]] = {}
    blanks: Counter[tuple[Any, ...]] = Counter()
    for item in items:
        key = tuple(cell(item, name) for name in groups)
        kept = numbers.setdefault(key, [])
        found = cell(item, value) if value else 1
        if is_blank(found):
            blanks[key] += 1
        elif is_number(found):
            kept.append(found)
        else:
            raise _not_a_number(value, found, "calculated with")
    _warn_of_lookalikes(groups, numbers)
    for key, kept in numbers.items():
        summary: Row = dict(zip(groups, key, strict=True))
        if not value:
            yield {**summary, "count": len(kept)}
            continue
        for name, into in wanted.items():
            # nothing to average is no average, not zero
            summary[into] = _STATS[name](kept) if kept or name == "count" else None
        yield {**summary, "blanks": blanks[key]}


# -- checking against known answers --------------------------------------------------


def answers_agree(one: Any, other: Any) -> bool:
    """Whether two answers are the same: equal numbers, or the same text
    whatever its case and spacing. An empty answer agrees with nothing."""
    return not (is_blank(one) or is_blank(other)) and _alike(one, other)


@register_segment("compareAnswers")
@declare_category(
    "calculate",
    title="Compare with known answers",
    words="accuracy check test evaluate correct score validate benchmark baseline",
)
@declare_io(lambda p: IO((*need_each(p, "known"), *need_each(p, "check")), _ROW))
@segment()
def compareAnswers(
    items: Iterable[Any],
    known: Annotated[str, "The field with the answer known to be right"],
    check: Annotated[
        str, "The field to check, such as a model's; or several separated by commas"
    ],
    show: Annotated[
        Literal["score", "wrong"],
        "score counts the right ones; wrong passes on the items where a checked "
        "field is not the known answer",
    ] = "score",
) -> Iterator[Any]:
    """How many answers are right, one item for each field checked.

    The last item is what always giving the most common answer would get: a
    result to beat before believing any other. Items without a known answer are
    left out, and ``left_out`` says how many; an empty field to check counts as
    wrong. With ``show`` set to ``wrong`` the items that are wrong pass on
    instead, as they are.

    Example: ``| compareAnswers[known="label", check="by_model,by_rule"]``
    """
    if show not in ("score", "wrong"):
        raise ValueError(f"show is {show!r}. It can be score or wrong.")
    names = _names(check)
    left_out = 0
    right: Counter[str] = Counter()
    truths: Counter[str] = Counter()
    for item in items:
        truth = cell(item, known)
        if is_blank(truth):
            left_out += 1
            continue
        truths[" ".join(str(truth).split())] += 1
        agree = {name: answers_agree(cell(item, name), truth) for name in names}
        right.update(name for name, same in agree.items() if same)
        if show == "wrong" and not all(agree.values()):
            yield item
    total = truths.total()
    if not total or show == "wrong":
        return
    common, most = truths.most_common(1)[0]
    for name, count in [
        *((n, right[n]) for n in names),
        (f"always '{common}'", most),
    ]:
        yield {
            "checked": name,
            "right": count,
            "of": total,
            "percent": round(100 * count / total, 1),
            "left_out": left_out,
        }


# -- outside a workflow -----------------------------------------------------------


def as_rows(
    data: Any, header_row: int | str = 1, sheet: str = "", skip: int = 0
) -> Iterator[Any]:
    """The rows of whatever holds a table: the path of a file, a pandas
    DataFrame, one row, or an iterable of rows (each copied, so that a step
    that adds a column leaves the caller's own rows alone). A list of paths is
    read as one table, as a folder is."""
    if isinstance(data, str | Path):
        yield from read_table(data, header_row, sheet, skip)
    elif (
        isinstance(data, list | tuple)
        and data
        and all(isinstance(one, str | Path) for one in data)
    ):
        files = [Path(one).expanduser() for one in data]
        yield from _read_all(files, header_row, sheet, skip, name_them=True)
    elif hasattr(data, "to_dict") and hasattr(data, "columns"):
        for row in data.to_dict("records"):
            yield {k: None if is_blank(v) else v for k, v in row.items()}
    else:
        for row in [data] if isinstance(data, Mapping) else data:
            yield dict(row) if isinstance(row, Mapping) else row


def result_columns(rows: Iterable[Any]) -> list[str]:
    """The columns of a result, in the order they first appear."""
    return list(
        dict.fromkeys(name for row in rows for name in columns_of(row) or ["result"])
    )
