"""This module contains segments for extracting text from files."""

import csv
import gc
import glob
import json
import logging
import os
import stat
from collections.abc import Callable, Iterable, Iterator
from datetime import datetime
from functools import partial
from pathlib import Path, PosixPath
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict

from talkpipe.chatterlang.registry import register_segment, register_source
from talkpipe.pipe.category import declare_category
from talkpipe.pipe.core import AbstractFieldSegment, field_segment, segment, source
from talkpipe.pipe.signature import Content, Meta, PathStr, declare_io, field_io

from .html import htmlToText

logger = logging.getLogger(__name__)

# The declared ExtractionResult fields; anything else in a record is an extra.
_EXTRACTION_FIELDS = frozenset({"content", "source", "id", "title"})


#: Files of rows or records, which ``readDocuments`` leaves to ``readTable``.
_TABLES = (".csv", ".tsv", ".json", ".jsonl")


def _resolve_readable_file(file_path: str | Path) -> Path:
    """Return ``file_path`` as a ``Path``, rejecting anything but an existing file.

    Shared by every extractor so a missing path and a non-file path (a
    directory, say) are always reported the same way.
    """
    # The exception carries the message; whoever skips the file logs it
    # (ReadFile does), so it is not logged here as well.
    p = Path(file_path)
    if not p.exists():
        raise FileNotFoundError(f"Path does not exist: {file_path}")
    if not p.is_file():
        raise FileNotFoundError(f"Unsupported path type: {file_path}")
    return p


class ExtractionResult(BaseModel):
    """Model representing the result of a file extraction."""

    model_config = ConfigDict(extra="allow")
    content: Annotated[
        str, "Extracted text content from the file", Content(primary=True)
    ]
    source: Annotated[PathStr, "Source file path", Meta()]
    id: Annotated[
        str,
        "Unique identifier for the extraction result.  Typically will be source unless multiple results are emitted per source.",
        Meta(),
    ]
    title: Annotated[
        str,
        "Title or description of the extracted content. Generally includes filename and part of file if appropriate.",
        Meta(),
    ]


# Type alias for extractor functions: take a path, yield ExtractionResult objects (or nothing for skip)
ExtractorFunc = Callable[[str | Path], Iterator[ExtractionResult]]


class ExtractorRegistry:
    """
    A registry for file text extractors that maps file patterns to extraction functions.

    Extractors are registered with file extension patterns and are called with a file path
    to extract text content from the file. Extractors are generators that yield strings,
    allowing them to emit multiple items (e.g., CSV rows, JSONL lines) or a single item.

    Attributes:
        _extractors: Dict mapping file extensions to extractor callables.
        _default_extractor: Optional callable used when no pattern matches.
    """

    def __init__(self) -> None:
        self._extractors: dict[str, ExtractorFunc] = {}
        self._default_extractor: ExtractorFunc | None = None

    def register(self, extension: str, extractor: ExtractorFunc) -> None:
        """
        Register an extractor for a file extension.

        Args:
            extension: File extension without the dot (e.g., 'txt', 'docx').
            extractor: Callable that takes a file path and yields extracted text strings.
        """
        logger.debug(f"Registering extractor for extension: {extension}")
        self._extractors[extension.lower()] = extractor

    def register_default(self, extractor: ExtractorFunc) -> None:
        """
        Register a default extractor to use when no extension matches.

        Args:
            extractor: Callable that takes a file path and yields extracted text strings.
                      Yield nothing to skip the file.
        """
        logger.debug("Registering default extractor")
        self._default_extractor = extractor

    def get_extractor(self, file_path: str | Path) -> ExtractorFunc | None:
        """
        Get the appropriate extractor for a file path.

        Args:
            file_path: Path to the file.

        Returns:
            The extractor callable, or the default extractor if no match,
            or None if no default is registered.
        """
        path = Path(file_path) if isinstance(file_path, str) else file_path
        extension = path.suffix[1:].lower() if path.suffix else ""

        if extension in self._extractors:
            return self._extractors[extension]
        return self._default_extractor

    def extract(self, file_path: str | Path) -> Iterator[ExtractionResult]:
        """
        Extract text from a file using the appropriate extractor.

        Args:
            file_path: Path to the file.

        Yields:
            ExtractionResult objects from the file.

        Raises:
            ValueError: If no extractor is registered for the file type and no default exists.
        """
        extractor = self.get_extractor(file_path)
        if extractor is None:
            path = Path(file_path) if isinstance(file_path, str) else file_path
            extension = path.suffix[1:] if path.suffix else "(no extension)"
            raise ValueError(f"No extractor registered for extension: {extension}")

        logger.debug(f"Extracting content from file: {file_path}")
        yield from extractor(file_path)

    @property
    def registered_extensions(self) -> list[str]:
        """Return list of registered file extensions."""
        return list(self._extractors.keys())

    def has_default(self) -> bool:
        """Return True if a default extractor is registered."""
        return self._default_extractor is not None


# Standalone extractor functions for use with the registry


def extract_text(file_path: str | Path) -> Iterator[ExtractionResult]:
    """
    Extract text from a plain text file.

    Args:
        file_path: Path to the text file.

    Yields:
        ExtractionResult with the text content of the file.

    Raises:
        FileNotFoundError: If the file does not exist.
    """
    p = _resolve_readable_file(file_path)

    logger.debug(f"Reading text file: {p}")
    source_str = str(p.resolve())
    with p.open("r") as file:
        content = file.read()
        yield ExtractionResult(
            content=content, source=source_str, id=source_str, title=p.name
        )


def extract_html(file_path: str | Path) -> Iterator[ExtractionResult]:
    """
    Extract readable text from an HTML file.
    """
    result = next(extract_text(file_path))
    raw_html = result.content
    readable_text = htmlToText(raw_html)
    result.content = readable_text
    # raw_html is an extra field (model_config allows extras), not a declared one
    yield result.model_copy(update={"raw_html": raw_html})


def extract_docx(file_path: str | Path) -> Iterator[ExtractionResult]:
    """
    Extract text from a Microsoft Word (.docx) file.

    Args:
        file_path: Path to the .docx file.

    Yields:
        ExtractionResult with the text content of the document.

    Raises:
        FileNotFoundError: If the file does not exist.
    """
    p = _resolve_readable_file(file_path)

    # Imported here, not at module level: only .docx extraction needs
    # python-docx, so the rest of this module works without it.
    from docx import Document

    logger.info(f"Reading docx file: {p}")
    source_str = str(p.resolve())
    doc = Document(str(p))
    content = " ".join(para.text for para in doc.paragraphs)
    yield ExtractionResult(
        content=content, source=source_str, id=source_str, title=p.name
    )


def extract_csv(
    file_path: str | Path, delimiter: str = ","
) -> Iterator[ExtractionResult]:
    """
    Extract rows from a delimited text file, yielding each row as an ExtractionResult.

    For each row, if a column name matches an ExtractionResult field
    (content, source, id, title), that value is used. Otherwise:
    - content: string representation of all fields
    - source: the file path
    - id: file path plus row number
    - title: filename plus row number

    Any additional columns are passed through as extra fields.

    Args:
        file_path: Path to the CSV/TSV file.
        delimiter: Column delimiter character (default ',').

    Yields:
        ExtractionResult for each row.

    Raises:
        FileNotFoundError: If the file does not exist.
    """
    p = _resolve_readable_file(file_path)

    logger.debug(f"Reading CSV file: {p}")
    source_str = str(p.resolve())

    with p.open("r", newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file, delimiter=delimiter)
        for row_num, row in enumerate(reader, start=1):
            # Build ExtractionResult fields, using CSV values if present
            result_fields = {}

            if "content" in row:
                result_fields["content"] = row["content"]
            else:
                result_fields["content"] = ", ".join(
                    f"{k}: {v}" for k, v in row.items()
                )

            if "source" in row:
                result_fields["source"] = row["source"]
            else:
                result_fields["source"] = source_str

            if "id" in row:
                result_fields["id"] = row["id"]
            else:
                result_fields["id"] = f"{source_str}:{row_num}"

            if "title" in row:
                result_fields["title"] = row["title"]
            else:
                result_fields["title"] = f"{p.name}:{row_num}"

            # Add all CSV fields as extra fields (excluding ones already in result_fields)
            extra_fields = {k: v for k, v in row.items() if k not in _EXTRACTION_FIELDS}
            yield ExtractionResult(**result_fields, **extra_fields)


def extract_jsonl(file_path: str | Path) -> Iterator[ExtractionResult]:
    """
    Extract lines from a JSONL file, yielding each line as an ExtractionResult.

    For each line, if the JSON value is a dictionary and has keys matching
    ExtractionResult fields (content, source, id, title), those values are used.
    Otherwise:
    - content: string value (if string) or JSON representation of the value
    - source: the file path
    - id: file path plus line number
    - title: filename plus line number

    For dictionaries, all keys are passed through as extra fields.
    For non-dict values, the original value is stored in a 'value' extra field.

    Args:
        file_path: Path to the JSONL file.

    Yields:
        ExtractionResult for each non-empty line in the JSONL file.

    Raises:
        FileNotFoundError: If the file does not exist.
    """
    p = _resolve_readable_file(file_path)

    logger.debug(f"Reading JSONL file: {p}")
    source_str = str(p.resolve())

    with p.open("r", encoding="utf-8") as file:
        for line_num, line in enumerate(file, start=1):
            line = line.strip()
            if not line:
                continue  # Skip empty lines

            data = json.loads(line)

            result_fields = {}
            extra_fields = {}

            if isinstance(data, dict):
                # Dictionary: check for matching ExtractionResult fields
                if "content" in data:
                    result_fields["content"] = str(data["content"])
                else:
                    result_fields["content"] = ", ".join(
                        f"{k}: {v}" for k, v in data.items()
                    )

                if "source" in data:
                    result_fields["source"] = str(data["source"])
                else:
                    result_fields["source"] = source_str

                if "id" in data:
                    result_fields["id"] = str(data["id"])
                else:
                    result_fields["id"] = f"{source_str}:{line_num}"

                if "title" in data:
                    result_fields["title"] = str(data["title"])
                else:
                    result_fields["title"] = f"{p.name}:{line_num}"

                # Add all dict fields as extra fields (excluding standard fields)
                extra_fields = {
                    k: v for k, v in data.items() if k not in _EXTRACTION_FIELDS
                }
            else:
                # Non-dict: use value directly for content if string, else JSON representation
                if isinstance(data, str):
                    result_fields["content"] = data
                else:
                    result_fields["content"] = json.dumps(data)

                result_fields["source"] = source_str
                result_fields["id"] = f"{source_str}:{line_num}"
                result_fields["title"] = f"{p.name}:{line_num}"

                # Store original value as extra field
                extra_fields["value"] = data

            yield ExtractionResult(**result_fields, **extra_fields)


extract_tsv = partial(extract_csv, delimiter="\t")
extract_tsv.__doc__ = "Extract rows from a TSV (tab-separated) file. See extract_csv."


def extract_json(file_path: str | Path) -> Iterator[ExtractionResult]:
    """
    Extract content from a JSON file, yielding a single ExtractionResult.

    If the JSON value is a dictionary and has keys matching ExtractionResult
    fields (content, source, id, title), those values are used.  All dict keys
    are passed through as extra fields.  Non-dict values use the same logic as
    extract_jsonl (string used directly, others JSON-serialised).

    Args:
        file_path: Path to the JSON file.

    Yields:
        A single ExtractionResult for the file.

    Raises:
        FileNotFoundError: If the file does not exist.
    """
    p = _resolve_readable_file(file_path)

    logger.debug(f"Reading JSON file: {p}")
    source_str = str(p.resolve())

    with p.open("r", encoding="utf-8") as f:
        data = json.load(f)

    result_fields: dict[str, Any] = {}
    extra_fields: dict[str, Any] = {}

    if isinstance(data, dict):
        result_fields["content"] = (
            str(data["content"])
            if "content" in data
            else ", ".join(f"{k}: {v}" for k, v in data.items())
        )
        result_fields["source"] = (
            str(data["source"]) if "source" in data else source_str
        )
        result_fields["id"] = str(data["id"]) if "id" in data else source_str
        result_fields["title"] = str(data["title"]) if "title" in data else p.name
        extra_fields = {k: v for k, v in data.items() if k not in _EXTRACTION_FIELDS}
    else:
        result_fields["content"] = data if isinstance(data, str) else json.dumps(data)
        result_fields["source"] = source_str
        result_fields["id"] = source_str
        result_fields["title"] = p.name
        extra_fields["value"] = data

    yield ExtractionResult(**result_fields, **extra_fields)


def extract_pdf(file_path: str | Path) -> Iterator[ExtractionResult]:
    """
    Extract text from a PDF file.

    Requires the pypdf package. Install with: pip install "talkpipe[pypdf]"

    Args:
        file_path: Path to the PDF file.

    Yields:
        ExtractionResult with the text content of the document.

    Raises:
        FileNotFoundError: If the file does not exist.
        ImportError: If pypdf is not installed.
    """
    try:
        from pypdf import PdfReader
    except ImportError:
        raise ImportError(
            'PDF extraction requires pypdf. Install it with: pip install "talkpipe[pypdf]"'
        ) from None

    p = _resolve_readable_file(file_path)

    def read_all_pages(path: Path) -> str:
        reader = PdfReader(path)
        text_parts = []
        for page in reader.pages:
            page_text = page.extract_text()
            if page_text:
                text_parts.append(page_text)
        return "\n\n".join(text_parts) if text_parts else ""

    logger.info(f"Reading PDF file: {p}")
    source_str = str(p.resolve())
    content = read_all_pages(p)
    # pypdf's reader graph is full of reference cycles, and parsing a large
    # file promotes it to GC generation 2, where dead readers pile up between
    # rare full collections and fragment the heap so RSS never comes back
    # down over a long ingest. Collect now that the reader is out of scope.
    gc.collect()
    yield ExtractionResult(
        content=content, source=source_str, id=source_str, title=p.name
    )


def skip_file(file_path: str | Path) -> Iterator[ExtractionResult]:
    """Default extractor that skips files by yielding nothing."""
    logger.debug(f"Skipping unsupported file: {file_path}")
    yield from ()


def get_default_registry() -> ExtractorRegistry:
    """
    Get a new ExtractorRegistry pre-populated with default extractors.

    Returns:
        ExtractorRegistry with extractors for txt, md, rst, html, htm, docx,
        pdf, csv, tsv, json and jsonl registered, and a default skip handler.
    """
    registry = ExtractorRegistry()
    registry.register("txt", extract_text)
    registry.register("md", extract_text)
    registry.register("rst", extract_text)
    registry.register("html", extract_html)
    registry.register("htm", extract_html)
    registry.register("docx", extract_docx)
    registry.register("pdf", extract_pdf)
    registry.register("csv", extract_csv)
    registry.register("tsv", extract_tsv)
    registry.register("json", extract_json)
    registry.register("jsonl", extract_jsonl)
    registry.register_default(skip_file)
    return registry


# Global registry instance pre-populated with default extractors.
# Use this to register additional extractors that will be available application-wide.
global_extractor_registry = get_default_registry()


@register_segment("readtxt")
@declare_category("files", title="Read text files", words="document load")
@field_segment(multi_emit=True)
def readtxt(
    file_path: Annotated[PathStr, "Path to the text file to read"],
) -> Iterator[ExtractionResult]:
    """
    Reads text files from given file paths or directories and yields their contents.

    Yields:
        ExtractionResult: Result containing content, source path, id, and title.

    Raises:
        FileNotFoundError: If a path does not exist.
        IOError: If there is an error reading any of the files.
    """
    yield from extract_text(file_path)


@register_segment("readhtml")
@declare_category("files", title="Read HTML files", words="web page text load")
@field_segment(multi_emit=True)
def readhtml(
    file_path: Annotated[PathStr, "Path to the HTML file to read"],
) -> Iterator[ExtractionResult]:
    """Read and extract readable text from HTML files.

    Yields:
        ExtractionResult: Result containing readable text as content,
                         raw HTML preserved in the raw_html field,
                         and source path, id, and title.

    Raises:
        FileNotFoundError: If a path does not exist.
    """
    yield from extract_html(file_path)


@register_segment("readjson")
@declare_category("files", title="Read JSON files as documents", words="records load")
@field_segment(multi_emit=True)
def readjson(
    file_path: Annotated[PathStr, "Path to the JSON file to read"],
) -> Iterator[ExtractionResult]:
    """Read and extract content from a JSON file.

    Yields:
        ExtractionResult: A single result for the file. If the JSON is a
                         dictionary, keys matching ExtractionResult fields
                         are used; all keys are passed through as extra fields.

    Raises:
        FileNotFoundError: If a path does not exist.
    """
    yield from extract_json(file_path)


@register_segment("readtsv")
@declare_category(
    "files", title="Read TSV files as documents", words="spreadsheet table rows load"
)
@field_segment(multi_emit=True)
def readtsv(
    file_path: Annotated[PathStr, "Path to the TSV file to read"],
) -> Iterator[ExtractionResult]:
    """Read and extract rows from a TSV (tab-separated) file.

    Each row becomes an item, an ExtractionResult, and each column a field of
    it, following the same logic
    as readcsv but with tab delimiters.

    Yields:
        ExtractionResult: Result for each row.

    Raises:
        FileNotFoundError: If a path does not exist.
    """
    yield from extract_tsv(file_path)


@register_segment("readdocx")
@declare_category("files", title="Read Word files", words="docx document text load")
@field_segment(multi_emit=True)
def readdocx(
    file_path: Annotated[PathStr, "Path to the .docx file to read"],
) -> Iterator[ExtractionResult]:
    """Read and extract text from Microsoft Word (.docx) files.

    Yields:
        ExtractionResult: Result containing content, source path, id, and title.

    Raises:
        FileNotFoundError: If a path does not exist.
        IOError: If there is an error reading any of the files.

    """
    yield from extract_docx(file_path)


@register_segment("readpdf")
@declare_category("files", title="Read PDF files", words="papers document text load")
@field_segment(multi_emit=True)
def readpdf(
    file_path: Annotated[PathStr, "Path to the PDF file to read"],
) -> Iterator[ExtractionResult]:
    """Read and extract text from PDF files.

    Requires the pypdf package. Install with: pip install "talkpipe[pypdf]"

    Yields:
        ExtractionResult: Result containing content, source path, id, and title.

    Raises:
        FileNotFoundError: If a path does not exist.
        ImportError: If pypdf is not installed.
    """
    yield from extract_pdf(file_path)


@register_segment("readcsv")
@declare_category(
    "files", title="Read CSV files as documents", words="spreadsheet table rows load"
)
@field_segment(multi_emit=True)
def readcsv(
    file_path: Annotated[PathStr, "Path to the CSV file to read"],
) -> Iterator[ExtractionResult]:
    """Read and extract rows from a CSV file.

    Each row becomes an item, an ExtractionResult, and each column a field of
    it. If a CSV column name matches
    an ExtractionResult field (content, source, id, title), that value is used.
    Otherwise, content is a string of all fields, source is the file path,
    id is path plus row number, and title is filename plus row number.
    Additional CSV columns are passed through as extra fields.

    Yields:
        ExtractionResult: Result for each row containing content, source, id, title,
                         and any additional CSV columns as extra fields.

    Raises:
        FileNotFoundError: If a path does not exist.
        IOError: If there is an error reading the file.

    """
    yield from extract_csv(file_path)


@register_segment("readjsonl")
@declare_category(
    "files", title="Read JSON Lines files as documents", words="json records text load"
)
@field_segment(multi_emit=True)
def readjsonl(
    file_path: Annotated[PathStr, "Path to the JSONL file to read"],
) -> Iterator[ExtractionResult]:
    """Read and extract lines from a JSONL file.

    Not to be confused with the camel-case ``readJsonl`` segment, which yields
    the raw parsed JSON value of each line; this segment wraps each line in an
    ``ExtractionResult`` like the other ``read<format>`` file readers.

    Each non-empty line becomes an item, an ExtractionResult. If the JSON value is
    a dictionary with keys matching ExtractionResult fields (content, source, id,
    title), those values are used. Otherwise, content is the string value (for
    strings) or JSON representation (for other types), source is the file path,
    id is path plus line number, and title is filename plus line number.

    For dictionaries, all keys are passed through as extra fields.
    For non-dict values, the original value is stored in a 'value' extra field.

    Yields:
        ExtractionResult: Result for each line containing content, source, id, title,
                         and any additional fields from the JSON data.

    Raises:
        FileNotFoundError: If a path does not exist.
        IOError: If there is an error reading the file.

    """
    yield from extract_jsonl(file_path)


@register_segment("listFiles")
@declare_category("files", title="List files", words="folder directory find")
@segment()
def listFiles(
    patterns: Annotated[
        Iterable[str],
        "Iterable of file patterns or paths (supports wildcards like *, ?, [])",
    ],
    full_path: Annotated[
        bool, "Whether to yield full absolute paths or just filenames"
    ] = True,
    files_only: Annotated[
        bool, "Whether to include only files (excluding directories)"
    ] = False,
    recursive: Annotated[
        bool,
        "Whether a directory given without wildcards lists everything beneath "
        "it rather than only its top level",
    ] = False,
) -> Iterator[PathStr]:
    """List files matching given glob patterns and yield their paths.

    Takes file patterns (supporting standard glob wildcards) and yields matching file
    paths. Glob patterns support:
    - * : matches any number of characters in a filename
    - ? : matches exactly one character
    - [abc] : matches any character in the brackets
    - ** : matches across directories (recursive)

    Patterns are expanded to include home directory (~) and environment variables.
    If a pattern contains no wildcards and is a directory, all files in that directory
    are implicitly searched. With recursive=True, such a directory is searched to
    any depth instead (as if "/**/*" were appended). Patterns that already contain
    wildcards are used as written, whatever recursive is set to.

    Useful for:
    - Discovering files by pattern (e.g., all CSV files)
    - Finding files by name (e.g., log files)
    - Batch processing multiple files matching a pattern
    - Building file lists for pipelines

    Yields:
        Each path as a plain string (str), not a pathlib.Path: an item has
        string methods (item.endswith(".txt")) and none of Path's (no .stat(),
        .suffix or .name). For a file's size and modification time, put
        fileInfo after it.
        Absolute paths if full_path=True, just filenames if full_path=False,
        in sorted order for each pattern. Either way the items are declared
        as paths (PathStr), so readFile and the other segments that
        ask for a path fit after it. With recursive=True and full_path=False,
        files of the same name in different subfolders yield the same item;
        keep full_path=True when the items are to be read.

    It is a segment: the patterns are the items it receives, not parameters.
    Each is a string: a file, a folder or a glob pattern, so it fits after a
    step that emits text (echo) as well as one that emits a path (askFile).

    Examples:
        INPUT FROM echo[data="*.txt"] | listFiles - text files in the current directory
        INPUT FROM echo[data="/data/**/*.csv"] | listFiles - CSV files under /data, recursively
        INPUT FROM echo[data="~/Documents"] | listFiles - all files in ~/Documents
        INPUT FROM askFile[directory=True] | listFiles[recursive=True, files_only=True] -
            every file anywhere under a folder chosen at run time
        Pipe API: echo(data="*.txt") | listFiles()
        Pipe API: echo(data="~/Documents") | listFiles(recursive=True, files_only=True)
    """
    for pattern in patterns:
        expanded_pattern = os.path.expanduser(pattern)

        # If no wildcard is provided and the path is a directory, add implied "/*"
        # (or "/**/*" when recursive)
        path = Path(expanded_pattern)
        if path.is_dir() and not any(
            char in expanded_pattern for char in ["*", "?", "["]
        ):
            if recursive:
                expanded_pattern = os.path.join(expanded_pattern, "**", "*")
            else:
                expanded_pattern = os.path.join(expanded_pattern, "*")

        logger.info(f"Searching for files matching pattern: {expanded_pattern}")
        matches = glob.glob(expanded_pattern, recursive=True)
        if not matches:
            # say so: otherwise a typo or another working directory looks
            # like an empty folder
            where = "" if os.path.isabs(expanded_pattern) else f" (from {os.getcwd()})"
            logger.warning(f"No files match '{pattern}'{where}")

        for match in sorted(matches):
            path = Path(match)
            if path.is_file() or (not files_only and path.is_dir()):
                if full_path:
                    yield str(path.resolve())
                else:
                    yield path.name
            else:
                logger.debug(f"Skipping non-file: {match}")


class FileInfo(BaseModel):
    """A file's metadata, as emitted by ``fileInfo``."""

    path: Annotated[PathStr, "The path as it was received"]
    name: Annotated[str, "The final component of the path"]
    size: Annotated[int, "Size in bytes"]
    modified: Annotated[
        str, "Last modification time, ISO 8601 with the local UTC offset"
    ]
    is_dir: Annotated[bool, "Whether the path is a directory"]


@register_segment("fileInfo")
@declare_category(
    "files", title="Look up a file's size and date", words="metadata modified"
)
@field_segment()
def fileInfo(
    file_path: Annotated[PathStr | Path, "Path of the file or directory to describe"],
) -> FileInfo:
    """Emit a file's metadata (size, modification time) without reading it.

    Each path received becomes one FileInfo with path, name, size in bytes,
    modified (an ISO 8601 timestamp) and is_dir. Only the file system's
    metadata is consulted (os.stat); the file is never opened, so binary
    files and files the process cannot read are described like any other.
    A path that does not exist raises FileNotFoundError.

    With field, the path is taken from that field of each item; with set_as,
    the FileInfo is attached to the item under that name instead of replacing it.

    Examples:
        INPUT FROM echo[data="~/Documents"] | listFiles[files_only=True] | fileInfo | print
        INPUT FROM echo[data="*.pdf"] | listFiles | fileInfo | lambda[expression="(item.name, item.size)"] | print
        Pipe API: echo(data="*.txt") | listFiles() | fileInfo()
    """
    st = os.stat(file_path)
    return FileInfo(
        path=str(file_path),
        name=Path(file_path).name,
        size=st.st_size,
        modified=datetime.fromtimestamp(st.st_mtime).astimezone().isoformat(),
        is_dir=stat.S_ISDIR(st.st_mode),
    )


@register_segment("readFile", "fileToText")
@declare_category("files", title="Read each file", words="open text pdf word")
@declare_io(lambda p: field_io(p, PathStr | Path, ExtractionResult))
class ReadFile(AbstractFieldSegment[Any, Any]):
    """
    A segment for extracting text content from different file types.

    This class implements the AbstractSegment interface and provides functionality to extract
    text content from various file formats using an ExtractorRegistry. It supports multiple
    file formats and can be extended with additional extractors.

    This is a multi-emit segment, meaning extractors can yield multiple items per file
    or a single item.

    By default, uses the global_extractor_registry, which reads txt, md, rst,
    html/htm, docx, pdf (needs talkpipe[pypdf]), csv, tsv, json and jsonl
    files (csv, tsv and jsonl as one item per row or line), and skips
    unsupported files. Plugins or applications can register additional
    extractors.

    To raise an error on unsupported
    files instead of skipping, pass skip_unsupported=False.

    A file with a supported extension can still fail to be read (for example a
    truncated or corrupt PDF). By default such a file is logged and skipped so a
    single bad file does not abort a large batch. To raise the extraction error
    instead of skipping, pass skip_errors=False.

    """

    _registry: ExtractorRegistry
    _skip_unsupported: bool
    _skip_errors: bool

    def __init__(
        self,
        field: str | None = None,
        set_as: str | None = None,
        skip_unsupported: bool = True,
        skip_errors: bool = True,
        registry: ExtractorRegistry | None = None,
    ):
        """
        Initialize ReadFile with an optional custom registry.

        Args:
            field: Field name to extract from input items.
            set_as: Field name to set the result as.
            skip_unsupported: If True, skip files with unsupported extensions.
                             If False, raise an error for unsupported files.
            skip_errors: If True, log and skip files whose extractor raises an
                         error (e.g. a corrupt PDF) and continue with the next
                         file. If False, re-raise the error.
            registry: Optional custom ExtractorRegistry. If None, uses global_extractor_registry.
        """
        super().__init__(field=field, set_as=set_as, multi_emit=True)
        logger.debug("Initializing ReadFile")
        self._skip_unsupported = skip_unsupported
        self._skip_errors = skip_errors
        #: The unsupported extensions that were reported already.
        self._told: set[str] = set()

        if registry is not None:
            self._registry = registry
        else:
            self._registry = global_extractor_registry

    def register_extractor(self, file_extension: str, extractor: ExtractorFunc) -> None:
        """
        Register a new file extractor for a specific extension.

        Args:
            file_extension: File extension without the dot (e.g., 'txt', 'docx').
            extractor: Callable that takes a file path and yields extracted text strings.
        """
        self._registry.register(file_extension, extractor)

    def process_value(self, file_path: str | PosixPath) -> Iterator[ExtractionResult]:
        """
        Extract content from a single file.

        Args:
            file_path: Path to the file to extract.

        Yields:
            ExtractionResult objects containing extracted content, source path, id, and title.

        Raises:
            Exception: If the file extension is not supported and skip_unsupported is False.
            Exception: If the extractor fails to read the file and skip_errors is False.
        """
        path = Path(file_path) if isinstance(file_path, str) else file_path
        extension = path.suffix[1:].lower() if path.suffix else ""

        # Check if there's a specific extractor for this extension
        if extension not in self._registry.registered_extensions:
            if not self._skip_unsupported:
                logger.error(f"Unsupported file extension: {extension}")
                raise Exception(f"File extension {extension} not supported")
            if not path.exists():
                logger.warning(f"Skipping file that does not exist: {file_path}")
                return
            if extension not in self._told and not path.is_dir():
                self._told.add(extension)
                logger.warning(
                    f"readFile does not read {f'.{extension}' if extension else 'such'} "
                    f"files: skipping {file_path}, and any others."
                )
            # Use default extractor (skip_file) if skip_unsupported is True
            extractor = self._registry.get_extractor(file_path)
            if extractor is None:
                logger.error(f"Unsupported file extension: {extension}")
                raise Exception(f"File extension {extension} not supported")
        else:
            extractor = self._registry.get_extractor(file_path)
            if extractor is None:  # a registered extension always resolves
                raise RuntimeError(f"No extractor registered for {file_path}")

        logger.debug(f"Extracting content from file: {file_path}")
        try:
            yield from extractor(file_path)
        except Exception as exc:
            if not self._skip_errors:
                raise
            logger.warning(
                f"Skipping file that could not be read: {file_path} "
                f"({type(exc).__name__}: {exc})"
            )


@register_source("readDocuments")
@declare_category(
    "input",
    title="Open a folder of documents",
    words="papers pdf word files folder reports articles load",
)
@source()
def readDocuments(
    path: Annotated[PathStr, "A folder, one file, or a pattern such as papers/*.pdf"],
    recursive: Annotated[bool, "Read the folders inside the folder as well"] = False,
) -> Iterator[ExtractionResult]:
    """Read the text of every document in a folder, one item per document.

    Reads text, Markdown, HTML, Word and PDF files (PDF needs
    ``talkpipe[pypdf]``) in the order of their names; ``source`` is the file each
    came from. Files of other kinds are left out, and so is a file that cannot be
    read, which is logged. The rows of a table are read with ``readTable``.

    Raises:
        FileNotFoundError: If nothing matches ``path``.
    """
    files = sorted(
        listFiles(files_only=True, recursive=recursive)([os.path.expanduser(path)])
    )
    if not files:
        raise FileNotFoundError(
            f"There are no files in '{path}'."
            if Path(path).expanduser().is_dir()
            else f"There is no file or folder '{path}'."
        )
    documents = [f for f in files if not f.lower().endswith((*_TABLES, ".xlsx"))]
    if not documents:
        raise ValueError(f"'{path}' holds tables only. Read them with readTable.")
    yield from ReadFile()(documents)
