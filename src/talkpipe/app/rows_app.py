"""Running a function of a table on files: from the command line, or in a
small window for someone who has never typed a command.

The composer's *Export…* writes such a function to a file that ends with::

    if __name__ == "__main__":
        rows_command(heat_means)

which gives it both.
"""

import argparse
import csv
import inspect
import logging
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from functools import partial
from typing import Any

from talkpipe.pipe.core import describe_error
from talkpipe.pipe.tables import (
    Row,
    columns_of,
    left_out,
    result_columns,
    to_number,
)

RowsFunction = Callable[..., Iterable[Any]]


def as_dict(row: Any) -> Row:
    """A result as a row; one that is no row is in the column ``result``."""
    if isinstance(row, Mapping):
        return {str(k): v for k, v in row.items()}
    named = {name: getattr(row, name, None) for name in columns_of(row)}
    return named or {"result": row}


def write_rows(rows: Sequence[Any], file: Any, dialect: str = "excel") -> None:
    """Write rows as CSV to an open file."""
    shown = [as_dict(row) for row in rows]
    writer = csv.DictWriter(file, result_columns(shown), dialect=dialect)
    writer.writeheader()
    writer.writerows(shown)


def rows_of_files(
    function: RowsFunction, files: Sequence[str], options: Mapping[str, Any]
) -> list[Row]:
    """What ``function`` makes of each file; with several, which file each
    row is of."""
    result = []
    for name in files:
        for row in function(name, **options):
            shown = as_dict(row)
            result.append({"file": name, **shown} if len(files) > 1 else shown)
    return result


def settings_of(function: RowsFunction) -> list[inspect.Parameter]:
    """The parameters of ``function`` after the table."""
    return list(inspect.signature(function).parameters.values())[1:]


def rows_command(function: RowsFunction, folder: bool = False) -> None:
    """Run a function of a table from the command line.

    ``python heat_means.py tensile.csv --limit 900 -o means.csv`` calls
    ``heat_means("tensile.csv", limit=900)``: the function's other parameters
    are options, with its own defaults. The result is written as CSV, to the
    screen without ``-o``. ``--window`` opens a small window instead.
    ``folder`` says that what it works on is a folder of files.
    """
    about = (inspect.getdoc(function) or "").replace("%", "%%")
    parser = argparse.ArgumentParser(
        description=about, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    what = "folder" if folder else "file"
    parser.add_argument(
        "file", nargs="*", metavar=what, help=f"the {what} or {what}s to work on"
    )
    parser.add_argument("-o", "--output", help="write the result to this CSV file")
    parser.add_argument(
        "--window", action="store_true", help=f"choose the {what} in a small window"
    )
    for setting in settings_of(function):
        parser.add_argument(
            f"--{setting.name.replace('_', '-')}",
            dest=setting.name,
            default=setting.default,
            type=partial(value_like, like=setting.default),
            metavar="VALUE",
            help=f"default: {setting.default}".replace("%", "%%"),
        )
    options = vars(parser.parse_args())
    files, output = options.pop("file"), options.pop("output")
    if options.pop("window"):
        from talkpipe.app.rows_window import open_window

        sys.exit(open_window(function, files, folder))
    if not files:
        parser.error(f"name the {what} to work on, or use --window to choose it")
    # what a step leaves out or cannot read is said here too
    logging.basicConfig(format="Note: %(message)s", level=logging.WARNING)
    left_out.setLevel(logging.INFO)
    try:
        result = rows_of_files(function, files, options)
    except Exception as e:  # whatever a step raises, said in one line
        parser.exit(1, f"Stopped: {describe_error(e)}\n")
    if output:
        with open(output, "w", newline="", encoding="utf-8") as f:
            write_rows(result, f)
        print(f"{len(result)} items written to {output}")
    else:
        write_rows(result, sys.stdout)


def value_like(text: str, like: Any) -> Any:
    """What was typed, as the kind of value ``like`` is."""
    if isinstance(like, bool):
        if text.lower() in ("true", "false"):
            return text.lower() == "true"
        raise argparse.ArgumentTypeError(f"{text!r} is not true or false")
    if isinstance(like, int | float):
        number = to_number(text)
        if number is None:
            raise argparse.ArgumentTypeError(f"{text!r} is not a number")
        return number
    return text
