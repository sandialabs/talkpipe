import hashlib
import logging
import math
from collections.abc import Iterable, Iterator
from typing import Annotated, Any

from talkpipe.chatterlang import registry
from talkpipe.pipe import core
from talkpipe.pipe.category import declare_category
from talkpipe.pipe.signature import also_reads, declare_io, same
from talkpipe.util.data_manipulation import extract_property

logger = logging.getLogger(__name__)


class BloomFilter:
    def __init__(self, capacity: int, error_rate: float) -> None:
        """
        Initialize the Bloom Filter.

        :param capacity: Expected number of items to be stored.
        :param error_rate: Desired false positive probability (e.g., 0.01 for 1%).
        """
        self.capacity = capacity
        self.error_rate = error_rate

        # Calculate the size of the bit array (m) using:
        # m = - (n * ln(p)) / (ln2)^2
        self.size = math.ceil(-(capacity * math.log(error_rate)) / (math.log(2) ** 2))

        # Calculate the optimal number of hash functions (k) using:
        # k = (m/n) * ln2
        self.hash_count = math.ceil((self.size / capacity) * math.log(2))

        # Initialize the bit array with all bits set to False (0)
        self.bit_array = [False] * self.size

    def _hashes(self, item: Any) -> Iterator[int]:
        """
        Generate hash values for the given item using double hashing.

        :param item: The item to hash.
        :yield: A sequence of positions in the bit array.
        """
        # Convert the item to bytes (if it's not already) so it can be hashed.
        item_bytes = str(item).encode("utf-8")

        # First hash using MD5 (not for security, used for bloom filter hashing)
        hash1 = int(hashlib.md5(item_bytes, usedforsecurity=False).hexdigest(), 16)
        # Second hash using SHA-1 (not for security, used for bloom filter hashing)
        hash2 = int(hashlib.sha1(item_bytes, usedforsecurity=False).hexdigest(), 16)

        # Generate hash values using double hashing:
        # For each i, compute: (hash1 + i * hash2) mod size
        for i in range(self.hash_count):
            yield (hash1 + i * hash2) % self.size

    def add(self, item: Any) -> None:
        """
        Add an item to the Bloom Filter.

        :param item: The item to add.
        """
        for index in self._hashes(item):
            self.bit_array[index] = True

    def __contains__(self, item: Any) -> bool:
        """
        Check if an item is possibly in the Bloom Filter.

        :param item: The item to check.
        :return: True if the item might be in the filter, False if the item is definitely not in the filter.
        """
        return all(self.bit_array[index] for index in self._hashes(item))


@registry.register_segment("distinctBloomFilter")
@declare_category("items", title="Drop repeats, nearly exactly", words="stream endless")
@declare_io(also_reads(same(), "field_list", lenient=True))
@core.segment()
def distinctBloomFilter(
    items: Iterable[Any],
    capacity: Annotated[
        int, "Expected number of items to be added to the Bloom Filter"
    ],
    error_rate: Annotated[
        float, "Acceptable false positive probability (between 0 and 1)"
    ],
    field_list: Annotated[
        str, "Dot-separated string of nested fields to use for distinctness check"
    ] = "_",
) -> Iterator[Any]:
    """
    Filter items using a Bloom Filter to yield only distinct elements based on specified fields.

    A Bloom Filter is a space-efficient probabilistic data structure used to test whether
    an element is a member of a set. False positive matches are possible, but false
    negatives are not.

    Yields:
        item: Items that have not been seen before according to the Bloom Filter.

    Example:
        >>> items = [{"id": 1, "name": "John"}, {"id": 2, "name": "John"}]
        >>> list(distinctBloomFilter(items, 1000, 0.01, "name"))
        [{'id': 1, 'name': 'John'}]  # Only first item with name "John" is yielded

    Note:
        Due to the probabilistic nature of Bloom Filters, there is a small chance
        of false positives (items incorrectly identified as duplicates) based on
        the specified error_rate.
    """
    logger.debug(
        f"Creating a Bloom Filter with capacity={capacity} and error_rate={error_rate}."
    )
    bf = BloomFilter(capacity=capacity, error_rate=error_rate)
    added = 0
    for item in items:
        extracted = extract_property(item, field_list)
        if extracted not in bf:
            logger.debug(
                f"Adding {item!s} ({extracted!s}) to the Bloom Filter and yielding it."
            )
            bf.add(extracted)
            added += 1
            if added == capacity + 1:
                logger.warning(
                    f"distinctBloomFilter: more than capacity={capacity} different "
                    "items, so from here on it drops more and more that are no "
                    "repeats. Set a larger capacity, or use dropRepeats."
                )
            yield item
        else:
            logger.debug(
                f"{item!s} ({extracted!s}) is already in the Bloom Filter; skipping."
            )
