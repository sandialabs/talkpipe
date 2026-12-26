"""Reading tables from files: ``readTable``, and what helps to choose its settings.

``readTable`` emits each row of a CSV, TSV, JSON or Excel file as an item, a
dictionary (``{"heat": "A", "yield": 872}``) whose fields are the columns, with
numbers as numbers and an empty cell as ``None``. The segments for such items
are in ``talkpipe.pipe.tables``.
"""

import contextlib
import csv
import glob
import io
import json
import logging
import os
import re
from collections import Counter
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Annotated, Any

from talkpipe.chatterlang.registry import register_source
from talkpipe.pipe.category import declare_category
from talkpipe.pipe.core import source
from talkpipe.pipe.signature import PathStr
from talkpipe.pipe.values import Row, has_comma, is_blank, to_number

logger = logging.getLogger(__name__)

#: 1.234 and 12.345.678, but not 0.125.
_THOUSANDS = re.compile(r"[+-]?[1-9]\d{0,2}(\.\d{3})+")
_JSON = (".jsonl", ".ndjson", ".json")
#: File name endings ``read_table`` reads; anything else is taken for CSV.
TABLE_SUFFIXES = (".csv", ".tsv", ".tab", *_JSON, ".xlsx")


def _decoded(path: Path) -> str:
    data = path.read_bytes()
    if b"\0" in data[:4096] and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise ValueError(
            f"{path.name} is an old kind of Excel file. Save it as .xlsx."
            if path.suffix.lower() == ".xls"
            else f"{path.name} is not a table: it is not a text file."
        )
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")  # what Windows programs write


def _workbook(path: Path) -> Any:
    try:
        from openpyxl import load_workbook
    except ImportError:
        raise ImportError(
            f"Reading {path.name} needs the openpyxl package: pip install "
            '"talkpipe[excel]". Or save the sheet as CSV.'
        ) from None
    return load_workbook(path, read_only=True, data_only=True)


def sheets_in(path: str | Path) -> list[str]:
    """The names of an Excel file's sheets; none for any other file."""
    file = Path(path).expanduser()
    if file.suffix.lower() != ".xlsx":
        return []
    book = _workbook(file)
    try:
        return [page.title for page in book.worksheets]
    finally:
        book.close()


def _grid(path: Path, sheet: str = "") -> list[list[Any]]:
    """The cells of a CSV, TSV or Excel file, line by line."""
    if path.suffix.lower() == ".xlsx":
        book = _workbook(path)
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
    delimiter = _delimiter(path, text)
    return list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))


def _delimiter(path: Path, text: str) -> str:
    if path.suffix.lower() in (".tsv", ".tab"):
        return "\t"
    # the separator found on the most lines, a comma when it is a tie
    lines = [line for line in text.splitlines()[:50] if line.strip()]
    return max(",;\t|", key=lambda d: sum(d in line for line in lines))


def table_files(path: str | Path) -> list[Path]:
    """The tables a path stands for: one file, those in a folder, or those that
    fit a pattern such as ``data/*.csv``, by name. Raises ``FileNotFoundError``
    when there are none."""
    if not str(path).strip():
        raise ValueError("Set path to the table to read.")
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
    if file.suffix.lower() in _JSON:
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
    if not texts or any(
        to_number(first[i]) is not None or has_comma(first[i]) for i in texts
    ):
        return False
    # a number with a decimal comma is one too here
    return any(
        i < len(second) and (to_number(second[i]) is not None or has_comma(second[i]))
        for i in texts
    )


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


def _typed(rows: list[Row], semicolons: bool = False) -> list[Row]:
    """Text columns that hold only numbers become numbers, column by column:
    one entry that is not a number leaves the whole column as it is.

    ``semicolons`` separate the columns where the comma is the decimal sign, and
    there 1.234 is more than a thousand: such a column stays text, with a warning.
    """
    for name in dict.fromkeys(key for row in rows for key in row):
        texts = [row[name] for row in rows if isinstance(row.get(name), str)]
        full = [text for text in texts if text.strip()]
        numeric = bool(full) and all(to_number(text) is not None for text in full)
        pointed = [text for text in full if "." in text] if semicolons else []
        if (
            numeric
            and pointed
            and all(_THOUSANDS.fullmatch(t.strip()) for t in pointed)
        ):
            numeric = False
            logger.warning(
                f"'{name}' was left as text: in {pointed[0].strip()} the point may "
                f'separate thousands. asNumbers[fields="{name}", comma="decimal"] '
                f'reads it so, asNumbers[fields="{name}"] as a decimal point.'
            )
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
    return read_files(files, header_row, sheet, skip, name_them=several)


def read_files(
    files: Sequence[Path], header_row: int | str, sheet: str, skip: int, name_them: bool
) -> list[Row]:
    """The rows of these files as one table, saying which file each is from."""
    rows: list[Row] = []
    as_text: list[Row] = []  # JSON says itself what is a number
    json_rows: list[Row] = []
    semicolons = False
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
        if file.suffix.lower() in _JSON:
            json_rows += read
        else:
            as_text += read
            if file.suffix.lower() != ".xlsx":
                semicolons |= _delimiter(file, _decoded(file)) == ";"
    _typed(as_text, semicolons)
    # a key that JSON leaves out of a row is an empty field of it
    names = dict.fromkeys(name for row in json_rows for name in row)
    for row in json_rows:
        if len(row) < len(names):
            whole = {name: row.get(name) for name in names}
            row.clear()
            row.update(whole)
    return rows


def _rows_of(file: Path, header_row: int | str, sheet: str, skip: int) -> list[Row]:
    suffix = file.suffix.lower()
    if suffix in _JSON:
        text = _decoded(file)
        found: Any = []
        parts = [text] if suffix == ".json" else text.split("\n")
        for number, part in enumerate(parts, 1):
            if suffix != ".json" and not part.strip():
                continue
            try:
                read = json.loads(part)
            except json.JSONDecodeError as e:
                on = "" if suffix == ".json" else f"line {number} of "
                raise ValueError(f"{on}{file.name} is not valid JSON: {e}") from e
            if suffix == ".json":
                found = read
            else:
                found.append(read)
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
    for number, line in enumerate(grid[header_row : header_row + skip], header_row + 1):
        if held := [str(entry) for entry in line if to_number(entry) is not None]:
            logger.warning(
                f"readTable: line {number} of {file.name} was left out, as skip={skip} "
                f"says, but it holds numbers ({', '.join(held[:3])}). If it is data, "
                "set skip to 0 for this file."
            )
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
    such as ``007`` stay text as well. A key that some rows of a JSON file lack is
    ``None`` there. The separator of a CSV file (comma,
    semicolon, tab or bar) is worked out. Excel files need
    ``talkpipe[excel]``.

    Several files, from a folder or a pattern, are read as one table, in the
    order of their names; the field ``file`` says which one a row is from.

    The whole file is read before the first item is emitted. For files too large
    for that, and for items as ``ExtractionResult``, use ``readcsv``.

    Example: ``INPUT FROM readTable[path="tensile.csv"] | print``
    """
    rows = read_table(path, header_row, sheet, skip)
    if not rows:
        others = sheets_in(table_files(path)[0])
        hint = f" Set sheet to one of: {', '.join(others)}." if len(others) > 1 else ""
        logger.warning(f"readTable: '{path}' has no rows under its column names.{hint}")
    yield from rows
