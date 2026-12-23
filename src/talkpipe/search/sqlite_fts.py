"""Full-text search on SQLite FTS5, which ships with Python's ``sqlite3``.

An index is one SQLite database file. Its documents are stored in an FTS5
table with one column per indexed field and ranked with BM25; a second table
maps each document's ID to its row so documents can be replaced and deleted.

The segments are ``indexFTS`` and ``searchFTS``. They take the parameters the
2.0-retired ``indexWhoosh`` and ``searchWhoosh`` took, so a script moves over
by changing the segment names (and re-indexing: a Whoosh index directory is
not an FTS index).
"""

import json
import logging
import os
import re
import sqlite3
import threading
import time
import uuid
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from typing import Annotated, Any

from talkpipe.chatterlang import register_segment
from talkpipe.pipe import segment
from talkpipe.pipe.category import declare_category
from talkpipe.pipe.core import is_metadata
from talkpipe.pipe.metadata import Flush
from talkpipe.pipe.signature import (
    INPUT,
    IO,
    STR,
    UNKNOWN,
    MapOf,
    PathStr,
    also_reads,
    declare_io,
)
from talkpipe.util.config import parse_key_value_str
from talkpipe.util.data_manipulation import (
    DocID,
    Document,
    assign_property,
    extract_property,
    toDict,
)

from .abstract import (
    DocumentStore,
    MutableDocumentStore,
    SearchResult,
    TextSearchable,
    search_results_io,
)

logger = logging.getLogger(__name__)

_META_TABLE = "talkpipe_fts_meta"

#: Names a field cannot have: FTS5 reserves them. (``doc_id``, which holds
#: the document ID, is dropped from the fields rather than refused.)
RESERVED_FIELDS = frozenset({"rank", "rowid"})


class FTSIndexError(Exception):
    """The index cannot be opened or created as asked."""


def _quote(name: str) -> str:
    """``name`` as an SQL identifier."""
    return '"' + name.replace('"', '""') + '"'


def _literal_query(query: str) -> str:
    """``query`` with every word taken literally, all of them required.

    The fallback for text that is not valid FTS5 query syntax, such as a
    question with punctuation in it.
    """
    words = re.findall(r"\w+", query)
    return " ".join('"' + word + '"' for word in words)


def _doc_fields(fields: Iterable[str], doc: Document) -> dict[str, str]:
    """The indexable subset of ``doc``: the named fields it has, as strings."""
    return {field: str(doc.get(field, "")) for field in fields if field in doc}


class SQLiteFullTextIndex(DocumentStore, MutableDocumentStore, TextSearchable):
    """A full-text index in one SQLite file.

    Args:
        index_path: The database file. Its directory is created if needed.
        fields: The text fields to index. Required to create an index; when
            opening one, they must be the fields it was created with.
        autocommit: Commit after every change. ``FTSWriter`` turns this off
            and commits in batches.
    """

    def __init__(
        self,
        index_path: str,
        fields: list[str] | None = None,
        *,
        autocommit: bool = True,
    ):
        self.index_path = index_path
        self.autocommit = autocommit
        self._lock = threading.RLock()
        self._conn: sqlite3.Connection | None = None
        self.fields: list[str] = self._open(fields)

    # --- Opening -------------------------------------------------------------

    def _open(self, fields: list[str] | None) -> list[str]:
        path = self.index_path
        if fields is not None:
            # doc_id is always there; naming it is allowed, as with Whoosh
            fields = [f for f in fields if f != "doc_id"]
        if os.path.isdir(path):
            raise FTSIndexError(
                f"{path} is a directory, not an FTS index file. A Whoosh index "
                "directory cannot be opened as an FTS index: index the documents "
                'again into a file path, e.g. index_path="./index.db".'
            )
        exists = os.path.exists(path)
        if not exists and fields is None:
            raise FTSIndexError(
                f"No index at {path}. Fields must be provided when creating a new index."
            )
        if not exists:
            directory = os.path.dirname(os.path.abspath(path))
            os.makedirs(directory, exist_ok=True)

        try:
            conn = sqlite3.connect(path, timeout=30, check_same_thread=False)
            conn.execute("PRAGMA journal_mode=WAL")
            stored = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
                (_META_TABLE,),
            ).fetchone()
        except sqlite3.DatabaseError as exc:
            raise FTSIndexError(f"{path} is not an FTS index: {exc}") from exc
        self._conn = conn

        if stored:
            (value,) = conn.execute(
                "SELECT value FROM talkpipe_fts_meta WHERE key='fields'"
            ).fetchone()
            index_fields: list[str] = json.loads(value)
            if fields is not None and set(fields) != set(index_fields):
                conn.close()
                raise FTSIndexError(
                    f"Index fields {sorted(index_fields)} do not match "
                    f"expected {sorted(fields)}"
                )
            return index_fields

        if fields is None:
            conn.close()
            raise FTSIndexError(
                f"{path} is not an FTS index. Fields must be provided when "
                "creating a new index."
            )
        bad = sorted(RESERVED_FIELDS.intersection(f.lower() for f in fields))
        if bad or not fields:
            conn.close()
            raise FTSIndexError(
                f"Cannot index the fields {fields}: "
                + (f"{bad} are reserved names." if bad else "no fields given.")
            )
        columns = ", ".join(_quote(f) for f in fields)
        with conn:
            conn.execute(
                "CREATE TABLE talkpipe_fts_meta (key TEXT PRIMARY KEY, value TEXT)"
            )
            conn.execute(
                "INSERT INTO talkpipe_fts_meta VALUES ('fields', ?)",
                (json.dumps(fields),),
            )
            conn.execute(
                "CREATE TABLE talkpipe_fts_ids "
                "(rowid INTEGER PRIMARY KEY, doc_id TEXT NOT NULL UNIQUE)"
            )
            conn.execute(f"CREATE VIRTUAL TABLE talkpipe_fts USING fts5({columns})")
        return list(fields)

    @property
    def conn(self) -> sqlite3.Connection:
        if self._conn is None:
            raise FTSIndexError(f"The index at {self.index_path} is closed.")
        return self._conn

    # --- Writing -------------------------------------------------------------

    def _write(self, doc_id: DocID, doc: Document, upsert: bool = True) -> None:
        values = _doc_fields(self.fields, doc)
        columns = ", ".join(["rowid", *(_quote(f) for f in self.fields)])
        marks = ", ".join("?" * (len(self.fields) + 1))
        with self._lock:
            row = None
            if upsert:
                row = self.conn.execute(
                    "SELECT rowid FROM talkpipe_fts_ids WHERE doc_id=?", (doc_id,)
                ).fetchone()
            if row is not None:
                rowid = row[0]
                self.conn.execute("DELETE FROM talkpipe_fts WHERE rowid=?", (rowid,))
            else:
                rowid = self.conn.execute(
                    "INSERT INTO talkpipe_fts_ids (doc_id) VALUES (?)", (doc_id,)
                ).lastrowid
            self.conn.execute(
                f"INSERT INTO talkpipe_fts ({columns}) VALUES ({marks})",  # nosec B608 - table names are fixed; columns are _quote()d field names
                (rowid, *(values.get(f) for f in self.fields)),
            )
            if self.autocommit:
                self.conn.commit()

    def add_document(self, doc: Document, doc_id: DocID | None = None) -> DocID:
        """Add a document, replacing any with the same ID, and return its ID."""
        if doc_id is None:
            doc_id = str(uuid.uuid4())
        self._write(doc_id, doc)
        return doc_id

    def update_document(self, doc_id: DocID, doc: Document) -> bool:
        """Replace an existing document. False if there is none with that ID."""
        if self.get_document(doc_id) is None:
            logger.warning(f"Document {doc_id} not found for update")
            return False
        self._write(doc_id, doc)
        return True

    def upsert_document(self, document: Document, doc_id: DocID | None = None) -> DocID:
        """Add or replace a document, returning its ID."""
        return self.add_document(document, doc_id)

    def delete_document(self, doc_id: DocID) -> bool:
        """Delete a document by ID."""
        with self._lock:
            row = self.conn.execute(
                "SELECT rowid FROM talkpipe_fts_ids WHERE doc_id=?", (doc_id,)
            ).fetchone()
            if row is not None:
                self.conn.execute("DELETE FROM talkpipe_fts WHERE rowid=?", row)
                self.conn.execute("DELETE FROM talkpipe_fts_ids WHERE rowid=?", row)
            if self.autocommit:
                self.conn.commit()
        return True

    def clear(self) -> None:
        """Remove every document; the fields stay."""
        with self._lock:
            self.conn.execute("DELETE FROM talkpipe_fts")
            self.conn.execute("DELETE FROM talkpipe_fts_ids")
            self.conn.commit()

    def commit(self) -> None:
        """Make the changes so far durable and visible to searches."""
        with self._lock:
            self.conn.commit()

    def rollback(self) -> None:
        """Drop the changes since the last commit."""
        with self._lock:
            self.conn.rollback()

    # --- Reading -------------------------------------------------------------

    def _row_document(self, row: tuple[Any, ...]) -> Document:
        return {
            f: str(v) for f, v in zip(self.fields, row, strict=True) if v is not None
        }

    def get_document(self, doc_id: DocID) -> Document | None:
        """Retrieve a document by ID."""
        columns = ", ".join(f"f.{_quote(f)}" for f in self.fields)
        with self._lock:
            row = self.conn.execute(
                f"SELECT {columns} FROM talkpipe_fts_ids i "  # nosec B608 - table names are fixed; columns are _quote()d field names
                "JOIN talkpipe_fts f ON f.rowid = i.rowid WHERE i.doc_id=?",
                (doc_id,),
            ).fetchone()
        return None if row is None else self._row_document(row)

    def _search(self, match: str, limit: int) -> list[SearchResult]:
        columns = ", ".join(f"f.{_quote(f)}" for f in self.fields)
        with self._lock:
            rows = self.conn.execute(
                f"SELECT i.doc_id, -f.rank, {columns} FROM talkpipe_fts f "  # nosec B608 - table names are fixed; columns are _quote()d field names
                "JOIN talkpipe_fts_ids i ON i.rowid = f.rowid "
                "WHERE talkpipe_fts MATCH ? ORDER BY f.rank LIMIT ?",
                (match, limit),
            ).fetchall()
        return [
            SearchResult(
                doc_id=row[0], score=row[1], document=self._row_document(row[2:])
            )
            for row in rows
        ]

    def text_search(self, query: str, limit: int = 10) -> list[SearchResult]:
        """Documents matching ``query``, best first.

        ``query`` uses FTS5 syntax: words (all required), ``"a phrase"``,
        ``AND``/``OR``/``NOT``, ``prefix*`` and ``field:word``. Text that is
        not valid syntax is searched for word by word instead.
        """
        if not query or not query.strip():
            return []
        try:
            return self._search(query, limit)
        except sqlite3.OperationalError as exc:
            literal = _literal_query(query)
            logger.debug(
                f"Query {query!r} is not FTS5 syntax ({exc}); using {literal!r}"
            )
            if not literal:
                return []
            try:
                return self._search(literal, limit)
            except sqlite3.OperationalError as exc2:
                logger.error(f"Search failed for query '{query}': {exc2}")
                return []

    # --- Lifetime ------------------------------------------------------------

    def close(self) -> None:
        """Commit pending changes and close the database."""
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.commit()
                    self._conn.close()
                except sqlite3.Error as e:
                    logger.warning(f"Failed to close index: {e}")
                self._conn = None

    def __enter__(self) -> "SQLiteFullTextIndex":
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()


class _Writer:
    """An index that commits in batches: every ``commit_seconds``, or when told."""

    def __init__(self, idx: SQLiteFullTextIndex, commit_seconds: int) -> None:
        self.idx = idx
        self.commit_seconds = commit_seconds
        self.last_commit = time.time()

    def add_document(
        self, doc: Document, doc_id: DocID | None = None, upsert: bool = True
    ) -> DocID:
        if (
            self.commit_seconds >= 0
            and (time.time() - self.last_commit) > self.commit_seconds
        ):
            self.commit()
        if doc_id is None:
            doc_id = str(uuid.uuid4())
        self.idx._write(doc_id, doc, upsert=upsert)
        return doc_id

    def commit(self) -> None:
        self.idx.commit()
        self.last_commit = time.time()
        logger.debug("Index commit performed")

    def __getattr__(self, name: str) -> Any:
        return getattr(self.idx, name)


@contextmanager
def FTSWriter(
    index_path: str,
    fields: list[str] | None = None,
    overwrite: bool = False,
    commit_seconds: int = -1,
) -> Iterator[Any]:
    """Open an index for a batch of writes, committed at the end.

    With ``commit_seconds`` >= 0 it also commits when that many seconds have
    passed since the last commit. An error inside the block rolls back what
    was not yet committed.
    """
    idx = SQLiteFullTextIndex(index_path, fields, autocommit=False)
    if overwrite:
        idx.clear()
    writer = _Writer(idx, commit_seconds)
    try:
        yield writer
        idx.commit()
        logger.debug("Successfully committed index changes")
    except Exception:
        idx.rollback()
        raise
    finally:
        idx.close()


class _Searcher:
    def __init__(self, index_path: str) -> None:
        self.idx = SQLiteFullTextIndex(index_path)

    def text_search(self, query: str, limit: int = 10) -> list[SearchResult]:
        return self.idx.text_search(query, limit=limit)

    def reload(self) -> None:
        """Kept for the searcher interface: every search already sees the
        latest commit."""

    def __getattr__(self, name: str) -> Any:
        return getattr(self.idx, name)

    def close(self) -> None:
        self.idx.close()


@contextmanager
def FTSSearcher(index_path: str, reload_seconds: int = -1) -> Iterator[Any]:
    """Open an existing index for searching.

    ``reload_seconds`` is accepted for compatibility and has no effect: each
    search sees every change committed before it, by any process.
    """
    searcher = _Searcher(index_path)
    try:
        yield searcher
    finally:
        searcher.close()


@register_segment("indexFTS")
@declare_category("search", title="Index by word", words="keyword")
@declare_io(
    also_reads(
        lambda p: IO(emits=MapOf(UNKNOWN) if p["yield_doc"] else INPUT),
        "field_list",
        lenient=True,
    )
)
@segment(process_metadata=True)
def indexFTS(
    items: Annotated[Iterable[Any], "Iterator of items to index"],
    index_path: Annotated[PathStr, "Path to the index file (an SQLite database)"],
    field_list: Annotated[
        str | None, "Comma-separated list of fields to index (e.g. 'a:b,c')"
    ] = None,
    yield_doc: Annotated[
        bool, "If True, yield each indexed document. Otherwise yield the original item"
    ] = False,
    continue_on_error: Annotated[
        bool, "If True, continue processing other documents when one fails"
    ] = True,
    overwrite: Annotated[bool, "If True, clear existing index before indexing"] = False,
    commit_seconds: Annotated[
        int,
        "If > 0, commit changes if it has been this many seconds since the last commit",
    ] = -1,
) -> Iterator[Any]:
    """Index documents for full-text search with SQLite FTS5.

    Creates a searchable full-text index from items, stored in one SQLite
    file. Each item is indexed with the fields in field_list, ready for
    searchFTS. Indexes persist and can be extended by running indexFTS again
    on new items. SQLite comes with Python, so no extra package is needed.

    Mapping a field to the reserved name doc_id in field_list (e.g. "id:doc_id")
    supplies each document's unique ID and enables upsert behavior: indexing an
    item whose doc_id already exists replaces the earlier document. Without a
    doc_id mapping, IDs are generated and documents are always appended.

    A Flush event commits the changes so far, making them visible to searches.

    Useful for:
    - Building searchable document repositories
    - Creating local search capabilities for text data
    - Indexing log files, emails, or document collections

    Yields:
        Indexed documents (if yield_doc=True) or original items otherwise.
    """
    if field_list is None:
        field_list = "_:content"
    field_list_dict = parse_key_value_str(field_list)
    # doc_id is reserved: it supplies document IDs rather than a text field
    index_fields = [f for f in field_list_dict.values() if f != "doc_id"]
    indexed_count = 0
    error_count = 0

    with FTSWriter(
        index_path, index_fields, overwrite=overwrite, commit_seconds=commit_seconds
    ) as idx:
        for item in items:
            if is_metadata(item) and isinstance(item, Flush):
                idx.commit()
                continue

            try:
                d = toDict(item, field_list, fail_on_missing=False)
                # A freshly generated ID can never match an existing document,
                # so only items carrying their own doc_id need upsert handling
                upsert = "doc_id" in d
                doc_id = str(d.get("doc_id", uuid.uuid4()))
                document = {k: str(v) for k, v in d.items() if k != "doc_id"}
                idx.add_document(document, doc_id, upsert=upsert)
                indexed_count += 1
                yield d if yield_doc else item

            except Exception as e:
                error_count += 1
                logger.error(f"Error processing document: {e}")
                if not continue_on_error:
                    raise

    logger.info(
        f"Indexing completed: {indexed_count} documents indexed, {error_count} errors"
    )


@register_segment("searchFTS")
@declare_category("search", title="Search by word", words="keyword find")
@declare_io(lambda p: search_results_io(p, STR))
@segment(process_metadata=True)
def searchFTS(
    queries: Annotated[Iterable[Any], "Iterator of query strings"],
    index_path: Annotated[PathStr, "Path to the index file written by indexFTS"],
    limit: Annotated[int, "Maximum number of results to return for each query"] = 100,
    all_results_at_once: Annotated[
        bool,
        "If True, yield all results at once. Otherwise, yield one result at a time",
    ] = False,
    continue_on_error: Annotated[
        bool, "If True, continue with next query when one fails"
    ] = True,
    reload_seconds: Annotated[
        int,
        "No effect; kept so scripts written for searchWhoosh run unchanged. "
        "Every search sees the latest committed changes",
    ] = 60,
    field: Annotated[str, "Field to extract query from"] = "_",
    set_as: Annotated[str | None, "Field name to set results on input items"] = None,
) -> Iterator[Any]:
    """Search a full-text index written by indexFTS.

    Results are SearchResult objects holding the document ID, a relevance
    score (BM25; higher is better) and the document's fields. Can return all
    results for a query at once or stream them one at a time.

    Query syntax (SQLite FTS5):
    - hello world: documents containing both words
    - "hello world": the phrase
    - hello OR world: documents containing either word
    - hello NOT world: documents with hello but not world
    - content:python: a word in one field
    - hel*: words starting with hel

    The operators must be upper case. A query that is not valid syntax, such
    as a question with punctuation, is searched for word by word.

    Useful for:
    - Searching previously indexed document collections
    - Building interactive search interfaces
    - Filtering documents by text content

    Yields:
        SearchResult objects if all_results_at_once=False (one per result).
        List of SearchResult objects if all_results_at_once=True (all per query).
    """
    with FTSSearcher(index_path, reload_seconds=reload_seconds) as idx:
        for item in queries:
            if is_metadata(item) and isinstance(item, Flush):
                idx.reload()
                continue

            query = extract_property(item, field, fail_on_missing=True)
            try:
                results = idx.text_search(query, limit=limit)
                if all_results_at_once:
                    if set_as:
                        assign_property(item, set_as, results)
                        yield item
                    else:
                        yield results
                else:
                    if set_as:
                        raise ValueError(
                            "set_as only works with this segment if all_results_at_once is True."
                        )
                    yield from results

            except Exception as e:
                logger.error(f"Error searching for query '{query}': {e}")
                if not continue_on_error:
                    raise
