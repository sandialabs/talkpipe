import logging
import os
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from typing import Annotated, Any, Literal, TypedDict

from talkpipe import AbstractSegment, register_segment, segment
from talkpipe.data.extraction import ReadFile, listFiles
from talkpipe.data.text.chunking_units import ShingleText, splitText
from talkpipe.data.text.cleaning import stripBase64
from talkpipe.llm.embedding import LLMEmbed
from talkpipe.pipe.category import declare_category
from talkpipe.pipe.debug import progressTicks
from talkpipe.pipe.fields import ToDict, setAs
from talkpipe.pipe.io import Log, Print
from talkpipe.pipe.signature import (
    FLOAT,
    INPUT,
    IO,
    STR,
    UNKNOWN,
    Assigns,
    ConfiguredBy,
    Content,
    ListOf,
    MapOf,
    Meta,
    Params,
    PathStr,
    Requires,
    With,
    also_reads,
    declare_io,
    from_annotation,
    need,
)
from talkpipe.search.abstract import SearchResult
from talkpipe.search.lancedb import (
    LanceDBDocumentStore,
    add_to_lancedb,
    search_lancedb,
)
from talkpipe.util.config import get_config
from talkpipe.util.constants import (
    TALKPIPE_EMBEDDING_MODEL_NAME,
    TALKPIPE_EMBEDDING_MODEL_SOURCE,
)
from talkpipe.util.data_manipulation import assign_property, extract_property

logger = logging.getLogger(__name__)

# on_token_overflow mode strings (constants as defaults avoid Bandit B105/B107
# false positives on the "token" in the parameter name)
_OVERFLOW_ERROR: Literal["error"] = "error"
_OVERFLOW_TRUNCATE: Literal["truncate"] = "truncate"


class DocumentChunk(TypedDict):
    """One chunk of a document, as ``processDocuments`` emits it (a dictionary)."""

    content: Annotated[str, "The chunk's text", Content(primary=True)]
    source: Annotated[PathStr, "Path of the file the chunk came from", Meta()]
    id: Annotated[str, "Identifier of the extracted document", Meta()]
    title: Annotated[str, "Title of the extracted document", Meta()]
    shingle_text: Annotated[
        str, "The chunk with its neighbours, for embedding", Content()
    ]


_VECTOR = ListOf(FLOAT)


def _make_vector_database_io(p: Params) -> IO:
    """Dictionaries pass through with their embedding stored under ``vector``
    (each is stored whole, as addToLanceDB does without a field list)."""
    return IO(
        (Requires(MapOf(UNKNOWN)), need(p, "embedding_field"), Assigns("vector")),
        With(INPUT, "vector", _VECTOR),
    )


def _search_vector_database_io(p: Params) -> IO:
    """A query string, or an item holding one in ``query_field``; one list
    of results per query, emitted or stored under ``set_as``."""
    hits = ListOf(from_annotation(SearchResult))
    if not p["query_field"]:
        return IO((Requires(STR),), hits)
    query = need(p, "query_field")
    target = p["set_as"]
    if target:
        return IO(
            (query, Assigns("vector"), Assigns(target, "set_as")),
            With(With(INPUT, "vector", _VECTOR), target, hits),
        )
    return IO((query,), hits)


@segment()
def _separate_records(items: Iterable[Any]) -> Iterator[Any]:
    """Start each record of a file on a new line.

    A file read as several records (csv and jsonl rows) has its records
    shingled together, and shingles are joined with "" (see
    ProcessDocumentsSegment); without this, the last word of one row would
    run into the first word of the next.
    """
    previous: tuple[Any, bool] | None = None
    for item in items:
        source = extract_property(item, "source", fail_on_missing=False)
        content = extract_property(item, "content", fail_on_missing=False)
        if isinstance(content, str) and content:
            if previous is not None and previous[0] == source and not previous[1]:
                content = "\n" + content
                assign_property(item, "content", content)
            previous = (source, content[-1].isspace())
        yield item


@register_segment("processDocuments")
@declare_category(
    "search", title="Prepare documents for search", words="split chunks read"
)
@declare_io(accepts=str, emits=DocumentChunk)
class ProcessDocumentsSegment(AbstractSegment[Any, Any]):
    """Segment to read files, split, shingle, and prepare documents for vector DB ingestion.

    Its items are file paths or glob patterns, as for listFiles, which it
    applies itself: ``INPUT FROM echo[data="docs/**/*"] | processDocuments``.
    Do not put listFiles in front of it; a folder in that list would be read
    a second time.

    Each file is cut into chunks of at most chunk_size characters (at
    whitespace), and shingle_size consecutive chunks of one file are joined
    into a passage, the next passage starting shingle_size - overlap chunks
    later. With the defaults a passage is up to about 900 characters and
    passages share 300. The passage is in shingle_text and content. The rows
    of a csv, tsv or jsonl file are chunked one after another, so a passage
    can hold several rows; it keeps the id and title of its last row.
    """

    def __init__(
        self,
        chunk_size: Annotated[int, "Characters per chunk, cut at whitespace"] = 300,
        shingle_size: Annotated[int, "Chunks joined into each passage (shingle)"] = 3,
        overlap: Annotated[int, "Chunks shared by consecutive passages"] = 1,
        strip_base64: Annotated[
            bool,
            "If true, strip base64 payloads (e.g. embedded images) from content before chunking",
        ] = True,
        quiet: Annotated[
            bool,
            "If true, do not print each file's path and a tick per chunk to stdout; "
            "file paths are logged at DEBUG on the "
            "talkpipe.pipelines.vector_databases logger instead",
        ] = False,
    ):
        super().__init__()
        self.chunk_size = chunk_size
        self.shingle_size = shingle_size
        self.overlap = overlap
        self.strip_base64 = strip_base64
        self.quiet = quiet

        # listFiles is a segment expecting an iterable of patterns or values, so its input must be the patterns.
        # Store the shingled text as content so retrieved documents contain the same
        # text that was embedded, not just the final split chunk in the shingle.
        # splitText yields contiguous chunks that keep their trailing whitespace,
        # so shingles are joined with "" to rebuild the original text; joining
        # with " " used to insert a space inside words at every chunk boundary.
        # Base64 payloads are stripped before chunking: they embed to degenerate
        # vectors that outrank real content for every query.
        # With quiet=True each path goes to this module's logger at DEBUG, so
        # a consumer can turn it on through ordinary logging configuration.
        files = listFiles(full_path=True, files_only=True)
        files = files | (
            Log(level="DEBUG", log_name=logger.name) if self.quiet else Print()
        )
        source = files | ReadFile() | _separate_records()
        if self.strip_base64:
            source = source | stripBase64(field="content", set_as="content")
        pipeline = (
            source
            | splitText(field="content", set_as="content", criteria=self.chunk_size)
            | ShingleText(
                field="content",
                set_as="shingle_text",
                key="source",
                shingle_size=self.shingle_size,
                overlap=self.overlap,
                size_mode="count",
                delimiter="",
            )
            | ToDict(field_list="content,source,id,title,shingle_text")
            | setAs(field_list="shingle_text:content")
        )
        if not self.quiet:
            pipeline = pipeline | progressTicks(tick=".", tick_count=1, eol_count=50)
        self.pipeline = pipeline

    def transform(self, input_iter: Iterable[Any]) -> Iterator[Any]:
        yield from self.pipeline.transform(input_iter)


@register_segment("makeVectorDatabase")
@declare_category("search", title="Index by meaning", words="vector database")
@declare_io(also_reads(_make_vector_database_io, "doc_id_field", lenient=True))
class MakeVectorDatabaseSegment(AbstractSegment[Any, Any]):
    """Segment to create a vector database in LanceDB.

    This segment expects dictionary inputs representing documents.
    It embeds the specified field and stores the documents with their embeddings in LanceDB.

    Path supports multiple URI schemes:
    - File path: "./my_db" or "/path/to/db" - Persistent storage
    - Temp: "tmp://name" - Process-scoped temporary database (shared by name, auto-cleanup on exit)
    """

    def __init__(
        self,
        embedding_field: Annotated[str, "Field to use for embeddings"],
        embedding_model: Annotated[
            str | None,
            "Embedding model to use",
            ConfiguredBy(TALKPIPE_EMBEDDING_MODEL_NAME),
        ] = None,
        embedding_source: Annotated[
            str | None,
            "Embedding provider (e.g. ollama, openai, or model2vec)",
            ConfiguredBy(TALKPIPE_EMBEDDING_MODEL_SOURCE),
        ] = None,
        # Required. The default only lets the two parameters before it be
        # optional without moving it, which would break positional callers.
        path: Annotated[
            str | None,
            "Path to LanceDB database (required). Supports file paths or 'tmp://name'",
        ] = None,
        table_name: Annotated[str, "Name of the table in the database"] = "docs",
        doc_id_field: Annotated[str | None, "Field containing document ID"] = None,
        overwrite: Annotated[bool, "If true, overwrite existing table"] = False,
        fail_on_error: Annotated[
            bool, "If true, fail on error instead of logging"
        ] = True,
        batch_size: Annotated[
            int, "Batch size for committing in the vector database"
        ] = 100,
        optimize_on_batch: Annotated[
            bool,
            "If true, optimize the table after each batch.  Otherwise optimize after last batch.",
        ] = False,
        optimize_every: Annotated[
            int,
            "Optimize the table after at least this many rows have been added since the last optimization. 0 disables periodic optimization.",
        ] = 5000,
        on_token_overflow: Annotated[
            Literal["error", "truncate", "chunk_pool"],
            "When embedding fails as too long: error, truncate (shrink and retry), or chunk_pool",
        ] = _OVERFLOW_ERROR,
    ):
        super().__init__()
        if path is None:
            raise ValueError("makeVectorDatabase requires the 'path' parameter.")
        self.embedding_model = embedding_model
        self.embedding_source = embedding_source
        self.embedding_field = embedding_field
        self.path = path
        self.table_name = table_name
        self.doc_id_field = doc_id_field
        self.overwrite = overwrite
        self.fail_on_error = fail_on_error

        self.pipeline = LLMEmbed(
            model=self.embedding_model,
            source=self.embedding_source,
            field=self.embedding_field,
            set_as="vector",
            fail_on_error=self.fail_on_error,
            on_token_overflow=on_token_overflow,
        ) | add_to_lancedb(
            path=self.path,
            table_name=self.table_name,
            doc_id_field=self.doc_id_field,
            overwrite=self.overwrite,
            batch_size=batch_size,
            optimize_on_batch=optimize_on_batch,
            optimize_every=optimize_every,
        )

    def transform(self, input_iter: Iterable[Any]) -> Iterator[Any]:
        # LLMEmbed resolved missing names from config the same way.
        config = get_config()
        source = self.embedding_source or config.get(TALKPIPE_EMBEDDING_MODEL_SOURCE)
        model = self.embedding_model or config.get(TALKPIPE_EMBEDDING_MODEL_NAME)
        if not self.overwrite:
            check_append_embedder(self.path, self.table_name, model, source)
        stored = False
        for item in self.pipeline.transform(input_iter):
            stored = True
            yield item
        if stored:
            # Lets searchers (e.g. serverag) default to and verify the embedder.
            record_embedding_config(self.path, self.table_name, source, model)


@register_segment("searchVectorDatabase")
@declare_category("search", title="Search by meaning", words="similar vector find")
@declare_io(_search_vector_database_io)
class SearchVectorDatabaseSegment(AbstractSegment[Any, Any]):
    """Segment to search a vector database in LanceDB.

    This segment can accept either strings or dictionaries as input.
    - If query_field is None: Expects string inputs, which are embedded directly and
      search results are yielded (set_as must be None).
    - If query_field is specified: Expects dictionary inputs, embeds the specified field,
      and search results can be yielded directly (set_as=None) or attached to the input item.

    Path supports multiple URI schemes:
    - File path: "./my_db" or "/path/to/db" - Persistent storage
    - Temp: "tmp://name" - Process-scoped temporary database (shared by name, auto-cleanup on exit)
    """

    def __init__(
        self,
        embedding_model: Annotated[
            str | None,
            "Embedding model to use",
            ConfiguredBy(TALKPIPE_EMBEDDING_MODEL_NAME),
        ] = None,
        embedding_source: Annotated[
            str | None,
            "Embedding provider (e.g. ollama, openai, or model2vec)",
            ConfiguredBy(TALKPIPE_EMBEDDING_MODEL_SOURCE),
        ] = None,
        path: Annotated[
            str | None,
            "Path to LanceDB database. Supports file paths or 'tmp://name' for process-scoped temp (auto-cleanup)",
        ] = None,
        table_name: Annotated[str, "Name of the table in the database"] = "docs",
        query_field: Annotated[
            str | None,
            "Field containing the query text to embed. If None, expects string inputs.",
        ] = None,
        limit: Annotated[int, "Number of search results to return"] = 10,
        set_as: Annotated[
            str | None,
            "Field name to store search results. If None, yields results directly. Must be None if query_field is None.",
        ] = None,
        read_consistency_interval: Annotated[
            int, "Read consistency interval in seconds"
        ] = 10,
    ):
        super().__init__()
        self.query_field = query_field
        self.embedding_model = embedding_model
        self.embedding_source = embedding_source
        self.path = path
        self.table_name = table_name
        self.limit = limit
        self.set_as = set_as
        self.read_consistency_interval = read_consistency_interval

        # Validate: if query_field is None (string inputs), set_as must also be None
        if self.query_field is None and self.set_as is not None:
            raise ValueError(
                "set_as must be None when query_field is None (string inputs cannot have fields attached)"
            )

        # Build pipeline based on input type
        if self.query_field is None:
            # String inputs: embed directly, yield search results
            self.pipeline = LLMEmbed(
                model=self.embedding_model, source=self.embedding_source, field=None
            ) | search_lancedb(
                path=self.path,
                table_name=self.table_name,
                field=None,
                all_results_at_once=True,
                limit=self.limit,
                read_consistency_interval=self.read_consistency_interval,
            )
        else:
            # Dictionary inputs: embed field
            if self.set_as is not None:
                # Attach search results to input item
                self.pipeline = LLMEmbed(
                    model=self.embedding_model,
                    source=self.embedding_source,
                    field=self.query_field,
                    set_as="vector",
                ) | search_lancedb(
                    path=self.path,
                    table_name=self.table_name,
                    field="vector",
                    all_results_at_once=True,
                    set_as=self.set_as,
                    limit=self.limit,
                    read_consistency_interval=self.read_consistency_interval,
                )
            else:
                # Yield search results directly
                self.pipeline = LLMEmbed(
                    model=self.embedding_model,
                    source=self.embedding_source,
                    field=self.query_field,
                ) | search_lancedb(
                    path=self.path,
                    table_name=self.table_name,
                    field=None,
                    all_results_at_once=True,
                    limit=self.limit,
                    read_consistency_interval=self.read_consistency_interval,
                )

    def transform(self, input_iter: Iterable[Any]) -> Iterator[Any]:
        yield from self.pipeline.transform(input_iter)


class RagIngestError(RuntimeError):
    """A RAG database build failed for a reason the caller should surface."""


class EmbedderPreflightError(RagIngestError):
    """The embedder failed a test embedding before any documents were read."""


class EmbeddingDimensionMismatchError(RagIngestError):
    """The embedder's vector dimension does not match the existing database.

    Carries the expected (existing database) and actual (current embedder)
    dimensions so callers can build their own guidance messages.
    """

    def __init__(self, message: str, *, expected: int, actual: int):
        super().__init__(message)
        self.expected = expected
        self.actual = actual


class EmbeddingModelMismatchError(RagIngestError):
    """The embedder differs from the one recorded as having built the table."""


# Keys of the embedding provenance recorded on a table's vector column.
EMBEDDING_SOURCE_METADATA_KEY = "talkpipe.embedding_source"
EMBEDDING_MODEL_METADATA_KEY = "talkpipe.embedding_model"


@dataclass
class TableEmbeddingInfo:
    """What an existing vector table says about the embedder that built it.

    embedding_source and embedding_model are None for tables built before
    the provenance was recorded (or by tools that do not record it).
    """

    dimension: int | None
    rows: int
    embedding_source: str | None
    embedding_model: str | None


def record_embedding_config(
    path: str, table_name: str, embedding_source: str, embedding_model: str
) -> None:
    """Record the embedder that produced a table's vectors in the table itself.

    Best effort: a failure is logged and swallowed, because not being able to
    record the provenance must never fail an otherwise successful build.
    """
    try:
        LanceDBDocumentStore(path, table_name).set_vector_metadata(
            {
                EMBEDDING_SOURCE_METADATA_KEY: embedding_source,
                EMBEDDING_MODEL_METADATA_KEY: embedding_model,
            }
        )
    except Exception as exc:
        logger.warning(
            f"Could not record the embedding model in table '{table_name}' "
            f"at '{path}': {exc}"
        )


def read_embedding_info(path: str, table_name: str) -> TableEmbeddingInfo | None:
    """Describe the embedder behind an existing table; None if there is no table.

    A local path that does not exist yields None without creating it.
    """
    if "://" not in path and not os.path.exists(path):
        return None
    store = LanceDBDocumentStore(path, table_name)
    found = store.vector_metadata()
    if found is None:
        return None
    dimension, metadata = found
    return TableEmbeddingInfo(
        dimension=dimension,
        rows=store.count(),
        embedding_source=metadata.get(EMBEDDING_SOURCE_METADATA_KEY),
        embedding_model=metadata.get(EMBEDDING_MODEL_METADATA_KEY),
    )


def _check_recorded_embedder(
    info: TableEmbeddingInfo,
    embedding_model: str | None,
    embedding_source: str | None,
    purpose: str,
) -> None:
    """Raise EmbeddingModelMismatchError if the table records another embedder."""
    for kind, recorded, configured in (
        ("source", info.embedding_source, embedding_source),
        ("model", info.embedding_model, embedding_model),
    ):
        if recorded and recorded != configured:
            raise EmbeddingModelMismatchError(
                f"the database was built with embedding {kind} '{recorded}', "
                f"but '{configured}' is configured {purpose}; vectors from "
                f"different embedding models are not comparable."
            )


def check_append_embedder(
    path: str,
    table_name: str,
    embedding_model: str | None,
    embedding_source: str | None,
) -> None:
    """Fail fast when an embedder would add vectors to another model's table.

    Raises EmbeddingModelMismatchError when the table exists, holds rows, and
    records a different embedding source or model: mixing two models' vectors
    in one table makes the older rows unsearchable, silently when the two
    models share a dimension. Tables without recorded provenance, empty
    tables, and missing tables pass. Callers that overwrite the table skip
    this check.
    """
    info = read_embedding_info(path, table_name)
    if info is not None and info.rows:
        _check_recorded_embedder(
            info,
            embedding_model,
            embedding_source,
            "for this build; rebuild with overwrite, or add with the recorded model",
        )


def check_query_embedder(
    info: TableEmbeddingInfo,
    embedding_model: str | None,
    embedding_source: str | None,
) -> None:
    """Fail fast when an embedder cannot meaningfully query an existing table.

    Vectors are only comparable with a query embedded by the model that
    produced them; with any other model a search returns nothing useful and
    nothing says why. Raises EmbeddingModelMismatchError when the table
    records a different source or model, and, for a non-empty table,
    embeds a probe string and raises EmbeddingDimensionMismatchError when
    its length differs from the stored vectors' (EmbedderPreflightError if
    the probe itself fails). Tables without recorded provenance get only the
    dimension check.
    """
    _check_recorded_embedder(info, embedding_model, embedding_source, "for queries")
    if info.rows == 0 or not info.dimension:
        return
    try:
        vector = LLMEmbed(
            model=embedding_model, source=embedding_source
        ).embedder.execute_one("talkpipe embedder preflight")
    except Exception as exc:
        raise EmbedderPreflightError(
            f"a test embedding with {embedding_source}/{embedding_model} "
            f"failed; check that the embedding model is configured correctly "
            f"and that the provider is reachable. Provider error: {exc}"
        ) from exc
    if vector is not None and len(vector) != info.dimension:
        raise EmbeddingDimensionMismatchError(
            f"the database holds {info.dimension}-dimensional vectors, but "
            f"{embedding_source}/{embedding_model} produces "
            f"{len(vector)}-dimensional vectors, so no search can match; "
            f"query with the embedding model the database was built with.",
            expected=info.dimension,
            actual=len(vector),
        )


@dataclass
class RagIngestResult:
    """Outcome of one build_rag_database run.

    chunks_skipped counts chunks that were extracted from documents but
    dropped because their embedding failed; dimension is the embedding
    vector length observed during preflight (None when preflight is off).
    """

    chunks_indexed: int
    chunks_skipped: int
    files_indexed: int
    embedding_source: str
    embedding_model: str
    dimension: int | None


@dataclass
class _IngestTally:
    """Counters shared by the tally segments across one build_rag_database run.

    chunks_extracted counts chunks entering the embedder. LLMEmbed with
    fail_on_error false silently drops chunks whose embedding fails, so each
    stored chunk infers the drops since the previous one by comparing
    chunks_extracted against extracted_at_last_store.
    """

    chunks_extracted: int = 0
    chunks_indexed: int = 0
    chunks_skipped: int = 0
    extracted_at_last_store: int = 0
    seen_sources: set[str] = field(default_factory=set)


@segment()
def _tally_extracted_chunks(items: Iterable[Any], tally: _IngestTally) -> Iterator[Any]:
    """Pass chunks through unchanged, counting them as they enter the embedder."""
    for item in items:
        tally.chunks_extracted += 1
        yield item


@segment()
def _tally_stored_chunks(
    items: Iterable[Any],
    tally: _IngestTally,
    progress: Callable[[int, int, str], None] | None = None,
) -> Iterator[Any]:
    """Pass stored chunks through, tracking skips, files, and progress.

    Expects the dict items produced by ProcessDocumentsSegment (a "source"
    field identifies the originating file) after they have been stored.
    The optional progress callback receives (chunks_done, files_done,
    current_source_path) per stored chunk.
    """
    for item in items:
        tally.chunks_indexed += 1
        # Chunks consumed since the last stored one, minus this one, failed
        # to embed and were dropped by LLMEmbed when fail_on_error is false.
        tally.chunks_skipped += (
            tally.chunks_extracted - tally.extracted_at_last_store - 1
        )
        tally.extracted_at_last_store = tally.chunks_extracted
        source = str(item.get("source") or "") if isinstance(item, dict) else ""
        if source:
            tally.seen_sources.add(source)
        if progress is not None:
            progress(tally.chunks_indexed, len(tally.seen_sources), source)
        yield item


def build_rag_database(
    source_pattern: str | Iterable[str] | None,
    path: str,
    embedding_model: str | None = None,
    embedding_source: str | None = None,
    *,
    table_name: str = "docs",
    embedding_field: str = "shingle_text",
    chunk_size: int = 300,
    shingle_size: int = 3,
    overlap: int = 1,
    doc_id_field: str | None = None,
    overwrite: bool = False,
    batch_size: int = 100,
    fail_on_error: bool = False,
    on_token_overflow: Literal["error", "truncate", "chunk_pool"] = _OVERFLOW_TRUNCATE,
    expected_dimension: int | None = None,
    preflight: bool = True,
    progress: Callable[[int, int, str], None] | None = None,
    chunks: Iterable[dict[str, Any]] | None = None,
    quiet: bool = False,
) -> RagIngestResult:
    """Build a RAG vector database from documents matching a glob pattern.

    The single shared ingestion driver behind the makevectordatabase CLI and
    downstream applications (e.g. talkpipe-vault): documents are read,
    chunked, and shingled by ProcessDocumentsSegment, embedded by LLMEmbed,
    and stored in LanceDB by add_to_lancedb.

    Robustness contract, in contrast to composing the segments by hand:

    - Preflight: a test string is embedded before any documents are read, so
      an unreachable or misconfigured embedder fails immediately
      (EmbedderPreflightError) instead of paying a provider timeout per chunk
      and finishing with an empty database. When expected_dimension is given
      (e.g. read from metadata recorded at first build), a differing probe
      vector length raises EmbeddingDimensionMismatchError up front instead
      of failing on the first LanceDB write.
    - Unless overwrite is set, adding to a non-empty table that records a
      different embedding source or model raises EmbeddingModelMismatchError
      before any documents are read, so one table never mixes two models'
      vectors (which a dimension check cannot catch when the sizes match).
    - Over-long chunks are truncated and indexed by default rather than
      aborting the run (LLMEmbed's on_token_overflow="error" default raises
      even when fail_on_error is false).
    - Chunks whose embedding fails are counted and reported via
      RagIngestResult.chunks_skipped rather than dropped silently; if chunks
      were extracted but none embedded, RagIngestError is raised so callers
      cannot mistake a dead embedder for empty documents.

    The optional progress callback receives (chunks_done, files_done,
    current_source_path) as chunks are stored.

    chunks, when given, replaces reading and chunking: the dicts (already
    shaped like ProcessDocumentsSegment output, with embedding_field and a
    "source" field) are embedded and stored directly, and source_pattern
    must be None. Callers that chunk documents themselves, for example to
    build a keyword index from the same chunks first, keep the preflight,
    dimension check, overflow handling, and skip accounting above.

    quiet, when true, stops ProcessDocumentsSegment printing each file's
    path and a tick per chunk to stdout (paths are logged at DEBUG on the
    talkpipe.pipelines.vector_databases logger instead), for callers such as
    servers and background indexers that report progress through the
    progress callback or not at all.
    """
    if (chunks is None) == (source_pattern is None):
        raise ValueError("pass exactly one of source_pattern and chunks")
    config = get_config()
    embedding_model = embedding_model or config.get(TALKPIPE_EMBEDDING_MODEL_NAME)
    embedding_source = embedding_source or config.get(TALKPIPE_EMBEDDING_MODEL_SOURCE)

    embed_segment = LLMEmbed(
        model=embedding_model,
        source=embedding_source,
        field=embedding_field,
        set_as="vector",
        fail_on_error=fail_on_error,
        on_token_overflow=on_token_overflow,
    )

    if not overwrite:
        check_append_embedder(path, table_name, embedding_model, embedding_source)

    dimension: int | None = None
    if preflight:
        try:
            vector = embed_segment.embedder.execute_one("talkpipe embedder preflight")
        except Exception as exc:
            raise EmbedderPreflightError(
                f"a test embedding with {embedding_source}/{embedding_model} "
                f"failed before any documents were read; check that the "
                f"embedding model is configured correctly and that the "
                f"provider is reachable. Provider error: {exc}"
            ) from exc
        dimension = len(vector) if vector is not None else None
        if expected_dimension and dimension and dimension != expected_dimension:
            raise EmbeddingDimensionMismatchError(
                f"the existing database at '{path}' holds "
                f"{expected_dimension}-dimensional vectors, but "
                f"{embedding_source}/{embedding_model} produces "
                f"{dimension}-dimensional vectors; adding to it would fail. "
                f"Rebuild with overwrite, or restore the original embedder.",
                expected=expected_dimension,
                actual=dimension,
            )

    tally = _IngestTally()
    tally_and_embed = _tally_extracted_chunks(tally=tally) | embed_segment
    if chunks is None:
        tally_and_embed = (
            ProcessDocumentsSegment(
                chunk_size=chunk_size,
                shingle_size=shingle_size,
                overlap=overlap,
                quiet=quiet,
            )
            | tally_and_embed
        )
    pipeline = (
        tally_and_embed
        | add_to_lancedb(
            path=path,
            table_name=table_name,
            doc_id_field=doc_id_field,
            overwrite=overwrite,
            batch_size=batch_size,
        )
        | _tally_stored_chunks(tally=tally, progress=progress)
    )

    if chunks is not None:
        inputs: Iterable[Any] = chunks
    elif isinstance(source_pattern, str):
        inputs = [source_pattern]
    else:
        inputs = list(source_pattern or [])
    for _ in pipeline.transform(inputs):
        pass
    # Chunks consumed after the last stored one also failed to embed.
    tally.chunks_skipped += tally.chunks_extracted - tally.extracted_at_last_store

    if tally.chunks_indexed == 0 and tally.chunks_extracted > 0:
        raise RagIngestError(
            f"{tally.chunks_extracted} chunk(s) were extracted from the matched "
            f"documents, but none could be embedded with "
            f"{embedding_source}/{embedding_model}; check the log for the "
            f"embedding errors."
        )
    if tally.chunks_indexed:
        record_embedding_config(path, table_name, embedding_source, embedding_model)
    return RagIngestResult(
        chunks_indexed=tally.chunks_indexed,
        chunks_skipped=tally.chunks_skipped,
        files_indexed=len(tally.seen_sources),
        embedding_source=embedding_source,
        embedding_model=embedding_model,
        dimension=dimension,
    )
