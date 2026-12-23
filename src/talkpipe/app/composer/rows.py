"""The rows a run left at a step, as the window reads them, and how many of
the answers in them are right. No Qt.

``talkpipe.app.composer.watch`` wrote them, in the run's process.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from talkpipe.pipe.tables import (
    answers_agree,
    compareAnswers,
    is_blank,
    is_number,
    result_columns,
    to_number,
)

Row = dict[str, Any]


@dataclass
class StepRows:
    """What the last run left at one step."""

    file: Path
    #: The step as it was written when it ran, to know when it has changed.
    step: str = ""
    count: int = 0
    failed: str = ""
    #: Why a run cannot start from these rows; empty when it can.
    not_kept: str = ""
    #: The workflow has changed before this step since.
    stale: bool = False
    _read: tuple[int, list[Row]] = field(default=(-1, []), repr=False)

    def take(self, report: dict[str, Any]) -> None:
        self.count = int(report.get("count", self.count))
        self.failed = str(report.get("failed", "")) or self.failed
        self.not_kept = str(report.get("not_kept", ""))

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
    odd = [v for v in texts if to_number(v) is None]
    return odd if texts and len(odd) * 2 < len(full) else []


@dataclass(frozen=True)
class Score:
    """How many of the answers in a column are right."""

    column: str
    answer: str
    right: int
    of: int
    #: The most common right answer, and what always giving it would get.
    common: str
    guessing: int
    #: Where in the rows the wrong ones are.
    wrong: tuple[int, ...] = ()
    #: How many rows there were, those without a known answer included.
    rows: int = 0

    @property
    def text(self) -> str:
        return f"{self.right} of {self.of} right"

    @property
    def guess_text(self) -> str:
        return f"Always answering '{self.common}' would get {self.guessing}."

    def against(self, earlier: Score) -> str:
        """Which rows changed since a score of the same rows; empty when it
        was of others."""
        if (self.rows, self.answer, self.of) != (
            earlier.rows,
            earlier.answer,
            earlier.of,
        ):
            return ""
        now, then = set(self.wrong), set(earlier.wrong)
        if now == then:
            return ""
        return f"{len(then - now)} now right, {len(now - then)} now wrong"


def score(rows: Sequence[Row], answer: str, given: str) -> Score | None:
    """Compare a column with the right answers; None when there are none."""
    names = result_columns(rows)
    if answer not in names or given not in names:
        return None
    full = [{answer: None, given: None, **row} for row in rows]
    found = list(compareAnswers(answer=answer, given=given)(full))
    if not found:
        return None
    mine, guess = found
    wrong = tuple(
        at
        for at, row in enumerate(full)
        if not is_blank(row[answer]) and not answers_agree(row[given], row[answer])
    )
    common = str(guess["checked"]).removeprefix("always '").removesuffix("'")
    return Score(
        given,
        answer,
        mine["right"],
        mine["of"],
        common,
        guess["right"],
        wrong,
        len(full),
    )


def rivals(rows: Sequence[Row], answer: str, given: str) -> list[Score]:
    """Other columns that answer the same question, and how they do: another
    model's, or those of a rule."""
    known = {str(r.get(answer)).strip().casefold() for r in rows}
    found = []
    for name in result_columns(rows):
        said = {
            str(r[name]).strip().casefold() for r in rows if not is_blank(r.get(name))
        }
        if name not in (answer, given) and said and len(said & known) * 2 > len(said):
            made = score(rows, answer, name)
            if made is not None:
                found.append(made)
    return found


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
        if gone:
            return name, gone
    return "", []


def likely_answers(rows: Sequence[Row]) -> list[str]:
    """Columns that could hold the right answer: few different short values,
    or a name that says so. The likeliest first."""
    said = ("label", "answer", "truth", "actual", "category", "class", "correct")
    ranked = []
    for name in result_columns(rows):
        values = [str(r.get(name)) for r in rows if not is_blank(r.get(name))]
        if not values or max(map(len, values)) > 60:
            continue
        different = len(Counter(values))
        named = any(word in name.lower() for word in said)
        ranked.append((not named, different, name))
    return [name for *_, name in sorted(ranked)]
