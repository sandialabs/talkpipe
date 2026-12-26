"""Steps for items with named fields, such as the rows of a table.

The segments here keep, sort, summarize and compare items, wherever those come
from; ``readTable`` (``talkpipe.pipe.read_table``) emits the rows of a file.

They share one rule: **a result that looks right is right.** Where a number
is compared or calculated with, text stops the run with a message naming the
field and the value, a field that is not there stops it with the ones that
are, and an empty value is left out and counted, never taken for zero.
Turning text into numbers is a step of its own, ``asNumbers``.

``as_rows`` lets a function made of these steps take a file, a list of rows or
a DataFrame; ``talkpipe.app.items_app`` runs such a function from the command
line or in a small window.
"""

import logging
import math
import re
import statistics
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Annotated, Any, Literal

from talkpipe.chatterlang.registry import register_segment
from talkpipe.pipe.category import declare_category
from talkpipe.pipe.core import segment
from talkpipe.pipe.read_table import read_files, read_table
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
from talkpipe.pipe.values import (
    Row,
    _names,
    _without_comma,
    cell,
    columns_of,
    has_comma,
    is_blank,
    is_number,
    result_columns,
    to_number,
)

logger = logging.getLogger(__name__)

#: How many items a condition left out: what it is for, so no warning. Whoever
#: runs steps they cannot look into (a window, a command) shows it all the same.
left_out = logging.getLogger(f"{__name__}.left_out")
left_out.setLevel(logging.INFO)  # so that logging.basicConfig() alone shows it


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


#: A number with at most a unit or a currency sign: "12 kg", "1,200.00", "$9".
_AMOUNT = re.compile(r"\s*[-+$€£]?\s*(\d[\d,]*(?:\.\d+)?)\s*[^\d\s:/.,-]*\s*")


def _warn_of_numbers_as_text(field: str, values: list[Any]) -> None:
    """Say so when most of the texts are amounts that sort in another order
    as numbers than as text."""
    texts = [value for value in values if isinstance(value, str)]
    amounts = sorted(
        (text, float(m[1].replace(",", "")))
        for text in texts
        if (m := _AMOUNT.fullmatch(text))
    )
    sizes = [size for _, size in amounts]
    if len(amounts) * 2 > len(values) and sizes != sorted(sizes):
        logger.warning(
            f"sortBy: '{field}' holds text, so it is sorted letter by letter: "
            f"{amounts[0][0]!r} comes before {amounts[-1][0]!r}. To sort by size, make "
            f'it numbers first: asNumbers[fields="{field}"], after regexReplace takes '
            "a unit off."
        )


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
        str | int | float | None,
        "What to compare with; not used by 'is blank' and 'is not blank'",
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
    if rows and column not in result_columns(rows):
        raise ValueError(
            f"{Path(path).name} has no column '{column}'. It has "
            f"{', '.join(result_columns(rows))}. Set column to the one that holds "
            f"what is in '{field}'."
        )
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
    the field holds both numbers and text, and logs a warning when it holds
    numbers written as text, such as ``12 kg``, which sort letter by letter.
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
    if not numbers:
        _warn_of_numbers_as_text(field, [found for found, _ in full])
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
    truths: Counter[Any] = Counter()
    written: dict[Any, str] = {}
    for item in items:
        truth = cell(item, known)
        if is_blank(truth):
            left_out += 1
            continue
        plain = " ".join(str(truth).split())
        number = to_number(truth)
        same = plain.casefold() if number is None else number  # as answers_agree does
        written.setdefault(same, plain)
        truths[same] += 1
        agree = {name: answers_agree(cell(item, name), truth) for name in names}
        right.update(name for name, ok in agree.items() if ok)
        if show == "wrong" and not all(agree.values()):
            yield item
    total = truths.total()
    if not total or show == "wrong":
        return
    common, most = truths.most_common(1)[0]
    for name, count in [
        *((n, right[n]) for n in names),
        (f"always '{written[common]}'", most),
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
        yield from read_files(files, header_row, sheet, skip, name_them=True)
    elif hasattr(data, "to_dict") and hasattr(data, "columns"):
        for row in data.to_dict("records"):
            yield {k: None if is_blank(v) else v for k, v in row.items()}
    else:
        for row in [data] if isinstance(data, Mapping) else data:
            yield dict(row) if isinstance(row, Mapping) else row
