"""The rows a run left at a step, as the window reads them. No Qt.

``talkpipe.app.composer.watch`` wrote them, in the run's process.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from talkpipe.pipe.values import (
    has_comma,
    is_blank,
    is_number,
    result_columns,
    to_number,
)

Row = dict[str, Any]


@dataclass
class StepItems:
    """What the last run left at one step."""

    file: Path
    #: The step as it was written when it ran, to know when it has changed.
    step: str = ""
    count: int = 0
    failed: str = ""
    #: Why a run cannot start from these rows; empty when it can.
    not_kept: str = ""
    #: What the step warned about.
    warned: list[str] = field(default_factory=list)
    #: The workflow has changed before this step since.
    stale: bool = False
    #: The run was stopped, so more items may have been to come.
    partial: bool = False
    _read: tuple[int, list[Row]] = field(default=(-1, []), repr=False)

    def take(self, report: dict[str, Any]) -> None:
        self.count = int(report.get("count", self.count))
        self.failed = str(report.get("failed", "")) or self.failed
        self.not_kept = str(report.get("not_kept", ""))
        self.warned = [str(said) for said in report.get("warned", ())]

    @property
    def rows(self) -> list[Row]:
        """Every row kept, read when first asked for."""
        if self._read[0] != self.count:
            found = []
            if self.file.is_file():
                for line in self.file.read_text(encoding="utf-8").splitlines():
                    try:
                        found.append(json.loads(line))
                    except ValueError:
                        break  # the last line of a run being written or stopped
            self._read = (self.count, found)
        return self._read[1]

    @property
    def columns(self) -> list[str]:
        return result_columns(self.rows)


def how_many(count: int) -> str:
    """ "1 item", "1,204 items" """
    return f"{count:,} item{'' if count == 1 else 's'}"


def numbers_as_text(rows: Sequence[Row]) -> list[str]:
    """The columns whose every entry is a number written as text: 872 would
    come after 1000 in them."""
    found = []
    for name in result_columns(rows):
        full = [row[name] for row in rows if not is_blank(row.get(name))]
        if full and all(isinstance(v, str) and to_number(v) is not None for v in full):
            found.append(name)
    return found


def some_not_numbers(rows: Sequence[Row], column: str) -> list[str]:
    """The entries that keep a column which is mostly numbers from being one."""
    full = [row[column] for row in rows if not is_blank(row.get(column))]
    texts = [v for v in full if isinstance(v, str)]
    if not all(isinstance(v, str) or is_number(v) for v in full):
        return []
    odd = [v for v in texts if to_number(v) is None and not has_comma(v)]
    return odd if texts and len(odd) * 2 < len(full) else []


def emptied(before: Sequence[Row], after: Sequence[Row]) -> tuple[str, list[str]]:
    """The first column in which a step left cells empty that were not, and
    what was in them."""
    if len(before) != len(after):
        return "", []
    for name in result_columns(before):
        gone = [
            str(old[name])
            for old, new in zip(before, after, strict=True)
            if not is_blank(old.get(name)) and name in new and is_blank(new[name])
        ]
        # a step that puts the items in another order empties nothing
        blanks = [sum(is_blank(r.get(name)) for r in rows) for rows in (before, after)]
        if gone and blanks[1] > blanks[0]:
            return name, gone
    return "", []
