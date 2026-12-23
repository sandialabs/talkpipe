import logging
import re
from collections.abc import Iterable, Iterator
from typing import Annotated, Any

from talkpipe import AbstractSegment, register_segment
from talkpipe.chatterlang import registry
from talkpipe.pipe import core
from talkpipe.pipe.category import declare_category
from talkpipe.pipe.signature import (
    INPUT,
    IO,
    STR,
    UNKNOWN,
    ListOf,
    MapOf,
    Params,
    PathOf,
    Requires,
    Type,
    With,
    also_reads,
    declare_io,
    need,
)
from talkpipe.util.data_manipulation import extract_property

logger = logging.getLogger(__name__)


def _regex_replace_io(p: Params) -> IO:
    """On the whole item it emits the new string; on a field it updates the
    item in place."""
    if p["field"] in (None, "", "_"):
        return IO((Requires(STR),), STR)
    # the new string is put back with item[field] = ..., so a dictionary
    return IO((Requires(MapOf(UNKNOWN)), need(p, "field", STR)), INPUT)


@registry.register_segment("regexReplace")
@declare_category("text", title="Find and replace", words="substitute clean pattern")
@declare_io(_regex_replace_io)
@core.segment()
def regex_replace(
    items: Annotated[Iterable[Any], "Input items to transform"],
    pattern: Annotated[str, "Regular expression pattern to match"],
    replacement: Annotated[
        str, "Replacement string for matched patterns; empty: they are removed"
    ] = "",
    field: Annotated[
        str, "Field to apply transformation to. Use '_' for entire item"
    ] = "_",
    plain: Annotated[
        bool, "Find the pattern as it is written, with no meaning for signs like . + ("
    ] = False,
) -> Iterator[Any]:
    """Transform items by applying regex pattern replacement.

    This segment transforms items by applying a regex pattern replacement to either
    the entire item (if field="_") or a specific field of the item.

    Yields:
        Union[str, dict]: Transformed items. Returns string if field="_", otherwise returns modified item dict.

    An empty field (``None``) stays as it is. When the pattern was in no item,
    that is logged as a warning.

    Raises:
        TypeError: If extracted value is not a string or if item is not subscriptable when field != "_".

    Examples:
        >>> list(regex_replace(["hello world"], r"world", "everyone"))
        ['hello everyone']

        >>> list(
        ...     regex_replace(
        ...         [{"text": "hello world"}], r"world", "everyone", field="text"
        ...     )
        ... )
        [{'text': 'hello everyone'}]
    """
    find = re.compile(re.escape(pattern) if plain else pattern)
    # plain text is put in as it is too: a \\1 in it is no group
    put = (lambda _: replacement) if plain else replacement
    seen = found = 0
    for item in items:
        if "." in field:
            raise ValueError(
                "Nested fields are not supported for regex_replace because it cannot re-insert the changed value with a nested field."
            )
        extracted = extract_property(item, field)
        if extracted is None and field != "_" and field in item:
            yield item
            continue
        if not isinstance(extracted, str):
            where = "" if field == "_" else f" in field '{field}'"
            raise TypeError(
                f"Expected a string{where}, but got {type(extracted)} instead."
            )
        modified, times = find.subn(put, extracted)
        seen, found = seen + 1, found + times
        if field == "_":
            yield modified
        else:
            try:
                item[field] = modified
                yield item
            except TypeError as e:
                raise TypeError(
                    f"Expected something assignable using square brackets, but got {type(item)} instead."
                ) from e
    if seen and not found:
        hint = "" if plain else ". To find signs like . + ( as they are, set plain"
        logger.warning(f"{pattern!r} was found in none of the {seen} items{hint}")


def _fill_null_io(p: Params) -> IO:
    """Dictionaries pass through; a field named as a parameter is added when
    the item does not have it."""
    emitted: Type = INPUT
    for name in p:
        if name not in ("default", "process_metadata", "process_signals"):
            emitted = With(emitted, name, UNKNOWN)
    return IO((Requires(MapOf(UNKNOWN)),), emitted)


@registry.register_segment("fillNull")
@declare_category("items", title="Fill empty fields", words="blank cells missing null")
@declare_io(_fill_null_io)
@core.segment()
def fill_null(
    items: Annotated[Iterable[Any], "An iterable of dictionaries to process"],
    /,
    default: Annotated[
        str, "The default value to use for any None values not specified in kwargs"
    ] = "",
    **kwargs: Any,
) -> Iterator[Any]:
    """
    Fills null (None) values in a sequence of dictionaries with specified defaults.

    This generator function processes dictionaries by replacing None values with either
    a general default value or specific values for named fields.

    Yields:
        dict: The processed dictionary with None values replaced by defaults.

    Raises:
        AssertionError: If any item in the input is not a dictionary.
        TypeError: If any item doesn't support item assignment using square brackets.

    Examples:
        >>> data = [{"a": None, "b": 1}, {"a": 2, "b": None}]
        >>> list(fill_null(data, default="N/A"))
        [{'a': 'N/A', 'b': 1}, {'a': 2, 'b': 'N/A'}]

        >>> list(fill_null(data, b="EMPTY"))
        [{'a': None, 'b': 1}, {'a': 2, 'b': 'EMPTY'}]
    """
    for item in items:
        if not isinstance(item, dict):
            raise TypeError(f"Expected a dictionary, but got {type(item)} instead")
        for k in item:
            if item[k] is None and k not in kwargs:
                item[k] = default
        for field, value in kwargs.items():
            try:
                if field not in item or item[field] is None:
                    item[field] = value
            except TypeError as e:
                raise TypeError(
                    f"Expected something assignable using square brackets, but got {type(item)} instead."
                ) from e
        yield item


@register_segment("makeLists")
@declare_category("convert", title="Gather into lists", words="batch group collect")
@declare_io(
    also_reads(
        lambda p: IO(emits=ListOf(PathOf(INPUT, p["field"]))), "field", lenient=True
    )
)
class MakeLists(AbstractSegment[Any, Any]):
    """Collect items (or one field of each item) into lists.

    With ``num_items`` unset, everything is emitted as one list at the end of
    the stream; otherwise a list is emitted every ``num_items`` items.
    """

    def __init__(
        self,
        num_items: Annotated[
            int | None,
            "Number of items to collect per batch. If None, collect all items",
        ] = None,
        cumulative: Annotated[
            bool,
            "If True, batches are cumulative (growing), if False, batches are fixed-size",
        ] = False,
        field: Annotated[
            str, "Field to extract from each item. Use '_' for the entire item"
        ] = "_",
        ignoreNone: Annotated[
            bool, "If True, skip items whose extracted value is None"
        ] = False,
    ):
        super().__init__()
        self.num_items = num_items
        self.cumulative = cumulative
        self.field = field
        self.ignoreNone = ignoreNone

    def transform(self, input_iter: Iterable[Any]) -> Iterator[Any]:
        """Collect items (or a field from each item) into lists (batches).

        Behavior:
        - field: If field == "_", each original item is collected. Otherwise the value
          of that field (via extract_property) is collected.
        - ignoreNone: If True, items whose extracted value is None are skipped.
        - num_items is None: All (remaining) collected values are yielded once at the end.
        - num_items is an int:
            * Values are accumulated and a list is yielded every time the count
              reaches a multiple of num_items.
            * cumulative = False: the accumulator is cleared after each yield (fixed-size batches).
            * cumulative = True: the accumulator is NOT cleared, so each yielded list
              grows (sliding cumulative window snapshots).
              (cumulative has no effect when num_items is None.)
        The transform always yields lists (copies) so downstream code can safely mutate.

        Common use: When each extracted item is a numeric vector, the yielded list
        can be turned into a matrix (e.g. np.stack(batch)) by downstream code.

        """

        if self.num_items is not None and self.num_items <= 0:
            raise ValueError("num_items must be None or a positive integer")
        accumulated = []
        for datum in input_iter:
            item = extract_property(datum, self.field)
            if item is None and self.ignoreNone:
                continue
            accumulated.append(item)

            # `accumulated` was just appended to, so it is never empty here.
            if self.num_items is not None and len(accumulated) % self.num_items == 0:
                ans = accumulated.copy()
                if not self.cumulative:
                    accumulated = []
                yield ans
        if len(accumulated) > 0:
            yield accumulated.copy()
