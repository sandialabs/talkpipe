import copy
import logging
from collections.abc import Iterable, Iterator
from typing import Annotated, Any, TypedDict

from talkpipe.chatterlang import register_segment
from talkpipe.data.text.operations import shingle_generator
from talkpipe.pipe.category import declare_category
from talkpipe.pipe.core import AbstractSegment, field_segment
from talkpipe.pipe.signature import STR, Content, Meta, also_reads, declare_io, field_io
from talkpipe.util.data_manipulation import assign_property


class ShingleDetail(TypedDict):
    """What ``shingleText[emit_detail=true]`` emits for each shingle."""

    text: Annotated[str, "The shingle's text", Content(primary=True)]
    first_paragraph: Annotated[int, "Index of the first paragraph included", Meta()]
    last_paragraph: Annotated[int, "Index of the last paragraph included", Meta()]


logger = logging.getLogger(__name__)


@register_segment("splitText")
@declare_category("text", title="Split long text", words="chunks pieces")
@field_segment(multi_emit=True)
def splitText(
    text: Annotated[str, "Text to split into sentences"],
    criteria: Annotated[
        str | int,
        "Criteria for splitting text. If string, split by this string. "
        "If int, split into chunks of at most this many characters, cut at "
        "whitespace so no chunk starts mid-word.",
    ],
) -> Iterator[str]:
    """Splits the input text into a list of text chunks.

    With an integer criteria the chunks are at most that many characters long
    and a cut that would fall inside a word is moved back to the last
    whitespace before it. The whitespace stays at the end of the chunk, so the
    chunks concatenate back to the original text. A run of non-whitespace
    longer than the criteria is cut at the limit as before.

    Returns:
        iterator[str]: A list of text chunks extracted from the input text.
    """
    if isinstance(criteria, str):
        logger.debug(f"Splitting text by string: {criteria}")
        yield from text.split(criteria)
    elif isinstance(criteria, int):
        if criteria < 1:
            raise ValueError("Integer criteria must be at least 1.")
        logger.debug(f"Splitting text into chunks of size: {criteria}")
        start = 0
        while start < len(text):
            end = start + criteria
            if (
                end < len(text)
                and not text[end - 1].isspace()
                and not text[end].isspace()
            ):
                last_space = max(
                    (i for i in range(start, end) if text[i].isspace()),
                    default=None,
                )
                if last_space is not None:
                    end = last_space + 1
            yield text[start:end]
            start = end
    else:
        raise ValueError("Criteria must be either a string or an integer.")


@register_segment("shingleText")
@declare_category(
    "text", title="Overlapping pieces of text", words="chunks shingles window"
)
@declare_io(
    also_reads(
        lambda p: field_io(p, STR, ShingleDetail if p["emit_detail"] else STR),
        "key",
        lenient=True,
    )
)
class ShingleText(AbstractSegment[Any, Any]):
    """Segments text into overlapping shingles of a specified size.

    Args:
        field: The field to extract from each item (optional)
        set_as: The field name to set/append the result as (optional)
        key: Key field to identify groups (optional)
        delimiter: Delimiter to join chunks (default is a single space)
        shingle_size: Size threshold - number of chunks (count mode) or minimum character length (length mode)
        overlap: Number of chunks that overlap between consecutive shingles (default 0)
        size_mode: Either 'count' to count chunks or 'length' to measure character length (default 'count')
        emit_detail: If True, emits a dictionary with text and paragraph numbers (default False)
    """

    def __init__(
        self,
        field: Annotated[
            str | None, "Field containing string.  If not, use entire item"
        ] = None,
        set_as: Annotated[
            str | None, "Field name to set/append the result as (optional)"
        ] = None,
        key: Annotated[str | None, "Key to identify the segment (optional)"] = None,
        delimiter: Annotated[
            str, "Delimiter to join chunks (default is a single space)"
        ] = " ",
        shingle_size: Annotated[
            int, "Size threshold - number of chunks (count) or min char length (length)"
        ] = 3,
        overlap: Annotated[
            int,
            "Number of chunks that overlap between consecutive shingles (default 0)",
        ] = 0,
        size_mode: Annotated[
            str, "Either 'count' (count chunks) or 'length' (measure char length)"
        ] = "count",
        emit_detail: Annotated[
            bool,
            "If True, emits dict with text (called 'text') and paragraph numbers (called 'first_paragraph' and 'last_paragraph') (default False)",
        ] = False,
    ):
        super().__init__()
        self.shingle_size = shingle_size
        self.overlap = overlap
        self.key = key
        self.field = field
        self.set_as = set_as
        self.delimiter = delimiter
        self.size_mode = size_mode
        self.emit_detail = emit_detail

    def transform(self, input_iter: Iterable[Any]) -> Iterator[Any]:
        """Transforms the input iterator by segmenting text into shingles."""

        for result in shingle_generator(
            input_iter,
            self.field,
            self.key,
            self.shingle_size,
            self.overlap,
            self.delimiter,
            self.size_mode,
            include_paragraph_numbers=self.emit_detail,
        ):
            output: Any
            if self.emit_detail:
                item, shingle_text, first_para, last_para = result
                output = {
                    "text": shingle_text,
                    "first_paragraph": first_para,
                    "last_paragraph": last_para,
                }
            else:
                item, shingle_text = result
                output = shingle_text

            if self.set_as:
                # copy.copy works for dicts and pydantic models alike
                # (BaseModel.copy is deprecated in pydantic v2).
                new_item = copy.copy(item) if item else {}
                assign_property(new_item, self.set_as, output)
                yield new_item
            else:
                yield output
