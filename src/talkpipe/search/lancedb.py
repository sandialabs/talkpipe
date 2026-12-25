import logging
import uuid
from collections.abc import Iterable, Iterator
from datetime import timedelta
from pathlib import Path
from typing import Annotated, Any

import lancedb
import numpy as np

from talkpipe import segment
from talkpipe.chatterlang import register_segment
from talkpipe.pipe.category import declare_category
from talkpipe.pipe.core import is_metadata
from talkpipe.pipe.metadata import Flush
from talkpipe.pipe.signature import (
    FLOAT,
    INPUT,
    IO,
    UNKNOWN,
    ListOf,
    MapOf,
    Params,
    Requires,
    also_reads,
    declare_io,
    need,
)
from talkpipe.util.collections import AdaptiveBuffer
from talkpipe.util.data_manipulation import (
    DocID,
    Document,
    VectorLike,
    assign_property,
    extract_property,
    toDict,
)
from talkpipe.util.os import get_process_temp_dir

from .abstract import (
    DocumentStore,
    SearchResult,
    VectorAddable,
    VectorSearchable,
    search_results_io,
)

logger = logging.getLogger(__name__)


def parse_db_path(path: str) -> str:
    """
    Parse database path, handling special URI schemes.

    Supported schemes:
    - Regular paths: "/path/to/db" -> "/path/to/db"
    - Temp DBs: "tmp://name" -> process-wide temp directory path

    Args:
        path: Database path or URI

    Returns:
        Resolved path suitable for lancedb.connect()

    Examples:
        >>> parse_db_path("/data/mydb")
        "/data/mydb"

        >>> parse_db_path("memory://")
        ValueError: memory:// is no longer supported

        >>> parse_db_path("tmp://my_cache")
        "/tmp/talkpipe_tmp/my_cache"  # actual temp dir

    Raises:
        ValueError: If tmp:// URI has no name, or if memory:// is used
    """
    if path.startswith("memory://"):
        raise ValueError(
            "memory:// is no longer supported. Use 'tmp://<name>' for process-scoped temp DBs or a filesystem path."
        )
    if path.startswith("tmp://"):
        # Extract name from URI
        name = path[6:]  # Remove "tmp://" prefix
        if not name:
            raise ValueError("tmp:// URI requires a name (e.g., tmp://my_db)")

        # Get process-wide temp directory
        return get_process_temp_dir(name)

    # Pass through other URIs/paths
    return path


@register_segment("searchLanceDB", "searchLancDB")
@declare_category(
    "search", title="Search vectors in LanceDB", words="similar vector database find"
)
@declare_io(lambda p: search_results_io(p, ListOf(FLOAT)))
@segment()
def search_lancedb(
    items: Annotated[Iterable[Any], "Items with the query vectors"],
    path: Annotated[
        str | None,
        "Path to the LanceDB database. Supports file paths or 'tmp://name' for process-scoped temp (auto-cleanup)",
    ],
    table_name: Annotated[str, "Table name in the LanceDB database"],
    all_results_at_once: Annotated[bool, "If true, return all results at once"] = False,
    field: Annotated[str | None, "Field with the vector"] = None,
    set_as: Annotated[str | None, "Set the results as this variable"] = None,
    limit: Annotated[int, "Number of results to return per query"] = 10,
    vector_dim: Annotated[int | None, "Expected dimension of vectors"] = None,
    read_consistency_interval: Annotated[
        int, "Read consistency interval in seconds"
    ] = 10,
) -> Iterator[Any]:
    """Search for similar vectors in a LanceDB vector database.

    Searches a vector database created with addToLanceDB using vector similarity search.
    For each input item, extracts a query vector and finds the most similar vectors in
    the database, returning the associated documents.

    LanceDB is optimized for vector similarity search and supports approximate nearest
    neighbor (ANN) search for efficient similarity matching. Each result's score is
    the cosine similarity between the query and the stored vector, in [-1, 1]
    (1 is identical direction), whether or not the vectors are normalized.

    Path supports storage options:
    - "/path/to/db": Persistent file-based database
    - "tmp://name": Process-scoped temporary database (shared by name, auto-cleanup on exit)

    Useful for:
    - Building semantic search systems
    - Finding similar items using embeddings
    - Recommendation systems based on vector similarity
    - Image or text similarity matching

    Yields:
        SearchResult objects or lists of SearchResult objects.
    """
    if path is None or table_name is None:
        raise ValueError("Both 'path' and 'table' parameters must be provided.")

    if set_as is not None and not all_results_at_once:
        raise ValueError("If 'set_as' is provided, 'all_results_at_once' must be True.")

    # Use LanceDBDocumentStore for consistent interface
    doc_store = LanceDBDocumentStore(
        path, table_name, vector_dim, read_consistency_interval
    )

    for item in items:
        query_vector = extract_property(item, field) if field else item

        # Get SearchResult objects from document store
        search_results = doc_store.vector_search(query_vector, limit)

        if set_as:
            assign_property(item, set_as, search_results)
            yield item
        elif all_results_at_once:
            yield search_results
        else:
            # Yield individual SearchResult objects
            yield from search_results


def _add_to_lancedb_io(p: Params) -> IO:
    """Items pass through; the vector is read from ``vector_field``. Without
    ``metadata_field_list`` the whole item is stored, so it must be a
    dictionary."""
    vector = need(p, "vector_field", ListOf(FLOAT))
    if p["metadata_field_list"]:
        return IO((vector,), INPUT)
    return IO((Requires(MapOf(UNKNOWN)), vector), INPUT)


@register_segment("addToLanceDB", "addToLancDB")
@declare_category(
    "search", title="Add vectors to LanceDB", words="vector database store index"
)
@declare_io(
    also_reads(
        _add_to_lancedb_io,
        "doc_id_field",
        "metadata_field_list",
        lenient=True,
    )
)
@segment(process_metadata=True)
def add_to_lancedb(
    items: Annotated[Iterable[Any], "Items with the vectors and documents"],
    path: Annotated[
        str,
        "Path to the LanceDB database. Supports file paths or 'tmp://name' for process-scoped temp (auto-cleanup)",
    ],
    table_name: Annotated[str, "Table name in the LanceDB database"],
    vector_field: Annotated[str, "The field containing the vector data"] = "vector",
    doc_id_field: Annotated[str | None, "Field containing document ID"] = None,
    metadata_field_list: Annotated[str | None, "Optional metadata field list"] = None,
    overwrite: Annotated[bool, "If true, overwrite existing table"] = False,
    vector_dim: Annotated[int | None, "Expected dimension of vectors"] = None,
    batch_size: Annotated[int, "Maximum batch size for adding vectors"] = 1,
    optimize_on_batch: Annotated[
        bool,
        "If true, optimize the table after each batch.  Otherwise optimize after last batch.",
    ] = False,
    optimize_every: Annotated[
        int,
        "Optimize the table after at least this many rows have been added since the last optimization. 0 disables periodic optimization.",
    ] = 5000,
    skip_zero_vectors: Annotated[
        bool,
        "If true, skip items whose vector has zero magnitude instead of indexing them",
    ] = True,
) -> Iterator[Any]:
    """Add vectors and documents to a LanceDB vector database.

    Builds a searchable vector index from items containing embeddings (vectors).
    Each item should have a vector field (typically embeddings from a model) and
    associated metadata or documents to return in search results.

    LanceDB stores both the vectors for similarity search and the associated documents
    for retrieval. Vectors are indexed for efficient approximate nearest neighbor search.

    Path supports storage options:
    - "/path/to/db": Persistent file-based database
    - "tmp://name": Process-scoped temporary database (shared by name, auto-cleanup on exit)

    When doc_id_field is provided, uses upsert behavior: if a document with the same
    ID already exists, it is updated with the new vector and metadata. When
    doc_id_field is omitted, IDs are freshly generated and rows are appended, which
    is significantly faster for long-running ingests.

    The table is optimized (small fragments compacted, indices updated, old table
    versions pruned) periodically as controlled by optimize_every and
    optimize_on_batch, and once more at the end of the stream. Without periodic
    optimization, a long ingest accumulates one table version and fragment per
    batch, which steadily increases memory use and slows every subsequent write.

    When skip_zero_vectors is true (the default), items whose vector has zero
    magnitude are passed through without being added to the database. A zero
    vector usually means the embedded text contained nothing the embedding model
    recognizes (e.g. base64 or binary content). Its cosine similarity to any
    query is undefined, so it cannot be ranked (LanceDB drops it from cosine
    search results), and under the L2 metric it sits closer to every query than
    unrelated real documents, polluting all search results if indexed.

    Useful for:
    - Creating semantic search indexes from embeddings
    - Building recommendation systems
    - Storing document embeddings for similarity matching
    - Building multi-modal search systems

    Returns:
        The original items with the document IDs added.
    """
    if path is None or table_name is None:
        raise ValueError("Both 'path' and 'table' parameters must be provided.")

    # Use LanceDBDocumentStore for consistent interface
    doc_store = LanceDBDocumentStore(path, table_name, vector_dim)

    # Handle overwrite by dropping table if it exists
    if overwrite:
        try:
            db = doc_store._get_db()
            # Try to drop the table if it exists
            try:
                db.drop_table(table_name)
            except (FileNotFoundError, ValueError):
                # Table doesn't exist, which is fine
                logger.info(f"Table '{table_name}' does not exist, nothing to drop.")
            # Reset the cached table reference
            doc_store._table = None
        except Exception:
            # If there's any issue with dropping, continue
            logger.warning(
                f"Could not drop table '{table_name}' for overwrite. Continuing without dropping."
            )

    # Without a doc_id_field every ID is a fresh UUID that can never match an
    # existing row, so append instead of paying merge_insert's scan of the table.
    upsert = doc_id_field is not None
    max_batch_size = max(1, batch_size)
    buffer = AdaptiveBuffer(max_size=max_batch_size)
    rows_since_optimize = 0  # Rows written since the table was last optimized

    for item in items:
        # Check if this is a Flush event
        if is_metadata(item) and isinstance(item, Flush):
            # Flush the buffer and add any partial items
            flush_batch = buffer.flush()
            if flush_batch is not None:
                doc_store.add_vectors(flush_batch, upsert=upsert)
                rows_since_optimize += len(flush_batch)
            # Optimize if anything has been written since the last optimization
            if rows_since_optimize > 0:
                doc_store.optimize()
                rows_since_optimize = 0
            # Don't yield Flush events - consume them
            continue

        # Extract vector
        vector = extract_property(item, vector_field, fail_on_missing=True)
        if not isinstance(vector, (list, tuple, np.ndarray)):
            raise ValueError(
                f"Vector field '{vector_field}' must be a list, tuple, or numpy array"
            )

        if skip_zero_vectors and not np.any(np.asarray(vector, dtype=np.float64)):
            ident = (
                extract_property(item, doc_id_field, fail_on_missing=False)
                if doc_id_field
                else None
            )
            logger.warning(
                f"Skipping zero-magnitude vector (doc id: {ident}): the embedded text "
                "likely contained nothing the embedding model recognizes (e.g. base64 data), "
                "and indexing it would make it a near-match for every query."
            )
            yield item
            continue

        if doc_id_field:
            doc_id = extract_property(item, doc_id_field, fail_on_missing=False)
        else:
            doc_id = str(uuid.uuid4())
            assign_property(item, "_doc_id", doc_id)

        # Extract metadata
        if metadata_field_list:
            metadata = toDict(item, metadata_field_list, fail_on_missing=False)
        else:
            # Use the entire item as metadata, excluding the vector field
            if isinstance(item, dict):
                metadata = {k: v for k, v in item.items() if k != vector_field}
            else:
                raise ValueError(
                    "If 'metadata_field_list' is not provided, item must be a dict to extract fields."
                )

        # Convert metadata to Document format (string keys and values)
        document = {str(k): str(v) for k, v in metadata.items()}

        batch = buffer.append((vector, document, doc_id))
        if batch is not None:
            doc_store.add_vectors(batch, upsert=upsert)
            rows_since_optimize += len(batch)
            if optimize_on_batch or (
                optimize_every > 0 and rows_since_optimize >= optimize_every
            ):
                doc_store.optimize()
                rows_since_optimize = 0

        yield item

    final_batch = buffer.flush()
    if final_batch is not None:
        doc_store.add_vectors(final_batch, upsert=upsert)
        rows_since_optimize += len(final_batch)
    # Final optimization if anything has been written since the last one
    if rows_since_optimize > 0:
        doc_store.optimize()


class LanceDBDocumentStore(DocumentStore, VectorAddable, VectorSearchable):
    """A LanceDB-based document store that implements vector storage and search capabilities."""

    def __init__(
        self,
        path: str,
        table_name: str = "documents",
        vector_dim: int | None = None,
        read_consistency_interval: int | None = 10,
    ):
        """
        Initialize the LanceDB document store.

        Args:
            path: Path to the LanceDB database. Supports:
                  - Regular paths: "/path/to/db"
                  - Temp DBs: "tmp://name" (process-wide, auto-cleanup)
            table_name: Name of the table to store documents in
            vector_dim: Expected dimension of vectors (optional, inferred from first vector)
        """
        self.original_path = path  # Keep original for reference
        self.path = parse_db_path(path)  # Resolve tmp:// and other URIs
        self.table_name = table_name
        self.vector_dim = vector_dim
        self._db: lancedb.DBConnection | None = None
        self._table: lancedb.table.Table | None = None
        self._id_index_ensured = False
        self.read_consistency_interval = read_consistency_interval

    def _get_db(self) -> lancedb.DBConnection:
        """Get or create database connection."""
        if self._db is None:
            # Convert integer seconds to timedelta if needed
            if self.read_consistency_interval is not None:
                interval = timedelta(seconds=self.read_consistency_interval)
            else:
                interval = None
            self._db = lancedb.connect(self.path, read_consistency_interval=interval)
        return self._db

    def _get_table(
        self, schema_if_missing: list[dict[str, Any]] | None = None
    ) -> tuple[Any, bool]:
        """Get or create table with provided schema."""
        created_and_updated = False
        if self._table is None:
            if (
                schema_if_missing is None
                and self._db is None
                and "://" not in self.path
                and not Path(self.path).exists()
            ):
                # connecting would create the directory
                raise ValueError(
                    f"vector database not found at '{self.path}'. Check the path, or "
                    "build it first (makeVectorDatabase, addToLanceDB)."
                )
            db = self._get_db()
            try:
                self._table = db.open_table(self.table_name)
            except (FileNotFoundError, ValueError):  # ValueError for "Table not found"
                if schema_if_missing is not None:
                    # Create table with provided schema data
                    self._table = db.create_table(self.table_name, schema_if_missing)
                    created_and_updated = True
                else:
                    raise ValueError(
                        f"Table '{self.table_name}' not found in '{self.path}'. Add documents to it first."
                    ) from None
        return self._table, created_and_updated

    def _ensure_id_index(self) -> None:
        """Ensure a BTree scalar index exists on the 'id' column.

        merge_insert has to scan every row not covered by an index on its join key,
        so without this index each upsert batch costs O(table size) and long ingests
        slow down quadratically while memory climbs.
        """
        if self._id_index_ensured:
            return
        table, _ = self._get_table()
        try:
            has_index = any(
                "id" in getattr(idx, "columns", []) for idx in table.list_indices()
            )
            if not has_index:
                try:
                    from lancedb.index import BTree

                    table.create_index("id", config=BTree())
                except (ImportError, TypeError):
                    # Older lancedb versions without the unified create_index API
                    table.create_scalar_index("id")
        except Exception as e:
            logger.warning(
                f"Could not create scalar index on 'id' for table '{self.table_name}': {e}. Upserts may be slow on large tables."
            )
        self._id_index_ensured = True

    def optimize(self, cleanup_older_than_seconds: float | None = 120.0) -> None:
        """Compact small fragments, update indices, and prune old table versions.

        Every write commits a new table version and fragment. During a long ingest
        these accumulate by the thousands, steadily increasing memory use and
        slowing each subsequent write and search, so this should be called
        periodically while ingesting and once more when done.

        Args:
            cleanup_older_than_seconds: Prune table versions older than this many
                seconds. The default of 120 seconds is comfortably longer than the
                read_consistency_interval used by concurrent readers. Pass None to
                keep LanceDB's default retention (about a week), which leaves all
                versions from a long ingest on disk.
        """
        table, _ = self._get_table()
        cleanup = (
            timedelta(seconds=cleanup_older_than_seconds)
            if cleanup_older_than_seconds is not None
            else None
        )
        table.optimize(cleanup_older_than=cleanup)

    def _validate_vector(self, vector: VectorLike) -> list[float]:
        """Validate vector and return as list of floats."""
        if isinstance(vector, np.ndarray):
            vec_array = vector
        else:
            vec_array = np.array(vector, dtype=np.float32)

        if vec_array.ndim != 1:
            raise ValueError("Vector must be 1-dimensional")
        if not np.issubdtype(vec_array.dtype, np.number):
            raise ValueError("Vector must contain only numbers")

        if self.vector_dim is None:
            self.vector_dim = len(vec_array)
        elif len(vec_array) != self.vector_dim:
            raise ValueError(
                f"Vector dimension {len(vec_array)} doesn't match expected {self.vector_dim}"
            )

        values: list[float] = vec_array.tolist()
        return values

    def _serialize_document(self, document: Document) -> str:
        """Serialize document to JSON string for storage."""
        import json

        return json.dumps(document)

    def _deserialize_document(self, document_str: str) -> Document:
        """Deserialize document from JSON string."""
        import json

        document: Document = json.loads(document_str)
        return document

    # DocumentStore protocol implementation
    def get_document(self, doc_id: DocID) -> Document | None:
        """Retrieve a document by ID."""
        try:
            table, _created_and_updated = self._get_table()
            results = table.search().where(f"id = '{doc_id}'").to_list()
            if results:
                return self._deserialize_document(results[0]["document"])
            return None
        except Exception as e:
            logger.warning(
                f"get_document({doc_id!r}) failed on table '{self.table_name}': {e}"
            )
            return None

    # VectorAddable protocol implementation
    def add_vector(
        self, vector: VectorLike, document: Document, doc_id: DocID | None = None
    ) -> DocID:
        return self.add_vectors([(vector, document, doc_id)])[0]

    def add_vectors(
        self,
        documents: list[tuple[VectorLike, Document, DocID | None]],
        upsert: bool = True,
    ) -> list[DocID]:
        """Add multiple vectors to the store in a batch operation.

        Args:
            documents: List of tuples in format (vector, document, doc_id) where:
                      - vector: VectorLike - the vector data
                      - document: Document - the document metadata
                      - doc_id: Optional[DocID] - document ID (generated if None)
            upsert: If True, rows whose ID already exists are updated in place.
                    If False, rows are appended without checking for existing IDs,
                    which is much faster when IDs are known to be new.

        Returns:
            List of document IDs for the added vectors
        """
        if not documents:
            return []

        doc_ids = []
        schema_data = []

        for vector, document, doc_id in documents:
            vec_list = self._validate_vector(vector)

            if doc_id is None:
                doc_id = str(uuid.uuid4())

            doc_ids.append(doc_id)

            schema_data.append(
                {
                    "id": doc_id,
                    "vector": vec_list,
                    "document": self._serialize_document(document),
                }
            )

        table, created_and_updated = self._get_table(schema_if_missing=schema_data)

        if not created_and_updated:
            if upsert:
                # Keep 'id' indexed so merge_insert doesn't scan the whole table per batch
                self._ensure_id_index()
                table.merge_insert(
                    "id"
                ).when_matched_update_all().when_not_matched_insert_all().execute(
                    schema_data
                )
            else:
                # Fresh IDs can never match an existing row; append directly
                table.add(schema_data)

        return doc_ids

    # VectorSearchable protocol implementation
    def vector_search(self, vector: VectorLike, limit: int = 10) -> list[SearchResult]:
        """Search for vectors similar to the given vector.

        Each result's ``score`` is the cosine similarity between the query and
        the stored vector, in [-1, 1]. Use :meth:`vector_search_raw` when
        LanceDB's distance itself is needed, for example to merge hits from
        several stores that share an embedder by distance, nearest first.
        """
        return [result for _distance, result in self.vector_search_raw(vector, limit)]

    def vector_search_raw(
        self, vector: VectorLike, limit: int = 10
    ) -> list[tuple[float, SearchResult]]:
        """Search like :meth:`vector_search`, returning the raw distance beside each hit.

        Returns ``(distance, result)`` pairs, nearest first, where ``distance`` is
        LanceDB's ``_distance`` for the hit under the cosine metric (``1 - cos``,
        in [0, 2]) and ``result`` is the same :class:`SearchResult` that
        :meth:`vector_search` would return (its ``score`` is ``1.0 - distance``).
        Distances from several stores that share an embedder can be merged
        directly, smallest first.

        Like :meth:`vector_search`, a missing table or a failed search is logged
        and yields an empty list.
        """
        vec_list = self._validate_vector(vector)

        try:
            table, _created_and_updated = self._get_table()
            results = (
                table.search(vec_list).distance_type("cosine").limit(limit).to_list()
            )

            search_results = []
            for result in results:
                # Under the cosine metric LanceDB returns 1 - cos as _distance, so
                # the score is the cosine similarity in [-1, 1], independent of
                # vector norm (LanceDB's default squared-L2 metric clipped most
                # hits to 0 here).
                distance = float(result.get("_distance", 0.0))
                score = 1.0 - distance

                search_result = SearchResult(
                    score=score,
                    doc_id=result["id"],
                    document=self._deserialize_document(result["document"]),
                )
                search_results.append((distance, search_result))

            return search_results
        except Exception as e:
            logger.warning(
                f"Nothing was found: vector_search failed on table "
                f"'{self.table_name}' of '{self.path}': {e}"
            )
            return []

    def delete_document(self, doc_id: DocID) -> bool:
        """Delete a document by ID."""
        try:
            table, _created_and_updated = self._get_table()
            table.delete(f"id = '{doc_id}'")
            return True
        except Exception as e:
            logger.warning(
                f"delete_document({doc_id!r}) failed on table '{self.table_name}': {e}"
            )
            return False

    def delete_by_id_prefix(self, prefixes: str | Iterable[str]) -> None:
        """Delete every document whose ID starts with any of the given prefixes.

        A consumer that keys its rows as ``<file id>:<chunk n>`` can remove all
        chunks of a file in one call. Prefixes are matched literally (no LIKE
        wildcards), so any string is safe to pass. The table is left untouched
        when it does not exist yet; a failed delete raises.

        Args:
            prefixes: One prefix, or an iterable of them. Deletes are issued in
                batches of 50 prefixes per predicate.
        """
        if isinstance(prefixes, str):
            prefixes = [prefixes]
        prefixes = list(prefixes)
        if not prefixes:
            return
        try:
            table, _created_and_updated = self._get_table()
        except ValueError:
            logger.debug(
                f"delete_by_id_prefix: table '{self.table_name}' does not exist, nothing to delete."
            )
            return
        for start in range(0, len(prefixes), 50):
            clauses = []
            for prefix in prefixes[start : start + 50]:
                literal = prefix.replace("'", "''")  # SQL string literal escaping
                clauses.append(f"starts_with(id, '{literal}')")
            table.delete(" OR ".join(clauses))

    def drop(self) -> None:
        """Drop the store's table, discarding every document and vector.

        A no-op when the table does not exist. The next :meth:`add_vector` or
        :meth:`add_vectors` call recreates it.
        """
        try:
            self._get_db().drop_table(self.table_name)
        except (FileNotFoundError, ValueError):
            logger.debug(
                f"drop: table '{self.table_name}' does not exist, nothing to drop."
            )
        self._table = None
        self._id_index_ensured = False

    def update_document(
        self, doc_id: DocID, document: Document, vector: VectorLike | None = None
    ) -> bool:
        """Update an existing document, keeping its vector unless one is given.

        Returns False, leaving the store as it was, when the document does not
        exist or the update fails.
        """
        try:
            table, _created_and_updated = self._get_table()
            results = table.search().where(f"id = '{doc_id}'").to_list()
            if not results:
                return False

            # add_vector upserts, so the old row is replaced in one step and
            # survives if the new vector is rejected.
            self.add_vector(
                results[0]["vector"] if vector is None else vector, document, doc_id
            )
            return True
        except Exception as e:
            logger.warning(
                f"update_document({doc_id!r}) failed on table '{self.table_name}': {e}"
            )
            return False

    def count(self) -> int:
        """Return the number of documents in the store."""
        try:
            table, _created_and_updated = self._get_table()
            # Use count_rows method if available, otherwise fallback to counting all results
            if hasattr(table, "count_rows"):
                return int(table.count_rows())
            return len(table.search().to_list())
        except Exception as e:
            logger.warning(f"count failed on table '{self.table_name}': {e}")
            return 0

    def vector_metadata(self) -> tuple[int | None, dict[str, str]] | None:
        """Return the stored vectors' dimension and the vector column's metadata.

        None when the table does not exist. The metadata is the free-form
        string mapping kept in the table schema on the ``vector`` column (see
        :meth:`set_vector_metadata`); it is empty for tables that never had
        any recorded.
        """
        try:
            table, _created_and_updated = self._get_table()
        except (FileNotFoundError, ValueError):
            return None
        vector_field = table.schema.field("vector")
        metadata = {
            key.decode(): value.decode()
            for key, value in (vector_field.metadata or {}).items()
        }
        return getattr(vector_field.type, "list_size", None), metadata

    def set_vector_metadata(self, metadata: dict[str, str]) -> None:
        """Merge ``metadata`` into the vector column's schema metadata.

        The metadata is stored in the table itself, so it travels with the
        database and survives later appends, upserts, and optimization.
        Raises ValueError when the table does not exist.
        """
        table, _created_and_updated = self._get_table()
        current = self.vector_metadata()
        merged = {**(current[1] if current else {}), **metadata}
        table.replace_field_metadata("vector", merged)

    def list_ids(self) -> list[DocID]:
        """Return a list of all document IDs."""
        try:
            table, _created_and_updated = self._get_table()
            results = table.search().select(["id"]).to_list()
            return [result["id"] for result in results]
        except Exception as e:
            logger.warning(f"list_ids failed on table '{self.table_name}': {e}")
            return []
