"""What an item's fields hold: blanks, numbers, text that would be a number.

Shared by the steps for tables, the readers and the Composer.
"""

import math
import re
from collections.abc import Iterable, Mapping
from typing import Any

from talkpipe.util.data_manipulation import extract_property

Row = dict[str, Any]
_NUMBER = re.compile(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?")
#: Digits in groups of three, as in 1,012 or 1,012,500.25.
_GROUPED = re.compile(r"[+-]?\d{1,3}(,\d{3})+(\.\d+)?")
_COMMA = re.compile(r"[+-]?\d+,\d+")
#: The same with points, as in 1.012 or 1.012.500,25: written where the comma
#: is the decimal point.
_POINTED = re.compile(r"[+-]?\d{1,3}(\.\d{3})+(,\d+)?")
_MISSING = object()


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
        if not names:
            there = ' The item is a plain value: for the item itself, use "_".'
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


def _names(listed: str | Iterable[str] | None) -> list[str]:
    if listed is None:
        return []
    parts = listed.split(",") if isinstance(listed, str) else listed
    return [name for part in parts if (name := part.strip())]


def result_columns(rows: Iterable[Any]) -> list[str]:
    """The columns of a result, in the order they first appear."""
    return list(
        dict.fromkeys(name for row in rows for name in columns_of(row) or ["result"])
    )
