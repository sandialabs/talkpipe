"""Math operations for pipe: random numbers, ranges, scaling, and comparison filters.

Provides sources (randomInts, range) and segments (scale, eq, neq, gt, gte, lt, lte)
for numeric pipelines.
"""

from collections.abc import Callable, Iterable, Iterator
from typing import Annotated, Any

from numpy import random

from talkpipe.chatterlang import registry
from talkpipe.pipe import core
from talkpipe.pipe.category import declare_category
from talkpipe.pipe.signature import INPUT, IO, Params, declare_io, need
from talkpipe.util.data_manipulation import extract_property


@registry.register_source(name="randomInts")
@declare_category("input", title="Random numbers", words="random integers sample test")
@core.source(n=10, lower=0, upper=100)
def randomInts(
    n: Annotated[int, "Number of random integers to generate"],
    lower: Annotated[int, "Lower bound (inclusive)"],
    upper: Annotated[int, "Upper bound (exclusive)"],
) -> Iterable[int]:
    """Generate n random integers between lower and upper."""
    yield from random.randint(lower, upper, n)


@registry.register_segment(name="scale")
@declare_category("calculate", title="Multiply by a number", words="times factor")
@core.segment(multiplier=2)
def scale(
    items: Iterable[int | float],
    multiplier: Annotated[int | float, "Value to multiply each item by"],
) -> Iterable[int | float]:
    """Scale each item in the input stream by the multiplier."""
    for x in items:
        yield x * multiplier


@registry.register_source(name="range")
@declare_category("input", title="Count through numbers", words="sequence numbers")
@core.source(lower=0, upper=10)
def arange(
    lower: Annotated[int, "Lower bound of the range (inclusive)"],
    upper: Annotated[int, "Upper bound of the range (exclusive)"],
) -> Iterator[int]:
    """Generate a range of integers between lower (inclusive) and upper (exclusive)

    This segment wraps the built-in range function, allowing you to specify
    the lower and upper bounds of the range. The range is inclusive of the
    lower bound and exclusive of the upper bound.
    """
    yield from list(range(lower, upper))


def _comparison_io(p: Params) -> IO:
    return IO((need(p, "field"),), INPUT)


@declare_io(_comparison_io)
class AbstractComparisonFilter(core.AbstractSegment[Any, Any]):
    """Base for comparison segments: filter items where field value op threshold."""

    _path_params = ("field",)  # may be given as CONTENT in the pipe API

    def __init__(
        self,
        field: Annotated[str, "Field/property to compare"],
        n: Annotated[Any, "Value to compare against"],
        comparator: Callable[[Any, Any], bool],
    ):
        super().__init__()
        self.field = field
        self.n = n
        self.comparator = comparator

    def transform(self, items: Iterable[Any]) -> Iterator[Any]:
        """Yield items whose field value satisfies the comparator."""
        for item in items:
            value = extract_property(item, self.field, fail_on_missing=True)
            if self.comparator(value, self.n):
                yield item


def _make_comparison_segment(
    name: str, op: Callable[[Any, Any], bool], docstring: str, title: str, words: str
) -> type[AbstractComparisonFilter]:
    """Factory: create a registered comparison segment with given op and docstring."""

    @registry.register_segment(name=name)
    @declare_category("items", title=title, words=words)
    class ComparisonSegment(AbstractComparisonFilter):
        __doc__ = docstring

        def __init__(
            self,
            field: Annotated[str, "Field/property to compare"],
            n: Annotated[Any, "Value to compare against"],
        ):
            super().__init__(field, n, op)

    ComparisonSegment.__name__ = name
    return ComparisonSegment


# Comparison segments: filter by field value vs threshold
EQ = _make_comparison_segment(
    "eq",
    lambda x, y: x == y,
    "Filter items where a specified field's value equals a number.",
    title="Keep where equal to a number",
    words="filter equals same",
)
NEQ = _make_comparison_segment(
    "neq",
    lambda x, y: x != y,
    "Filter items where a specified field's value does not equal a number.",
    title="Keep where not equal to a number",
    words="filter different",
)
GT = _make_comparison_segment(
    "gt",
    lambda x, y: x > y,
    "Filter items where a specified field's value is greater than a number.",
    title="Keep where above a number",
    words="filter greater more than",
)
GTE = _make_comparison_segment(
    "gte",
    lambda x, y: x >= y,
    "Filter items where a specified field's value is greater than or equal to a number.",
    title="Keep where at least a number",
    words="filter greater or equal minimum",
)
LT = _make_comparison_segment(
    "lt",
    lambda x, y: x < y,
    "Filters items based on a field value being less than a specified number.",
    title="Keep where below a number",
    words="filter less smaller than",
)
LTE = _make_comparison_segment(
    "lte",
    lambda x, y: x <= y,
    "Filter items where a specified field's value is less than or equal to a number.",
    title="Keep where at most a number",
    words="filter less or equal maximum",
)
