"""Draining segments: gather the whole stream into one list or DataFrame."""

from collections.abc import Iterable, Iterator
from typing import Any

import talkpipe.chatterlang.registry as registry
from talkpipe.pipe.category import declare_category
from talkpipe.pipe.core import (
    AbstractSegment,
)
from talkpipe.pipe.signature import INPUT, ListOf, declare_io


@registry.register_segment(name="toDataFrame")
@declare_category("convert", title="Make a DataFrame", words="pandas table")
class ToDataFrame(AbstractSegment[Any, Any]):
    """Drain all items from the input stream and emit a single DataFrame.

    The input data stream should be composed of dictionaries, where each
    dictionary represents a row in the DataFrame.
    """

    def transform(self, input_iter: Iterable[Any]) -> Iterator[Any]:
        """Create a DataFrame from the input data.

        This segment empties the generator before creating the DataFrame.

        Args:
            input_iter (Iterable): The input data
        """
        # Imported here, not at module level: pandas is heavy and only this
        # segment needs it, so importing talkpipe stays light and a future
        # optional-dependency split needs no further change.
        import pandas as pd

        data = list(input_iter)
        if len(data) > 0 and isinstance(data[0], dict):
            yield pd.DataFrame(data)


@registry.register_segment(name="toList")
@declare_category("convert", title="Make one list", words="collect all gather")
@declare_io(emits=ListOf(INPUT))
class ToList(AbstractSegment[Any, Any]):
    """Drains the input stream and emits a list of all items."""

    def transform(self, input_iter: Iterable[Any]) -> Iterator[Any]:
        yield list(input_iter)
