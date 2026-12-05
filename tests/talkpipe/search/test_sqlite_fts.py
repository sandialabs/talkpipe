import contextlib
import os
import shutil
import tempfile
import uuid
from unittest import mock

import pytest

from talkpipe.chatterlang import compile
from talkpipe.pipe.metadata import Flush
from talkpipe.search.abstract import SearchResult
from talkpipe.search.sqlite_fts import (
    FTSIndexError,
    FTSSearcher,
    FTSWriter,
    SQLiteFullTextIndex,
    indexFTS,
    searchFTS,
)


@pytest.fixture
def temp_index_dir():
    """The index file, in a directory removed afterwards (the name is historical)."""
    dirpath = tempfile.mkdtemp()
    yield os.path.join(dirpath, "index.db")
    shutil.rmtree(dirpath)


@pytest.fixture
def index_fields():
    return ["title", "content"]


@pytest.fixture
def sample_docs():
    return [
        {
            "doc_id": str(uuid.uuid4()),
            "title": "Hello World",
            "content": "This is a test document.",
        },
        {
            "doc_id": str(uuid.uuid4()),
            "title": "Another Doc",
            "content": "More content here.",
        },
        {
            "doc_id": str(uuid.uuid4()),
            "title": "Python",
            "content": "Python is great for testing.",
        },
    ]


def test_create_index_and_add_document(temp_index_dir, index_fields, sample_docs):
    with SQLiteFullTextIndex(temp_index_dir, index_fields) as idx:
        for doc in sample_docs:
            idx.add_document(doc)
    # Reopen and search
    idx = SQLiteFullTextIndex(temp_index_dir, index_fields)
    results = idx.text_search("Python")
    assert any("Python" in r.document["title"] for r in results)
    idx.clear()


def test_search_returns_expected_results(temp_index_dir, index_fields, sample_docs):
    with SQLiteFullTextIndex(temp_index_dir, index_fields) as idx:
        for doc in sample_docs:
            idx.add_document(doc)
    idx = SQLiteFullTextIndex(temp_index_dir, index_fields)
    results = idx.text_search("test")
    assert any("test" in r.document["content"] for r in results)
    assert all(isinstance(r, SearchResult) for r in results)


def test_add_document_without_doc_id(temp_index_dir, index_fields):
    doc = {"title": "No ID", "content": "Should auto-generate doc_id"}
    with SQLiteFullTextIndex(temp_index_dir, index_fields) as idx:
        idx.add_document(doc)
    idx = SQLiteFullTextIndex(temp_index_dir, index_fields)
    results = idx.text_search("No ID")
    assert len(results) == 1
    assert results[0].doc_id is not None


def test_clear_removes_all_documents(temp_index_dir, index_fields, sample_docs):
    with SQLiteFullTextIndex(temp_index_dir, index_fields) as idx:
        for doc in sample_docs:
            idx.add_document(doc)
        idx.clear()
    idx = SQLiteFullTextIndex(temp_index_dir, index_fields)
    results = idx.text_search("test")
    assert len(results) == 0


def test_schema_mismatch_raises(temp_index_dir, index_fields, sample_docs):
    with SQLiteFullTextIndex(temp_index_dir, index_fields) as idx:
        idx.add_document(sample_docs[0])
    # Try to open with different fields
    with pytest.raises(FTSIndexError):
        SQLiteFullTextIndex(temp_index_dir, ["title", "body"])


def test_context_manager_commits(temp_index_dir, index_fields):
    doc = {"title": "Commit Test", "content": "Check commit on exit"}
    with SQLiteFullTextIndex(temp_index_dir, index_fields) as idx:
        idx.add_document(doc)
    idx = SQLiteFullTextIndex(temp_index_dir, index_fields)
    results = idx.text_search("Commit")
    assert len(results) == 1


def test_add_document_outside_context(temp_index_dir, index_fields):
    idx = SQLiteFullTextIndex(temp_index_dir, index_fields)
    doc = {"title": "Outside", "content": "Added outside context"}
    idx.add_document(doc)
    results = idx.text_search("Outside")
    assert len(results) == 1


def test_search_specific_field(temp_index_dir, index_fields, sample_docs):
    with SQLiteFullTextIndex(temp_index_dir, index_fields) as idx:
        for doc in sample_docs:
            idx.add_document(doc)
    idx = SQLiteFullTextIndex(temp_index_dir, index_fields)
    # Search in a specific field
    results = idx.text_search("title:another")
    assert len(results) == 1
    assert results[0].document["title"] == "Another Doc"
    results = idx.text_search("title:test")
    assert len(results) == 0


class SomeDataClass:
    def __init__(self, title, content, value):
        self.title = title
        self.content = content
        self.value = value


def test_indexFTS(temp_index_dir):
    data = [
        SomeDataClass("Doc 1", "Content for doc 1", 42),
        SomeDataClass("Doc 2", "Content for doc 2", 100),
        SomeDataClass("Doc 3", "Content for doc 3", 7),
    ]
    f = compile(
        f"""| indexFTS[field_list="title,content,value", index_path="{temp_index_dir}"]"""
    )
    results = list(f(data))
    assert len(results) == len(data)

    idx = SQLiteFullTextIndex(temp_index_dir, ["title", "content", "value"])
    search_results = idx.text_search("Content")
    assert len(search_results) == 3
    assert all(isinstance(r, SearchResult) for r in search_results)

    f = compile(
        f"""| indexFTS[field_list="title,content,value", index_path="{temp_index_dir}", yield_doc=True]"""
    )
    results = list(f(data))
    assert len(results) == len(data)
    assert all(isinstance(r, dict) for r in results)


def test_searchFTS(temp_index_dir):
    data = [
        {
            "doc_id": str(uuid.uuid4()),
            "title": "Test Search 1",
            "content": "This is a test document.",
        },
        {
            "doc_id": str(uuid.uuid4()),
            "title": "Test Search 2",
            "content": "Another test document.",
        },
        {
            "doc_id": str(uuid.uuid4()),
            "title": "Python Search",
            "content": "Python is great for testing.",
        },
    ]
    f = compile(
        f"""| indexFTS[field_list="title,content", index_path="{temp_index_dir}"]"""
    )
    list(f(data))  # Index the documents

    # Test searching with yield_doc=True
    f = compile(f"""| searchFTS[index_path="{temp_index_dir}"]""")
    indexed_docs = list(f(["another"]))
    assert len(indexed_docs) == 1
    assert indexed_docs[0].document["title"] == "Test Search 2"


def test_FTSWriter_context_manager(temp_index_dir, index_fields, sample_docs):
    # Use context manager to add documents
    with FTSWriter(temp_index_dir, index_fields) as idx:
        for doc in sample_docs:
            idx.add_document(doc)
        # The index should be open inside the context
        assert idx.idx._conn is not None
    # and closed after it
    assert idx.idx._conn is None
    # Documents should be committed
    idx2 = SQLiteFullTextIndex(temp_index_dir, index_fields)
    results = idx2.text_search("Python")
    assert any("Python" in r.document["title"] for r in results)


def test_FTSWriter_commit_and_rollback(temp_index_dir, index_fields):
    # Test that commit happens on normal exit
    with FTSWriter(temp_index_dir, index_fields) as idx:
        idx.add_document({"title": "CommitDoc", "content": "Should be committed"})

    idx2 = SQLiteFullTextIndex(temp_index_dir, index_fields)
    results = idx2.text_search("CommitDoc")
    assert len(results) == 1  # ✓ Should pass

    # Test that rollback happens if exception is raised
    try:
        with FTSWriter(temp_index_dir, index_fields) as idx:
            idx.add_document(
                {"title": "ExceptionDoc", "content": "Should NOT be committed"}
            )
            raise RuntimeError("Force exit")
    except RuntimeError as e:
        import logging

        logger = logging.getLogger(__name__)
        logger.warning(f"Expected RuntimeError during test rollback verification: {e}")

    idx3 = SQLiteFullTextIndex(temp_index_dir, index_fields)
    results = idx3.text_search("ExceptionDoc")
    assert len(results) == 0  # ✓ Should be rolled back


def test_FTSSearcher_context_manager(temp_index_dir, index_fields, sample_docs):
    # Add docs first
    idx = SQLiteFullTextIndex(temp_index_dir, index_fields)
    for doc in sample_docs:
        idx.add_document(doc)
    # Use FTSSearcher to search
    with FTSSearcher(temp_index_dir) as idx_search:
        results = idx_search.text_search("World")
        assert any("World" in r.document["title"] for r in results)
        # Index should be open inside context
        assert hasattr(idx_search, "idx")
        assert hasattr(idx_search.idx, "conn")
        assert idx_search.idx.conn is not None


def test_FTSWriter_and_FTSSearcher_integration(temp_index_dir, index_fields):
    docs = [
        {"title": "Integration1", "content": "First doc"},
        {"title": "Integration2", "content": "Second doc"},
    ]
    with FTSWriter(temp_index_dir, index_fields) as idx:
        for doc in docs:
            idx.add_document(doc)
    with FTSSearcher(temp_index_dir) as idx_search:
        results = idx_search.text_search("Integration*")
        assert len(results) == 2
        titles = [r.document["title"] for r in results]
        assert "Integration1" in titles
        assert "Integration2" in titles


# Additional tests to increase coverage


def test_create_index_without_fields_raises_error(temp_index_dir):
    """Test that creating a new index without specifying fields raises an error."""
    with pytest.raises(FTSIndexError, match="Fields must be provided"):
        SQLiteFullTextIndex(temp_index_dir, fields=None)


def test_get_document(temp_index_dir, index_fields):
    """Test get_document method."""
    doc_id = str(uuid.uuid4())
    doc = {"doc_id": doc_id, "title": "GetTest", "content": "Content for retrieval"}

    with SQLiteFullTextIndex(temp_index_dir, index_fields) as idx:
        idx.add_document(doc, doc_id)

    idx = SQLiteFullTextIndex(temp_index_dir, index_fields)
    retrieved = idx.get_document(doc_id)
    assert retrieved is not None
    assert retrieved["title"] == "GetTest"
    assert retrieved["content"] == "Content for retrieval"


def test_get_document_not_found(temp_index_dir, index_fields):
    """Test get_document returns None for non-existent document."""
    idx = SQLiteFullTextIndex(temp_index_dir, index_fields)
    result = idx.get_document("nonexistent-id")
    assert result is None


def test_update_document(temp_index_dir, index_fields):
    """Test update_document method."""
    doc_id = str(uuid.uuid4())
    doc = {"doc_id": doc_id, "title": "Original", "content": "Original content"}

    with SQLiteFullTextIndex(temp_index_dir, index_fields) as idx:
        idx.add_document(doc, doc_id)

    idx = SQLiteFullTextIndex(temp_index_dir, index_fields)
    # Update the document
    success = idx.update_document(
        doc_id, {"title": "Updated", "content": "Updated content"}
    )
    assert success is True

    # Verify update
    updated = idx.get_document(doc_id)
    assert updated["title"] == "Updated"
    assert updated["content"] == "Updated content"


def test_update_nonexistent_document(temp_index_dir, index_fields):
    """Test updating a document that doesn't exist returns False."""
    idx = SQLiteFullTextIndex(temp_index_dir, index_fields)
    success = idx.update_document(
        "nonexistent-id", {"title": "Won't work", "content": "Nope"}
    )
    assert success is False


def test_delete_document(temp_index_dir, index_fields):
    """Test delete_document method."""
    doc_id = str(uuid.uuid4())
    doc = {"doc_id": doc_id, "title": "ToDelete", "content": "Will be deleted"}

    with SQLiteFullTextIndex(temp_index_dir, index_fields) as idx:
        idx.add_document(doc, doc_id)

    idx = SQLiteFullTextIndex(temp_index_dir, index_fields)
    # Verify document exists
    assert idx.get_document(doc_id) is not None

    # Delete it
    success = idx.delete_document(doc_id)
    assert success is True

    # Verify it's gone
    assert idx.get_document(doc_id) is None


def test_upsert_document_new(temp_index_dir, index_fields):
    """Test upsert_document with a new document."""
    doc_id = str(uuid.uuid4())
    doc = {"title": "New Upsert", "content": "New content"}

    idx = SQLiteFullTextIndex(temp_index_dir, index_fields)
    result_id = idx.upsert_document(doc, doc_id)
    assert result_id == doc_id

    # Verify it was added
    retrieved = idx.get_document(doc_id)
    assert retrieved is not None
    assert retrieved["title"] == "New Upsert"


def test_upsert_document_existing(temp_index_dir, index_fields):
    """Test upsert_document with an existing document."""
    doc_id = str(uuid.uuid4())
    doc = {"title": "Original Upsert", "content": "Original"}

    with SQLiteFullTextIndex(temp_index_dir, index_fields) as idx:
        idx.add_document(doc, doc_id)

    idx = SQLiteFullTextIndex(temp_index_dir, index_fields)
    # Upsert with new content
    updated_doc = {"title": "Updated Upsert", "content": "Updated"}
    result_id = idx.upsert_document(updated_doc, doc_id)
    assert result_id == doc_id

    # Verify it was updated
    retrieved = idx.get_document(doc_id)
    assert retrieved["title"] == "Updated Upsert"


def test_upsert_document_without_id(temp_index_dir, index_fields):
    """Test upsert_document without providing an ID generates one."""
    doc = {"title": "Auto ID Upsert", "content": "Content"}

    idx = SQLiteFullTextIndex(temp_index_dir, index_fields)
    result_id = idx.upsert_document(doc)
    assert result_id is not None

    # Verify it was added
    retrieved = idx.get_document(result_id)
    assert retrieved is not None


def test_invalid_query_syntax(temp_index_dir, index_fields, sample_docs):
    """Test that invalid query syntax is handled gracefully."""
    with SQLiteFullTextIndex(temp_index_dir, index_fields) as idx:
        for doc in sample_docs:
            idx.add_document(doc)

    idx = SQLiteFullTextIndex(temp_index_dir, index_fields)
    # Use an invalid query (unclosed quote)
    results = idx.text_search('title:"unclosed')
    # Should return empty list instead of raising an error
    assert results == []


def test_FTSWriter_with_overwrite(temp_index_dir, index_fields):
    """Test FTSWriter with overwrite=True."""
    # Create initial data
    with FTSWriter(temp_index_dir, index_fields) as idx:
        idx.add_document({"title": "Initial", "content": "Will be cleared"})

    # Reopen with overwrite
    with FTSWriter(temp_index_dir, index_fields, overwrite=True) as idx:
        idx.add_document({"title": "New Start", "content": "After overwrite"})

    # Verify only new document exists
    idx = SQLiteFullTextIndex(temp_index_dir, index_fields)
    results = idx.text_search("Initial")
    assert len(results) == 0
    results = idx.text_search("New Start")
    assert len(results) == 1


def test_FTSWriter_periodic_commit(temp_index_dir, index_fields):
    """Test FTSWriter with periodic commits."""
    import time

    # Use a very short commit interval
    with FTSWriter(temp_index_dir, index_fields, commit_seconds=0.1) as idx:
        idx.add_document({"title": "Doc1", "content": "First"})
        time.sleep(0.15)  # Wait for commit interval to pass
        idx.add_document({"title": "Doc2", "content": "Second"})

    # Verify both documents were indexed
    idx = SQLiteFullTextIndex(temp_index_dir, index_fields)
    results = idx.text_search("Doc1 OR Doc2")
    assert len(results) == 2


def test_FTSWriter_wrapper_delegation(temp_index_dir, index_fields):
    """Test that WriterWrapper delegates attributes to the index."""
    with FTSWriter(temp_index_dir, index_fields) as idx:
        # Access an attribute that should be delegated
        assert hasattr(idx, "fields")
        assert idx.fields == index_fields


def test_FTSSearcher_periodic_reload(temp_index_dir, index_fields):
    """Test FTSSearcher with periodic reload."""
    import time

    # Create initial index
    with FTSWriter(temp_index_dir, index_fields) as idx:
        idx.add_document({"title": "Initial", "content": "First batch"})

    # Search with short reload interval
    with FTSSearcher(temp_index_dir, reload_seconds=0.1) as searcher:
        results1 = searcher.text_search("Initial")
        assert len(results1) == 1

        # Add more documents outside the searcher
        with FTSWriter(temp_index_dir, index_fields) as idx:
            idx.add_document({"title": "Added Later", "content": "Second batch"})

        time.sleep(0.15)  # Wait for reload interval

        # Search again - should pick up new document after reload
        results2 = searcher.text_search("Added Later")
        assert len(results2) == 1


def test_FTSSearcher_wrapper_delegation(temp_index_dir, index_fields):
    """Test that SearcherWrapper delegates attributes to the index."""
    with FTSWriter(temp_index_dir, index_fields) as idx:
        idx.add_document({"title": "Test", "content": "Content"})

    with FTSSearcher(temp_index_dir) as searcher:
        # Access an attribute that should be delegated
        assert hasattr(searcher, "fields")
        assert set(searcher.fields) == set(index_fields)


def test_indexFTS_continue_on_error(temp_index_dir):
    """Test indexFTS with continue_on_error=True."""

    # Create data with one item that will cause an error during str() conversion
    class BadItem:
        def __init__(self):
            self.title = "Bad"
            self.content = (
                self  # This will cause infinite recursion or error during str()
            )

        def __str__(self):
            raise ValueError("Cannot convert to string")

    data = [
        {"title": "Good1", "content": "Content 1"},
        BadItem(),  # This will fail during str() conversion
        {"title": "Good2", "content": "Content 2"},
    ]

    f = compile(
        f"""| indexFTS[field_list="title,content", index_path="{temp_index_dir}", continue_on_error=True]"""
    )
    results = list(f(data))

    # Only good items are yielded (BadItem was skipped due to error)
    assert len(results) == 2

    # Verify only good documents were indexed (BadItem failed to index)
    idx = SQLiteFullTextIndex(temp_index_dir, ["title", "content"])
    search_results = idx.text_search("Good1 OR Good2")
    assert len(search_results) == 2
    # Bad should not be in index
    bad_results = idx.text_search("Bad")
    assert len(bad_results) == 0


def test_indexFTS_stop_on_error(temp_index_dir):
    """Test indexFTS with continue_on_error=False."""

    class BadItem:
        def __init__(self):
            self.title = "Bad"
            self.content = self

        def __str__(self):
            raise ValueError("Cannot convert to string")

    data = [
        {"title": "Good1", "content": "Content 1"},
        BadItem(),  # This will fail and stop processing
        {"title": "Good2", "content": "Content 2"},
    ]

    f = compile(
        f"""| indexFTS[field_list="title,content", index_path="{temp_index_dir}", continue_on_error=False]"""
    )

    # Should raise an error
    with pytest.raises(ValueError):
        list(f(data))


def test_searchFTS_with_set_as_and_all_results_at_once(temp_index_dir):
    """Test searchFTS with set_as parameter and all_results_at_once=True."""
    # Index some documents
    data = [
        {"title": "Test1", "content": "Python programming"},
        {"title": "Test2", "content": "Python testing"},
    ]
    f = compile(
        f"""| indexFTS[field_list="title,content", index_path="{temp_index_dir}"]"""
    )
    list(f(data))

    # Search with set_as
    queries = [{"query": "Python"}]
    f = compile(
        f"""| searchFTS[index_path="{temp_index_dir}", field="query", set_as="results", all_results_at_once=True]"""
    )
    results = list(f(queries))

    assert len(results) == 1
    assert "results" in results[0]
    assert len(results[0]["results"]) == 2


def test_searchFTS_set_as_without_all_results_at_once_raises_error(temp_index_dir):
    """Test that searchFTS raises error when set_as is used without all_results_at_once."""
    # Index a document
    data = [{"title": "Test", "content": "Content"}]
    f = compile(
        f"""| indexFTS[field_list="title,content", index_path="{temp_index_dir}"]"""
    )
    list(f(data))

    # Try to use set_as without all_results_at_once (with continue_on_error=False to propagate the error)
    queries = [{"query": "Test"}]
    f = compile(
        f"""| searchFTS[index_path="{temp_index_dir}", field="query", set_as="results", all_results_at_once=False, continue_on_error=False]"""
    )

    with pytest.raises(
        ValueError,
        match="set_as only works with this segment if all_results_at_once is True",
    ):
        list(f(queries))


def test_searchFTS_continue_on_error(temp_index_dir):
    """Test searchFTS with continue_on_error=True."""
    # Index some documents
    data = [{"title": "Test", "content": "Content"}]
    f = compile(
        f"""| indexFTS[field_list="title,content", index_path="{temp_index_dir}"]"""
    )
    list(f(data))

    # Search with one invalid query (unclosed quote) and one valid
    queries = ['title:"unclosed', "Test"]
    f = compile(
        f"""| searchFTS[index_path="{temp_index_dir}", continue_on_error=True]"""
    )
    results = list(f(queries))

    # Should get results for the valid query
    assert len(results) > 0


def test_searchFTS_stop_on_error(temp_index_dir):
    """Test searchFTS with continue_on_error=False."""
    # Create an index path that doesn't exist
    nonexistent_path = os.path.join(temp_index_dir, "nonexistent")

    queries = ["Test"]
    f = compile(
        f"""| searchFTS[index_path="{nonexistent_path}", continue_on_error=False]"""
    )

    # Should raise an error
    with pytest.raises(FTSIndexError):
        list(f(queries))


def test_searchFTS_yield_from_results(temp_index_dir):
    """Test searchFTS with all_results_at_once=False and no set_as (yield from results)."""
    # Index some documents
    data = [
        {"title": "Python1", "content": "Python programming"},
        {"title": "Python2", "content": "Python testing"},
    ]
    f = compile(
        f"""| indexFTS[field_list="title,content", index_path="{temp_index_dir}"]"""
    )
    list(f(data))

    # Search with all_results_at_once=False and no set_as - should yield individual results
    f = compile(
        f"""| searchFTS[index_path="{temp_index_dir}", all_results_at_once=False]"""
    )
    results = list(f(["Python"]))

    # Should get individual SearchResult objects, not lists
    assert len(results) == 2
    assert all(isinstance(r, SearchResult) for r in results)


def test_searchFTS_all_results_at_once_without_set_as(temp_index_dir):
    """Test searchFTS with all_results_at_once=True but no set_as (yield list of results)."""
    # Index some documents
    data = [
        {"title": "Test1", "content": "Content 1"},
        {"title": "Test2", "content": "Content 2"},
    ]
    f = compile(
        f"""| indexFTS[field_list="title,content", index_path="{temp_index_dir}"]"""
    )
    list(f(data))

    # Search with all_results_at_once=True but no set_as
    f = compile(
        f"""| searchFTS[index_path="{temp_index_dir}", all_results_at_once=True]"""
    )
    results = list(f(["Test"]))

    # Should get a list containing one list of SearchResults
    assert len(results) == 1
    assert isinstance(results[0], list)
    assert all(isinstance(r, SearchResult) for r in results[0])


def test_indexFTS_handles_flush_events(temp_index_dir):
    """Test that indexFTS commits the index on Flush events."""
    data = [
        {"title": "Doc 1", "content": "Content 1"},
        Flush(),  # Flush event should trigger commit
        {"title": "Doc 2", "content": "Content 2"},
    ]

    f = indexFTS(index_path=temp_index_dir, field_list="title,content")
    results = list(f(data))

    # Should yield only the original items (Flush is consumed)
    assert len(results) == 2
    assert results[0]["title"] == "Doc 1"
    assert results[1]["title"] == "Doc 2"

    # Verify both documents were indexed (commit happened on Flush)
    idx = SQLiteFullTextIndex(temp_index_dir, ["title", "content"])
    search_results = idx.text_search("Content")
    assert len(search_results) == 2


def test_indexFTS_flush_triggers_commit(temp_index_dir):
    """Test that Flush events trigger commit in indexFTS."""
    # Use mock to verify commit is called
    with mock.patch("talkpipe.search.sqlite_fts.FTSWriter") as mock_writer_class:
        mock_writer = mock.Mock()
        mock_writer_class.return_value.__enter__.return_value = mock_writer
        mock_writer.add_document.return_value = "doc_id"

        data = [{"title": "Test", "content": "Content"}, Flush()]
        f = indexFTS(index_path=temp_index_dir, field_list="title,content")
        list(f(data))

        # Verify commit was called on Flush
        assert mock_writer.commit.called


def test_searchFTS_handles_flush_events(temp_index_dir):
    """Test that searchFTS reloads the index on Flush events."""
    # Index some documents first
    data = [
        {"title": "Initial Doc", "content": "Initial content"},
    ]
    f = indexFTS(index_path=temp_index_dir, field_list="title,content")
    list(f(data))

    # Search with a Flush event
    queries = ["Initial", Flush(), "Initial"]
    f = searchFTS(index_path=temp_index_dir)
    results = list(f(queries))

    # Should yield only search results (Flush is consumed)
    assert len(results) == 2  # Two searches, both should return results
    assert all(isinstance(r, SearchResult) for r in results)


def test_searchFTS_flush_triggers_reload(temp_index_dir):
    """Test that Flush events trigger reload in searchFTS."""
    # Index a document
    data = [{"title": "Test", "content": "Content"}]
    f = indexFTS(index_path=temp_index_dir, field_list="title,content")
    list(f(data))

    # Use mock to verify reload is called
    with mock.patch("talkpipe.search.sqlite_fts.FTSSearcher") as mock_searcher_class:
        mock_searcher = mock.Mock()
        mock_searcher.text_search.return_value = [
            SearchResult(doc_id="1", score=1.0, document={"title": "Test"})
        ]
        mock_searcher_class.return_value.__enter__.return_value = mock_searcher

        queries = ["Test", Flush()]
        f = searchFTS(index_path=temp_index_dir)
        list(f(queries))

        # Verify reload was called on Flush
        assert mock_searcher.reload.called


def test_indexFTS_flush_integration_with_search(temp_index_dir):
    """Test that indexFTS Flush events make documents searchable immediately."""
    # Index documents with Flush in the middle
    data = [
        {"title": "Before Flush", "content": "First document"},
        Flush(),  # This should commit, making the document searchable
        {"title": "After Flush", "content": "Second document"},
    ]

    f = indexFTS(index_path=temp_index_dir, field_list="title,content")
    list(f(data))

    # Search - both documents should be found (Flush committed the first one)
    idx = SQLiteFullTextIndex(temp_index_dir, ["title", "content"])
    results1 = idx.text_search("Before Flush")
    results2 = idx.text_search("After Flush")

    assert len(results1) == 1
    assert len(results2) == 1


def test_indexFTS_flush_makes_documents_searchable_immediately(temp_index_dir):
    """Test that without Flush, documents aren't searchable until context manager exits."""

    # Create a generator that we can control
    def document_generator():
        yield {"title": "FlushCommitted", "content": "UniqueContentXYZ123"}
        yield Flush()  # Commit here
        yield {"title": "NotYetCommitted", "content": "UniqueContentABC456"}
        # Don't yield anything else - we'll check before context manager exits

    f = indexFTS(index_path=temp_index_dir, field_list="title,content")

    # Process items one at a time to control when we check
    gen = f(document_generator())

    # Get the first item (FlushCommitted)
    first_result = next(gen)
    assert first_result["title"] == "FlushCommitted"

    # Get the Flush (consumed, not yielded)
    result2 = next(gen)
    assert result2["title"] == "NotYetCommitted"

    # At this point, "FlushCommitted" should be searchable (Flush committed it)
    # but "NotYetCommitted" should NOT be searchable yet (it's in the writer buffer)
    idx1 = SQLiteFullTextIndex(temp_index_dir, ["title", "content"])
    committed_results = idx1.text_search("UniqueContentXYZ123")
    uncommitted_results = idx1.text_search("UniqueContentABC456")

    # The committed doc should be searchable after Flush
    assert len(committed_results) == 1, (
        "Document should be searchable immediately after Flush commit"
    )
    assert committed_results[0].document["title"] == "FlushCommitted"

    # The uncommitted doc should NOT be searchable yet (it's still in the writer buffer)
    assert len(uncommitted_results) == 0, (
        "Document should NOT be searchable before context manager exits (no Flush)"
    )

    # Finish the generator to commit everything (exhausting it commits on
    # context exit; any error from the remaining items is irrelevant here)
    with contextlib.suppress(Exception):
        list(gen)

    # Now both should be searchable after context manager exits
    idx2 = SQLiteFullTextIndex(temp_index_dir, ["title", "content"])
    final_committed = idx2.text_search("UniqueContentXYZ123")
    final_uncommitted = idx2.text_search("UniqueContentABC456")

    assert len(final_committed) == 1
    assert len(final_uncommitted) == 1


def test_indexFTS_flush_commit_visibility(temp_index_dir):
    """Test that Flush events make documents visible to separate searcher instances."""

    # Test mid-stream commit with Flush
    def controlled_indexing():
        yield {"title": "BeforeFlush", "content": "UniqueSearchTermDEF789"}
        yield Flush()  # This commits
        yield {"title": "AfterFlush", "content": "UniqueSearchTermGHI012"}

    f = indexFTS(index_path=temp_index_dir, field_list="title,content")
    gen = f(controlled_indexing())

    # Process first document
    result1 = next(gen)
    assert result1["title"] == "BeforeFlush"

    # Process Flush (consumed)
    result2 = next(gen)
    assert result2["title"] == "AfterFlush"

    # Now check with a separate searcher instance
    # "BeforeFlush" should be searchable (committed by Flush)
    # "AfterFlush" should NOT be searchable yet (in writer buffer, not committed)
    searcher = SQLiteFullTextIndex(temp_index_dir, ["title", "content"])
    before_results = searcher.text_search("UniqueSearchTermDEF789")
    after_results = searcher.text_search("UniqueSearchTermGHI012")

    # The document committed by Flush should be searchable
    assert len(before_results) == 1, "Document should be searchable after Flush commit"
    assert before_results[0].document["title"] == "BeforeFlush"

    # The document after Flush should NOT be searchable yet (not committed)
    assert len(after_results) == 0, (
        "Document should NOT be searchable before context manager exits (no Flush)"
    )

    # Finish the generator to commit everything
    with contextlib.suppress(BaseException):
        list(gen)

    # Now both should be searchable
    final_searcher = SQLiteFullTextIndex(temp_index_dir, ["title", "content"])
    final_before = final_searcher.text_search("UniqueSearchTermDEF789")
    final_after = final_searcher.text_search("UniqueSearchTermGHI012")

    assert len(final_before) == 1
    assert len(final_after) == 1


def test_indexFTS_frequent_commits_index_is_searchable(temp_index_dir):
    """An index built with commit-per-document must remain fully searchable."""
    items = [{"title": f"Doc {i}", "content": f"unique{i} shared"} for i in range(30)]
    seg = indexFTS(
        index_path=temp_index_dir,
        field_list="title:title,content:content",
        commit_seconds=0,
    )
    results = list(seg(items))
    assert len(results) == 30

    searcher = SQLiteFullTextIndex(temp_index_dir, ["title", "content"])
    assert len(searcher.text_search("unique7")) == 1
    assert len(searcher.text_search("shared", limit=50)) == 30


def test_indexFTS_frequent_commits_preserve_upserts(temp_index_dir):
    """Items carrying doc_id must still replace earlier versions under
    frequent commits."""
    items = [
        {"doc_id": f"doc-{i}", "title": f"Doc {i}", "content": "original"}
        for i in range(5)
    ] + [
        {"doc_id": f"doc-{i}", "title": f"Doc {i}", "content": "replaced"}
        for i in range(5)
    ]
    seg = indexFTS(
        index_path=temp_index_dir,
        field_list="doc_id:doc_id,title:title,content:content",
        commit_seconds=0,
    )
    results = list(seg(items))
    assert len(results) == 10

    searcher = SQLiteFullTextIndex(temp_index_dir, ["doc_id", "title", "content"])
    assert len(searcher.text_search("replaced", limit=50)) == 5
    assert len(searcher.text_search("original", limit=50)) == 0


def test_a_whoosh_index_directory_is_refused_with_advice(tmp_path):
    with pytest.raises(FTSIndexError, match="index the documents"):
        SQLiteFullTextIndex(str(tmp_path), ["content"])


def test_opening_a_missing_index_without_fields_creates_nothing(tmp_path):
    path = tmp_path / "none.db"
    with pytest.raises(FTSIndexError, match="Fields must be provided"):
        SQLiteFullTextIndex(str(path))
    assert not path.exists()


def test_a_file_that_is_not_an_index_is_refused(tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("just text")
    with pytest.raises(FTSIndexError, match="not an FTS index"):
        SQLiteFullTextIndex(str(path), ["content"])


def test_reserved_field_names_are_refused(tmp_path):
    with pytest.raises(FTSIndexError, match="reserved"):
        SQLiteFullTextIndex(str(tmp_path / "i.db"), ["rank"])


def test_field_names_needing_quotes_work(tmp_path):
    fields = ['the "title"', "body text"]
    with SQLiteFullTextIndex(str(tmp_path / "i.db"), fields) as idx:
        idx.add_document({'the "title"': "Quoted", "body text": "spaces ok"}, "1")
        assert idx.get_document("1") == {
            'the "title"': "Quoted",
            "body text": "spaces ok",
        }
        assert [r.doc_id for r in idx.text_search("spaces")] == ["1"]


@pytest.mark.parametrize(
    "query", ["what's a test?", '"unclosed phrase', "hello (world", "nosuch:test"]
)
def test_text_that_is_not_query_syntax_is_searched_word_by_word(temp_index_dir, query):
    with SQLiteFullTextIndex(temp_index_dir, ["content"]) as idx:
        idx.add_document(
            {"content": "what's a test? hello world, unclosed phrase nosuch"}, "1"
        )
        assert [r.doc_id for r in idx.text_search(query)] == ["1"]


def test_query_syntax_operators(temp_index_dir, index_fields, sample_docs):
    with SQLiteFullTextIndex(temp_index_dir, index_fields) as idx:
        for doc in sample_docs:
            idx.add_document(doc, doc["doc_id"])
        titles = lambda q: sorted(r.document["title"] for r in idx.text_search(q))  # noqa: E731
        assert titles("hello OR python") == ["Hello World", "Python"]
        assert titles('"test document"') == ["Hello World"]
        assert titles("test*") == ["Hello World", "Python"]
        assert titles("python NOT great") == []
        assert titles("content:here") == ["Another Doc"]


def test_scores_rank_better_matches_higher(temp_index_dir):
    with SQLiteFullTextIndex(temp_index_dir, ["content"]) as idx:
        idx.add_document({"content": "apple"}, "once")
        idx.add_document({"content": "apple apple apple pear"}, "thrice")
        idx.add_document({"content": "pear"}, "none")
        results = idx.text_search("apple")
    assert [r.doc_id for r in results] == ["thrice", "once"]
    assert results[0].score > results[1].score > 0


def test_a_second_connection_sees_commits_without_reloading(temp_index_dir):
    writer = SQLiteFullTextIndex(temp_index_dir, ["content"], autocommit=False)
    reader = SQLiteFullTextIndex(temp_index_dir)
    writer.add_document({"content": "fresh"}, "1")
    assert reader.text_search("fresh") == []
    writer.commit()
    assert [r.doc_id for r in reader.text_search("fresh")] == ["1"]
    writer.close()
    reader.close()


def test_writer_rolls_back_uncommitted_changes_on_error(temp_index_dir):
    with FTSWriter(temp_index_dir, ["content"]) as w:
        w.add_document({"content": "kept"}, "1")

    def write_then_fail():
        with FTSWriter(temp_index_dir, ["content"]) as w:
            w.add_document({"content": "dropped"}, "2")
            raise RuntimeError("stop")

    with pytest.raises(RuntimeError):
        write_then_fail()
    with SQLiteFullTextIndex(temp_index_dir) as idx:
        assert idx.get_document("1") == {"content": "kept"}
        assert idx.get_document("2") is None
