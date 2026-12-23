import time
from collections.abc import Iterable, Iterator
from typing import Annotated, Any

from talkpipe.chatterlang import register_segment, register_source
from talkpipe.pipe.category import declare_category
from talkpipe.pipe.signature import IO, declare_io, same

from .core import Metadata, is_metadata, segment, source


class Flush(Metadata):
    """A metadata object that indicates a flush operation."""


@register_segment("flushN")
@declare_category("flow", title="Flush every few items", words="batch signal")
@declare_io(same())
@segment()
def flushN(
    items: Iterable[Any], n: Annotated[int, "Number of items between flush operations."]
) -> Iterator[Any]:
    """Issues a flush operation every n items.

    Args:
        n: Number of items between flush operations.

    Example:
        flushN(items, n=10)  # Flush every 10 items
    """
    for count, item in enumerate(items, start=1):
        yield item
        if count % n == 0:
            yield Flush()


@register_segment("flushT")
@declare_category("flow", title="Flush at intervals", words="timer seconds batch")
@declare_io(same())
@segment()
def flushT(
    items: Iterable[Any],
    t: Annotated[float, "Time interval in seconds between flush operations."],
) -> Iterator[Any]:
    """Issues a flush operation every t seconds while processing items.

    The flush operation checks time after each item is processed and yields
    a Flush() object if the time interval has elapsed. Items are yielded as
    they arrive, and Flush() objects are interleaved at the specified time
    interval. Exits when items are exhausted.

    """
    last_flush_time = time.time()

    for item in items:
        yield item

        # Check if it's time for a flush after processing an item
        now = time.time()
        if now - last_flush_time >= t:
            last_flush_time = now
            yield Flush()


@register_source("flushT")
@declare_category("flow", title="Flush at intervals", words="timer seconds batch")
@declare_io(IO())  # emits only Flush signals, no items
@source()
def FlushTSource(
    t: Annotated[float, "Time interval in seconds between flush operations."],
) -> Iterator[Flush]:
    """Issues a flush operation every t seconds."""
    while True:
        yield Flush()
        time.sleep(t)


@register_segment("collectMetadata")
@declare_category("flow", title="Collect metadata", words="signals")
@segment(process_metadata=True)
def CollectMetadata(items: Iterable[Any]) -> Iterator[str]:
    """Collects metadata objects from the input stream.

    Args:
        items: The input stream.

    Example:
        collectMetadata(items)  # Collect metadata objects from the input stream
    """
    for item in items:
        if is_metadata(item):
            ans = str(type(item))
            yield ans
