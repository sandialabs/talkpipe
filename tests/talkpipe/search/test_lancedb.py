import os
import tempfile
import time
from unittest import mock

import pytest

from talkpipe.pipe.metadata import Flush
from talkpipe.search.lancedb import LanceDBDocumentStore, add_to_lancedb, search_lancedb


@pytest.fixture
def temp_db_path():
    with tempfile.TemporaryDirectory() as temp_dir:
        yield os.path.join(temp_dir, "test_db")


@pytest.fixture
def sample_items():
    return [
        {"vector": [1.0, 2.0, 3.0], "text": "first item"},
        {"vector": [4.0, 5.0, 6.0], "text": "second item"},
    ]


@pytest.fixture
def sample_items_direction_relevant():
    return [
        {"vector": [1.0, 0.0], "text": "first item"},
        {"vector": [1.0, 0.5], "text": "second item"},
        {"vector": [0.0, 1.0], "text": "third item"},
    ]


@pytest.fixture
def sample_search_results():
    from talkpipe.search.abstract import SearchResult

    return [
        SearchResult(score=0.9, doc_id="doc1", document={"text": "similar item"}),
        SearchResult(
            score=0.8, doc_id="doc2", document={"text": "another similar item"}
        ),
    ]


class TestSearchLanceDB:
    def test_search_lancedb_missing_path_raises_error(self, sample_items):
        seg = search_lancedb(path=None, table_name="test_table")
        with pytest.raises(
            ValueError, match="Both 'path' and 'table' parameters must be provided"
        ):
            list(seg(sample_items))

    def test_search_lancedb_missing_table_raises_error(
        self, sample_items, temp_db_path
    ):
        seg = search_lancedb(path=temp_db_path, table_name=None)
        with pytest.raises(
            ValueError, match="Both 'path' and 'table' parameters must be provided"
        ):
            list(seg(sample_items))

    def test_search_lancedb_missing_both_raises_error(self, sample_items):
        seg = search_lancedb(path=None, table_name=None)
        with pytest.raises(
            ValueError, match="Both 'path' and 'table' parameters must be provided"
        ):
            list(seg(sample_items))

    @mock.patch("talkpipe.search.lancedb.LanceDBDocumentStore")
    @mock.patch("talkpipe.search.lancedb.extract_property")
    def test_search_lancedb_with_field(
        self,
        mock_extract_property,
        mock_doc_store_class,
        sample_items,
        sample_search_results,
        temp_db_path,
    ):
        mock_doc_store = mock.Mock()
        mock_doc_store_class.return_value = mock_doc_store
        mock_doc_store.vector_search.return_value = sample_search_results
        mock_extract_property.return_value = [1.0, 2.0, 3.0]

        items_to_search = [sample_items[0]]  # Item with vector field
        seg = search_lancedb(
            path=temp_db_path, table_name="test_table", field="vector", limit=5
        )
        results = list(seg(items_to_search))

        mock_doc_store_class.assert_called_once_with(
            temp_db_path, "test_table", None, 10
        )
        mock_extract_property.assert_called_once_with(sample_items[0], "vector")
        mock_doc_store.vector_search.assert_called_once_with([1.0, 2.0, 3.0], 5)

        assert len(results) == 2
        assert results == sample_search_results

    @mock.patch("talkpipe.search.lancedb.LanceDBDocumentStore")
    def test_search_lancedb_without_field(
        self, mock_doc_store_class, sample_search_results, temp_db_path
    ):
        mock_doc_store = mock.Mock()
        mock_doc_store_class.return_value = mock_doc_store
        mock_doc_store.vector_search.return_value = sample_search_results

        # Test with a raw vector (not from dict field)
        items_to_search = [[7.0, 8.0, 9.0]]
        seg = search_lancedb(path=temp_db_path, table_name="test_table", limit=3)
        results = list(seg(items_to_search))

        mock_doc_store_class.assert_called_once_with(
            temp_db_path, "test_table", None, 10
        )
        mock_doc_store.vector_search.assert_called_once_with([7.0, 8.0, 9.0], 3)

        assert len(results) == 2

    @mock.patch("talkpipe.search.lancedb.LanceDBDocumentStore")
    @mock.patch("talkpipe.search.lancedb.extract_property")
    def test_search_lancedb_all_results_at_once(
        self,
        mock_extract_property,
        mock_doc_store_class,
        sample_items,
        sample_search_results,
        temp_db_path,
    ):
        mock_doc_store = mock.Mock()
        mock_doc_store_class.return_value = mock_doc_store
        mock_doc_store.vector_search.return_value = sample_search_results
        mock_extract_property.return_value = [1.0, 2.0, 3.0]

        items_to_search = [sample_items[0]]
        seg = search_lancedb(
            path=temp_db_path,
            table_name="test_table",
            field="vector",
            all_results_at_once=True,
        )
        results = list(seg(items_to_search))

        # With all_results_at_once=True and no set_as, should yield the list of search results
        assert len(results) == 1
        assert results[0] == sample_search_results

    @mock.patch("talkpipe.search.lancedb.LanceDBDocumentStore")
    @mock.patch("talkpipe.search.lancedb.extract_property")
    def test_search_lancedb_set_as(
        self,
        mock_extract_property,
        mock_doc_store_class,
        sample_items,
        sample_search_results,
        temp_db_path,
    ):
        mock_doc_store = mock.Mock()
        mock_doc_store_class.return_value = mock_doc_store
        mock_doc_store.vector_search.return_value = sample_search_results
        mock_extract_property.return_value = [1.0, 2.0, 3.0]

        items_to_search = [
            sample_items[0].copy()
        ]  # Make a copy to avoid modifying fixture
        seg = search_lancedb(
            path=temp_db_path,
            table_name="test_table",
            field="vector",
            set_as="search_results",
            all_results_at_once=True,
        )
        results = list(seg(items_to_search))

        assert "search_results" in items_to_search[0]
        assert items_to_search[0]["search_results"] == sample_search_results
        assert (
            len(results) == 1
        )  # Only yields the original item with search_results attached

    @mock.patch("talkpipe.search.lancedb.LanceDBDocumentStore")
    @mock.patch("talkpipe.search.lancedb.extract_property")
    def test_search_lancedb_multiple_items(
        self,
        mock_extract_property,
        mock_doc_store_class,
        sample_items,
        sample_search_results,
        temp_db_path,
    ):
        mock_doc_store = mock.Mock()
        mock_doc_store_class.return_value = mock_doc_store
        mock_doc_store.vector_search.return_value = sample_search_results
        mock_extract_property.side_effect = [[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]]

        items_to_search = sample_items[:2]  # Two items with vector fields
        seg = search_lancedb(path=temp_db_path, table_name="test_table", field="vector")
        results = list(seg(items_to_search))

        assert mock_doc_store.vector_search.call_count == 2
        assert len(results) == 4  # 2 results per item * 2 items

    @mock.patch("talkpipe.search.lancedb.LanceDBDocumentStore")
    def test_search_lancedb_default_limit(
        self, mock_doc_store_class, sample_search_results, temp_db_path
    ):
        mock_doc_store = mock.Mock()
        mock_doc_store_class.return_value = mock_doc_store
        mock_doc_store.vector_search.return_value = sample_search_results

        # Test with a raw vector to verify default limit
        items_to_search = [[7.0, 8.0, 9.0]]
        seg = search_lancedb(path=temp_db_path, table_name="test_table")
        list(seg(items_to_search))

        mock_doc_store.vector_search.assert_called_once_with(
            [7.0, 8.0, 9.0], 10
        )  # Default limit


class TestAddToLanceDB:
    def test_add_to_lancedb_missing_path_raises_error(self, sample_items):
        seg = add_to_lancedb(path=None, table_name="test_table")
        with pytest.raises(
            ValueError, match="Both 'path' and 'table' parameters must be provided"
        ):
            list(seg(sample_items))

    def test_add_to_lancedb_missing_table_raises_error(
        self, sample_items, temp_db_path
    ):
        seg = add_to_lancedb(path=temp_db_path, table_name=None)
        with pytest.raises(
            ValueError, match="Both 'path' and 'table' parameters must be provided"
        ):
            list(seg(sample_items))

    def test_add_to_lancedb_missing_both_raises_error(self, sample_items):
        seg = add_to_lancedb(path=None, table_name=None)
        with pytest.raises(
            ValueError, match="Both 'path' and 'table' parameters must be provided"
        ):
            list(seg(sample_items))

    @mock.patch("talkpipe.search.lancedb.LanceDBDocumentStore")
    @mock.patch("talkpipe.search.lancedb.extract_property")
    def test_add_to_lancedb_with_vector_field(
        self, mock_extract_property, mock_doc_store_class, sample_items, temp_db_path
    ):
        mock_doc_store = mock.Mock()
        mock_doc_store._get_table.return_value = [mock.Mock()]
        mock_doc_store_class.return_value = mock_doc_store
        mock_extract_property.return_value = [1.0, 2.0, 3.0]

        items_to_add = [sample_items[0]]  # Item with vector field
        seg = add_to_lancedb(
            path=temp_db_path, table_name="test_table", vector_field="vector"
        )
        results = list(seg(items_to_add))

        mock_doc_store_class.assert_called_once_with(temp_db_path, "test_table", None)
        mock_extract_property.assert_called_once_with(
            sample_items[0], "vector", fail_on_missing=True
        )
        mock_doc_store.add_vectors.assert_called_once()

        assert len(results) == 1
        assert results[0]["_doc_id"] is not None

    @mock.patch("talkpipe.search.lancedb.LanceDBDocumentStore")
    @mock.patch("talkpipe.search.lancedb.extract_property")
    def test_add_to_lancedb_with_overwrite(
        self, mock_extract_property, mock_doc_store_class, sample_items, temp_db_path
    ):
        mock_doc_store = mock.Mock()
        mock_doc_store._get_table.return_value = [mock.Mock()]
        mock_doc_store_class.return_value = mock_doc_store
        mock_doc_store.add_vector.return_value = "added_doc_id"
        mock_extract_property.return_value = [1.0, 2.0, 3.0]

        # Mock the database for overwrite functionality
        mock_db = mock.Mock()
        mock_doc_store._get_db.return_value = mock_db

        items_to_add = [sample_items[0]]
        seg = add_to_lancedb(
            path=temp_db_path,
            table_name="test_table",
            vector_field="vector",
            overwrite=True,
        )
        list(seg(items_to_add))

        # Verify that drop_table was called for overwrite
        mock_db.drop_table.assert_called_once_with("test_table")

    @mock.patch("talkpipe.search.lancedb.LanceDBDocumentStore")
    def test_add_to_lancedb_skips_zero_vectors(
        self, mock_doc_store_class, temp_db_path
    ):
        mock_doc_store = mock.Mock()
        mock_doc_store_class.return_value = mock_doc_store

        items = [
            {
                "vector": [0.0, 0.0, 0.0],
                "text": "all-unknown-token content (e.g. base64)",
            },
            {"vector": [1.0, 2.0, 3.0], "text": "real content"},
        ]
        seg = add_to_lancedb(
            path=temp_db_path, table_name="test_table", vector_field="vector"
        )
        results = list(seg(items))

        # Both items pass through the pipeline, but only the nonzero vector is indexed
        assert len(results) == 2
        assert "_doc_id" not in results[0]
        assert results[1]["_doc_id"] is not None

        added_rows = [
            row
            for call in mock_doc_store.add_vectors.call_args_list
            for row in call.args[0]
        ]
        assert len(added_rows) == 1
        assert added_rows[0][0] == [1.0, 2.0, 3.0]

    @mock.patch("talkpipe.search.lancedb.LanceDBDocumentStore")
    def test_add_to_lancedb_keeps_zero_vectors_when_disabled(
        self, mock_doc_store_class, temp_db_path
    ):
        mock_doc_store = mock.Mock()
        mock_doc_store_class.return_value = mock_doc_store

        items = [{"vector": [0.0, 0.0, 0.0], "text": "zero vector"}]
        seg = add_to_lancedb(
            path=temp_db_path,
            table_name="test_table",
            vector_field="vector",
            skip_zero_vectors=False,
        )
        results = list(seg(items))

        assert len(results) == 1
        assert results[0]["_doc_id"] is not None
        added_rows = [
            row
            for call in mock_doc_store.add_vectors.call_args_list
            for row in call.args[0]
        ]
        assert len(added_rows) == 1

    @mock.patch("talkpipe.search.lancedb.LanceDBDocumentStore")
    @mock.patch("talkpipe.search.lancedb.extract_property")
    def test_add_to_lancedb_yields_original_items(
        self, mock_extract_property, mock_doc_store_class, sample_items, temp_db_path
    ):
        mock_doc_store = mock.Mock()
        mock_doc_store._get_table.return_value = [mock.Mock()]
        mock_doc_store_class.return_value = mock_doc_store
        mock_extract_property.side_effect = [[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]]

        items_to_add = sample_items
        seg = add_to_lancedb(
            path=temp_db_path, table_name="test_table", vector_field="vector"
        )
        results = list(seg(items_to_add))

        # Function should yield back the original items with _doc_id added
        assert len(results) == 2
        assert results[0]["_doc_id"] is not None
        assert results[1]["_doc_id"] is not None

    @mock.patch("talkpipe.search.lancedb.AdaptiveBuffer")
    @mock.patch("talkpipe.search.lancedb.LanceDBDocumentStore")
    @mock.patch("talkpipe.search.lancedb.extract_property")
    def test_add_to_lancedb_uses_adaptive_buffer(
        self,
        mock_extract_property,
        mock_doc_store_class,
        mock_adaptive_buffer,
        sample_items,
        temp_db_path,
    ):
        mock_doc_store = mock.Mock()
        mock_doc_store._get_table.return_value = [mock.Mock()]
        mock_doc_store_class.return_value = mock_doc_store
        mock_extract_property.return_value = [1.0, 2.0, 3.0]

        class FakeBuffer:
            def __init__(self):
                self.items = []

            def append(self, item):
                self.items.append(item)
                return

            def flush(self):
                if not self.items:
                    return None
                items = self.items
                self.items = []
                return items

        buffer_instance = FakeBuffer()
        mock_adaptive_buffer.return_value = buffer_instance

        items_to_add = [sample_items[0]]
        seg = add_to_lancedb(
            path=temp_db_path,
            table_name="test_table",
            vector_field="vector",
            batch_size=5,
        )
        list(seg(items_to_add))

        mock_adaptive_buffer.assert_called_once_with(max_size=5)
        mock_doc_store.add_vectors.assert_called_once()
        added_batch = mock_doc_store.add_vectors.call_args[0][0]
        assert len(added_batch) == 1

    @mock.patch("talkpipe.search.lancedb.LanceDBDocumentStore")
    @mock.patch("talkpipe.search.lancedb.extract_property")
    @mock.patch("talkpipe.search.lancedb.AdaptiveBuffer")
    def test_add_to_lancedb_handles_flush_events(
        self,
        mock_adaptive_buffer,
        mock_extract_property,
        mock_doc_store_class,
        sample_items,
        temp_db_path,
    ):
        """Test that add_to_lancedb flushes buffer and optimizes on Flush events."""
        mock_doc_store = mock.Mock()
        mock_table = mock.Mock()
        mock_doc_store._get_table.return_value = [mock_table]
        mock_doc_store_class.return_value = mock_doc_store
        mock_extract_property.return_value = [1.0, 2.0, 3.0]

        # Create a fake buffer that tracks flush calls
        class FakeBuffer:
            def __init__(self):
                self.items = []

            def append(self, item):
                self.items.append(item)
                return  # Never auto-flush, only manual flush

            def flush(self):
                if not self.items:
                    return None
                items = self.items
                self.items = []
                return items

        buffer_instance = FakeBuffer()
        mock_adaptive_buffer.return_value = buffer_instance

        # Add items with a Flush event in the middle
        items_with_flush = [sample_items[0], Flush(), sample_items[1]]
        seg = add_to_lancedb(
            path=temp_db_path,
            table_name="test_table",
            vector_field="vector",
            batch_size=5,
            optimize_on_batch=False,
        )
        results = list(seg(items_with_flush))

        # Should yield only the original items (Flush is consumed)
        assert len(results) == 2
        assert results[0]["_doc_id"] is not None
        assert results[1]["_doc_id"] is not None

        # Should have called add_vectors twice: once for first item, once for flush, once for second item
        # Actually, let me reconsider: the first item goes into buffer, flush causes buffer.flush() which adds it,
        # then second item goes into buffer, and at the end buffer.flush() is called again
        assert mock_doc_store.add_vectors.call_count >= 2

        # Should have optimized once (on flush, since optimize_on_batch=False)
        assert mock_doc_store.optimize.call_count >= 1

    @mock.patch("talkpipe.search.lancedb.LanceDBDocumentStore")
    @mock.patch("talkpipe.search.lancedb.extract_property")
    @mock.patch("talkpipe.search.lancedb.AdaptiveBuffer")
    def test_add_to_lancedb_flush_with_optimize_on_batch(
        self,
        mock_adaptive_buffer,
        mock_extract_property,
        mock_doc_store_class,
        sample_items,
        temp_db_path,
    ):
        """Test that add_to_lancedb optimizes on flush even when optimize_on_batch is True."""
        mock_doc_store = mock.Mock()
        mock_table = mock.Mock()
        mock_doc_store._get_table.return_value = [mock_table]
        mock_doc_store_class.return_value = mock_doc_store
        mock_extract_property.return_value = [1.0, 2.0, 3.0]

        class FakeBuffer:
            def __init__(self):
                self.items = []

            def append(self, item):
                self.items.append(item)
                return

            def flush(self):
                if not self.items:
                    return None
                items = self.items
                self.items = []
                return items

        buffer_instance = FakeBuffer()
        mock_adaptive_buffer.return_value = buffer_instance

        items_with_flush = [sample_items[0], Flush()]
        seg = add_to_lancedb(
            path=temp_db_path,
            table_name="test_table",
            vector_field="vector",
            batch_size=5,
            optimize_on_batch=True,
        )
        results = list(seg(items_with_flush))

        # Should yield only the original item (Flush is consumed)
        assert len(results) == 1

        # Should have called add_vectors once (for the item that was flushed)
        assert mock_doc_store.add_vectors.call_count == 1

        # Should have optimized once (on flush, since vectors were added)
        assert mock_doc_store.optimize.call_count == 1


def test_add_and_search_integration(temp_db_path, sample_items_direction_relevant):
    add_segment = add_to_lancedb(
        path=temp_db_path,
        table_name="test_table",
        vector_field="vector",
        overwrite=True,
    )
    list(add_segment(sample_items_direction_relevant))
    search_segment = search_lancedb(
        path=temp_db_path, table_name="test_table", field="vector", limit=2
    )
    results = list(search_segment([{"vector": [1.0, 0.0], "text": "query item"}]))
    assert len(results) == 2  # Should return 2 SearchResult objects
    assert results[0].document["text"] == "first item"
    assert results[1].document["text"] == "second item"

    results = list(search_segment([{"vector": [0.0, 1.0], "text": "query item"}]))
    assert len(results) == 2  # Should return 2 SearchResult objects
    assert results[0].document["text"] == "third item"
    assert results[1].document["text"] == "second item"


def test_vector_search_score_is_cosine_similarity(temp_db_path):
    """The score is the cosine similarity, not clipped and independent of norm.

    LanceDB's default squared-L2 metric made ``1 - distance`` negative for most
    hits, which the old code clipped to 0.0.
    """
    store = LanceDBDocumentStore(temp_db_path, "test_table")
    store.add_vectors(
        [
            ([1.0, 0.0], {"text": "same direction, unit"}, "unit"),
            ([3.0, 0.0], {"text": "same direction, unnormalized"}, "long"),
            ([1.0, 1.0], {"text": "45 degrees"}, "diag"),
            ([1.0, 3.0], {"text": "cos 0.316, clipped to 0 before"}, "far"),
            ([0.0, 1.0], {"text": "orthogonal"}, "orth"),
            ([-1.0, 0.0], {"text": "opposite"}, "opp"),
        ]
    )

    results = store.vector_search([1.0, 0.0], limit=6)
    scores = {r.doc_id: r.score for r in results}

    assert scores["unit"] == pytest.approx(1.0)
    assert scores["long"] == pytest.approx(1.0)  # norm does not matter
    assert scores["diag"] == pytest.approx(0.7071, abs=1e-3)
    assert scores["far"] == pytest.approx(0.3162, abs=1e-3)  # not clipped to 0
    assert scores["orth"] == pytest.approx(0.0, abs=1e-6)
    assert scores["opp"] == pytest.approx(-1.0)
    assert {r.doc_id for r in results[:2]} == {"unit", "long"}
    assert [r.doc_id for r in results[2:]] == ["diag", "far", "orth", "opp"]


def test_upsert_integration(temp_db_path):
    """Test that addToLanceDB can update existing documents by default (upsert behavior)."""
    # Add initial documents
    initial_items = [
        {"vector": [1.0, 0.0, 0.0], "text": "first version", "doc_id": "doc1"},
        {"vector": [0.0, 1.0, 0.0], "text": "second item", "doc_id": "doc2"},
    ]
    add_segment = add_to_lancedb(
        path=temp_db_path,
        table_name="test_table",
        vector_field="vector",
        doc_id_field="doc_id",
        overwrite=True,
    )
    list(add_segment(initial_items))

    # Update first document with same doc_id but different content/vector
    updated_items = [
        {"vector": [0.5, 0.5, 0.0], "text": "updated version", "doc_id": "doc1"}
    ]
    add_segment_update = add_to_lancedb(
        path=temp_db_path,
        table_name="test_table",
        vector_field="vector",
        doc_id_field="doc_id",
    )
    list(add_segment_update(updated_items))

    # Search to verify the update
    search_segment = search_lancedb(
        path=temp_db_path, table_name="test_table", field="vector", limit=10
    )
    results = list(search_segment([{"vector": [0.5, 0.5, 0.0]}]))

    # Should find the updated document as top result
    assert len(results) >= 1
    # The document with doc_id "doc1" should now have "updated version" text
    doc1_results = [r for r in results if r.doc_id == "doc1"]
    assert len(doc1_results) == 1
    assert doc1_results[0].document["text"] == "updated version"

    # Verify there are only 2 documents total (not 3 - no duplicates)
    store = LanceDBDocumentStore(temp_db_path, "test_table")
    assert store.count() == 2


def test_read_consistency_interval(temp_db_path):
    """Test that documents cannot be retrieved before read_consistency_interval passes.

    This test demonstrates that when using a read_consistency_interval, a connection
    that has cached table metadata will not see new writes from other connections
    until the interval has passed.
    """
    # Create a short read_consistency_interval for testing
    read_interval = 2  # 2 seconds

    # Create first document store and add initial data to establish the table
    # This will cache the table metadata
    reader_store = LanceDBDocumentStore(
        path=temp_db_path,
        table_name="consistency_test",
        vector_dim=3,
        read_consistency_interval=read_interval,
    )

    # Add initial document to create the table
    initial_vector = [0.0, 0.0, 0.0]
    initial_document = {"text": "initial document", "category": "initial"}
    initial_doc_id = reader_store.add_vector(initial_vector, initial_document)

    # Verify initial document is readable
    assert reader_store.get_document(initial_doc_id) is not None

    # Force table to be opened and cached by performing a count operation
    initial_count = reader_store.count()
    assert initial_count == 1

    # Now create a WRITER connection (separate connection) and add a new document
    writer_store = LanceDBDocumentStore(
        path=temp_db_path,
        table_name="consistency_test",
        vector_dim=3,
        read_consistency_interval=read_interval,
    )

    test_vector = [1.0, 2.0, 3.0]
    test_document = {"text": "new document", "category": "test"}
    new_doc_id = writer_store.add_vector(test_vector, test_document)

    # The reader connection should still see only 1 document (cached metadata)
    # because the read_consistency_interval hasn't passed
    count_before_wait = reader_store.count()
    assert count_before_wait == 1, (
        f"Reader should not see new document before interval passes, but saw {count_before_wait} documents"
    )

    # Wait for the read_consistency_interval to pass
    time.sleep(read_interval + 0.5)  # Add 0.5s buffer to ensure interval has passed

    # Now the reader should see the new document after the interval
    count_after_wait = reader_store.count()
    assert count_after_wait == 2, (
        f"Reader should see new document after interval passes, but saw {count_after_wait} documents"
    )

    # Verify we can now retrieve the new document
    retrieved_doc = reader_store.get_document(new_doc_id)
    assert retrieved_doc is not None, (
        "New document should be retrievable after consistency interval passes"
    )
    assert retrieved_doc["text"] == "new document"
    assert retrieved_doc["category"] == "test"


def test_add_vectors_batch_operation(temp_db_path):
    """Test the add_vectors method for batch operations."""
    store = LanceDBDocumentStore(temp_db_path, "test_table")

    # Prepare batch data
    documents = [
        ([1.0, 2.0, 3.0], {"text": "first doc", "category": "A"}, "doc1"),
        ([4.0, 5.0, 6.0], {"text": "second doc", "category": "B"}, "doc2"),
        (
            [7.0, 8.0, 9.0],
            {"text": "third doc", "category": "C"},
            None,
        ),  # No doc_id provided
    ]

    # Add vectors in batch
    doc_ids = store.add_vectors(documents)

    # Verify return values
    assert len(doc_ids) == 3
    assert doc_ids[0] == "doc1"
    assert doc_ids[1] == "doc2"
    assert doc_ids[2] is not None  # Auto-generated UUID

    # Verify documents were added correctly
    assert store.count() == 3

    # Verify first document
    doc1 = store.get_document("doc1")
    assert doc1 is not None
    assert doc1["text"] == "first doc"
    assert doc1["category"] == "A"

    # Verify second document
    doc2 = store.get_document("doc2")
    assert doc2 is not None
    assert doc2["text"] == "second doc"
    assert doc2["category"] == "B"

    # Verify third document (auto-generated ID)
    doc3 = store.get_document(doc_ids[2])
    assert doc3 is not None
    assert doc3["text"] == "third doc"
    assert doc3["category"] == "C"


def test_add_vectors_empty_list(temp_db_path):
    """Test add_vectors with empty list returns empty list."""
    store = LanceDBDocumentStore(temp_db_path, "test_table")
    doc_ids = store.add_vectors([])
    assert doc_ids == []
    assert store.count() == 0


def test_add_vectors_with_existing_documents(temp_db_path):
    """Test add_vectors can update existing documents (upsert behavior)."""
    store = LanceDBDocumentStore(temp_db_path, "test_table")

    # Add initial document
    store.add_vector([1.0, 2.0, 3.0], {"text": "original", "version": "1"}, "doc1")
    assert store.count() == 1

    # Use add_vectors to update existing document and add new one
    documents = [
        (
            [1.5, 2.5, 3.5],
            {"text": "updated", "version": "2"},
            "doc1",
        ),  # Update existing
        ([4.0, 5.0, 6.0], {"text": "new doc", "version": "1"}, "doc2"),  # Add new
    ]

    doc_ids = store.add_vectors(documents)

    # Should still have 2 documents (not 3)
    assert store.count() == 2
    assert doc_ids == ["doc1", "doc2"]

    # Verify updated document
    updated_doc = store.get_document("doc1")
    assert updated_doc["text"] == "updated"
    assert updated_doc["version"] == "2"

    # Verify new document
    new_doc = store.get_document("doc2")
    assert new_doc["text"] == "new doc"
    assert new_doc["version"] == "1"


def test_add_vectors_append_mode(temp_db_path):
    """Test add_vectors with upsert=False appends rows without matching existing IDs."""
    store = LanceDBDocumentStore(temp_db_path, "test_table")

    doc_ids = store.add_vectors(
        [([1.0, 2.0], {"text": "a"}, None), ([3.0, 4.0], {"text": "b"}, None)],
        upsert=False,
    )
    assert len(doc_ids) == 2
    assert store.count() == 2

    # Appending more rows (fresh IDs) should not touch existing ones
    store.add_vectors([([5.0, 6.0], {"text": "c"}, None)], upsert=False)
    assert store.count() == 3
    assert store.get_document(doc_ids[0]) == {"text": "a"}


def test_upsert_creates_id_index(temp_db_path):
    """Test that upserts create a scalar index on 'id' so merge_insert avoids full scans."""
    store = LanceDBDocumentStore(temp_db_path, "test_table")
    # First call creates the table; second exercises the merge_insert/upsert path
    store.add_vectors([([1.0, 2.0], {"text": "a"}, "doc1")])
    store.add_vectors([([3.0, 4.0], {"text": "b"}, "doc2")])

    table, _ = store._get_table()
    index_columns = [col for idx in table.list_indices() for col in idx.columns]
    assert "id" in index_columns


def test_store_optimize_prunes_old_versions(temp_db_path):
    """Test that LanceDBDocumentStore.optimize prunes old table versions."""
    store = LanceDBDocumentStore(temp_db_path, "test_table")
    for i in range(5):
        store.add_vectors([([float(i), 0.0], {"text": f"doc {i}"}, None)], upsert=False)

    table, _ = store._get_table()
    versions_before = len(table.list_versions())
    assert versions_before >= 5

    store.optimize(cleanup_older_than_seconds=0)
    versions_after = len(table.list_versions())
    assert versions_after < versions_before
    assert store.count() == 5


@pytest.fixture
def two_doc_store(temp_db_path):
    store = LanceDBDocumentStore(temp_db_path, "docs", 2)
    store.add_vector([1.0, 0.0], {"text": "old"}, "a")
    store.add_vector([0.0, 1.0], {"text": "other"}, "b")
    return store


def test_update_document_without_vector_keeps_the_stored_one(two_doc_store):
    assert two_doc_store.update_document("a", {"text": "new"}) is True

    assert two_doc_store.count() == 2
    hit = two_doc_store.vector_search([1.0, 0.0], limit=1)[0]
    assert (hit.doc_id, hit.document) == ("a", {"text": "new"})
    assert hit.score == pytest.approx(1.0)
    assert two_doc_store.get_document("b") == {"text": "other"}


def test_update_document_with_vector_replaces_both(two_doc_store):
    assert two_doc_store.update_document("a", {"text": "new"}, [-1.0, 0.0]) is True

    assert two_doc_store.count() == 2
    hit = two_doc_store.vector_search([-1.0, 0.0], limit=1)[0]
    assert (hit.doc_id, hit.document) == ("a", {"text": "new"})
    assert hit.score == pytest.approx(1.0)


def test_update_document_unknown_id_adds_nothing(two_doc_store):
    assert two_doc_store.update_document("missing", {"text": "new"}) is False
    assert two_doc_store.update_document("missing", {"text": "x"}, [1.0, 1.0]) is False
    assert two_doc_store.count() == 2


def test_update_document_rejected_vector_leaves_the_document(two_doc_store, caplog):
    assert two_doc_store.update_document("a", {"text": "new"}, [1.0, 2.0, 3.0]) is False

    assert "update_document('a') failed" in caplog.text
    assert two_doc_store.count() == 2
    assert two_doc_store.get_document("a") == {"text": "old"}


def test_delete_by_id_prefix(temp_db_path):
    """All rows whose ID starts with a prefix go; other rows stay."""
    store = LanceDBDocumentStore(temp_db_path, "test_table")
    store.add_vectors(
        [
            ([1.0, 0.0], {"text": "a0"}, "file-a:0"),
            ([0.0, 1.0], {"text": "a1"}, "file-a:1"),
            ([1.0, 1.0], {"text": "b0"}, "file-b:0"),
            ([0.5, 0.5], {"text": "c0"}, "file-c:0"),
        ]
    )

    store.delete_by_id_prefix("file-a:")
    assert sorted(store.list_ids()) == ["file-b:0", "file-c:0"]

    # An iterable of prefixes deletes the union in one call
    store.delete_by_id_prefix(["file-b", "file-c"])
    assert store.count() == 0


def test_delete_by_id_prefix_matches_literally(temp_db_path):
    """LIKE wildcards and quotes in a prefix are matched as plain characters."""
    store = LanceDBDocumentStore(temp_db_path, "test_table")
    store.add_vectors(
        [
            ([1.0, 0.0], {"text": "pct"}, "ab%d:0"),
            ([0.0, 1.0], {"text": "underscore"}, "ab_c:0"),
            ([1.0, 1.0], {"text": "anything"}, "abxc:0"),
            ([0.5, 0.5], {"text": "quote"}, "o'neil:0"),
        ]
    )

    store.delete_by_id_prefix("ab_c")
    assert sorted(store.list_ids()) == ["ab%d:0", "abxc:0", "o'neil:0"]
    store.delete_by_id_prefix("ab%")
    assert sorted(store.list_ids()) == ["abxc:0", "o'neil:0"]
    store.delete_by_id_prefix("o'neil")
    assert store.list_ids() == ["abxc:0"]


def test_delete_by_id_prefix_batches_many_prefixes(temp_db_path):
    """More than one batch of 50 prefixes is handled in a single call."""
    store = LanceDBDocumentStore(temp_db_path, "test_table")
    store.add_vectors(
        [([float(i), 1.0], {"text": str(i)}, f"doc-{i:03d}:0") for i in range(120)],
        upsert=False,
    )

    store.delete_by_id_prefix(f"doc-{i:03d}" for i in range(110))
    assert sorted(store.list_ids()) == [f"doc-{i:03d}:0" for i in range(110, 120)]


def test_delete_by_id_prefix_without_table_is_noop(temp_db_path):
    """Deleting from a store whose table was never created neither fails nor creates it."""
    store = LanceDBDocumentStore(temp_db_path, "test_table")
    store.delete_by_id_prefix("anything")
    store.delete_by_id_prefix([])
    with pytest.raises(ValueError, match="not found"):
        store._get_table()


def test_drop_removes_table_and_allows_reuse(temp_db_path):
    """drop() discards the table; the store recreates it on the next add."""
    store = LanceDBDocumentStore(temp_db_path, "test_table")
    store.add_vectors([([1.0, 0.0], {"text": "a"}, "doc1")])
    store.add_vectors([([0.0, 1.0], {"text": "b"}, "doc2")])  # upsert path, id index
    assert store.count() == 2

    store.drop()
    assert "test_table" not in store._get_db().list_tables().tables
    assert store.count() == 0
    assert LanceDBDocumentStore(temp_db_path, "test_table").count() == 0

    # Both the plain-add and the upsert paths work again on the recreated table
    store.add_vectors([([1.0, 1.0], {"text": "c"}, "doc3")])
    store.add_vectors([([2.0, 2.0], {"text": "d"}, "doc4")])
    assert sorted(store.list_ids()) == ["doc3", "doc4"]
    assert store.get_document("doc1") is None


def test_drop_without_table_is_noop(temp_db_path):
    """drop() on a store whose table does not exist does nothing."""
    store = LanceDBDocumentStore(temp_db_path, "test_table")
    store.drop()
    store.drop()
    assert store.count() == 0


def test_vector_search_raw_returns_cosine_distance(temp_db_path):
    """vector_search_raw pairs each hit with LanceDB's cosine distance (1 - cos),
    nearest first, and vector_search returns the same hits scored 1 - distance."""
    store = LanceDBDocumentStore(temp_db_path, "test_table")
    store.add_vectors(
        [
            ([1.0, 0.0], {"text": "exact"}, "exact"),
            ([0.0, 3.0], {"text": "orthogonal"}, "orthogonal"),
        ]
    )

    raw = store.vector_search_raw([1.0, 0.0], limit=2)
    assert [result.doc_id for _, result in raw] == ["exact", "orthogonal"]
    distances = [distance for distance, _ in raw]
    assert distances[0] == pytest.approx(0.0)
    assert distances[1] == pytest.approx(1.0)  # 1 - cos(90°), independent of norm
    assert all(isinstance(distance, float) for distance in distances)

    plain = store.vector_search([1.0, 0.0], limit=2)
    assert plain == [result for _, result in raw]
    assert plain[0].score == pytest.approx(1.0)
    assert plain[1].score == pytest.approx(0.0)


def test_vector_search_raw_logs_failure(temp_db_path, monkeypatch, caplog):
    """Like vector_search, a failed raw search returns [] and logs the cause."""
    store = LanceDBDocumentStore(temp_db_path)

    def boom():
        raise RuntimeError("lance is down")

    monkeypatch.setattr(store, "_get_table", boom)
    with caplog.at_level("WARNING", logger="talkpipe.search.lancedb"):
        assert store.vector_search_raw([1.0, 2.0]) == []
    assert "lance is down" in caplog.text


@mock.patch("talkpipe.search.lancedb.LanceDBDocumentStore")
@mock.patch("talkpipe.search.lancedb.extract_property")
def test_add_to_lancedb_appends_without_doc_id_field(
    mock_extract_property, mock_doc_store_class, sample_items, temp_db_path
):
    """Without doc_id_field, IDs are generated so rows should be appended (upsert=False)."""
    mock_doc_store = mock.Mock()
    mock_doc_store_class.return_value = mock_doc_store
    mock_extract_property.return_value = [1.0, 2.0, 3.0]

    seg = add_to_lancedb(
        path=temp_db_path, table_name="test_table", vector_field="vector"
    )
    list(seg([sample_items[0]]))

    assert mock_doc_store.add_vectors.call_args.kwargs["upsert"] is False


@mock.patch("talkpipe.search.lancedb.LanceDBDocumentStore")
@mock.patch("talkpipe.search.lancedb.extract_property")
def test_add_to_lancedb_upserts_with_doc_id_field(
    mock_extract_property, mock_doc_store_class, temp_db_path
):
    """With doc_id_field, the same ID may reappear so rows should be upserted."""
    mock_doc_store = mock.Mock()
    mock_doc_store_class.return_value = mock_doc_store
    mock_extract_property.side_effect = lambda item, field, **kwargs: item[field]

    items = [{"vector": [1.0, 2.0, 3.0], "doc_id": "doc1"}]
    seg = add_to_lancedb(
        path=temp_db_path,
        table_name="test_table",
        vector_field="vector",
        doc_id_field="doc_id",
    )
    list(seg(items))

    assert mock_doc_store.add_vectors.call_args.kwargs["upsert"] is True


@mock.patch("talkpipe.search.lancedb.LanceDBDocumentStore")
@mock.patch("talkpipe.search.lancedb.extract_property")
def test_add_to_lancedb_periodic_optimize(
    mock_extract_property, mock_doc_store_class, temp_db_path
):
    """The table should be optimized every optimize_every rows during a long ingest."""
    mock_doc_store = mock.Mock()
    mock_doc_store_class.return_value = mock_doc_store
    mock_extract_property.return_value = [1.0, 2.0, 3.0]

    items = [{"vector": [1.0, 2.0, 3.0], "text": f"item {i}"} for i in range(10)]
    seg = add_to_lancedb(
        path=temp_db_path,
        table_name="test_table",
        vector_field="vector",
        batch_size=2,
        optimize_every=4,
    )
    list(seg(items))

    # 10 rows with optimize_every=4: optimizations mid-stream plus the final one
    assert mock_doc_store.optimize.call_count >= 2


@mock.patch("talkpipe.search.lancedb.LanceDBDocumentStore")
@mock.patch("talkpipe.search.lancedb.extract_property")
def test_add_to_lancedb_periodic_optimize_disabled(
    mock_extract_property, mock_doc_store_class, temp_db_path
):
    """With optimize_every=0 and optimize_on_batch=False, only the final optimize runs."""
    mock_doc_store = mock.Mock()
    mock_doc_store_class.return_value = mock_doc_store
    mock_extract_property.return_value = [1.0, 2.0, 3.0]

    items = [{"vector": [1.0, 2.0, 3.0], "text": f"item {i}"} for i in range(10)]
    seg = add_to_lancedb(
        path=temp_db_path,
        table_name="test_table",
        vector_field="vector",
        batch_size=2,
        optimize_every=0,
    )
    list(seg(items))

    assert mock_doc_store.optimize.call_count == 1


class TestDocumentStoreFailuresAreLogged:
    """A LanceDB outage must be distinguishable from an empty database: the
    neutral return values are kept for compatibility, but every swallowed
    exception is logged."""

    def _broken_store(self, temp_db_path, monkeypatch):
        store = LanceDBDocumentStore(temp_db_path)

        def boom():
            raise RuntimeError("lance is down")

        monkeypatch.setattr(store, "_get_table", boom)
        return store

    def test_get_document_logs_failure(self, temp_db_path, monkeypatch, caplog):
        store = self._broken_store(temp_db_path, monkeypatch)
        with caplog.at_level("WARNING", logger="talkpipe.search.lancedb"):
            assert store.get_document("x") is None
        assert "lance is down" in caplog.text
        assert "get_document" in caplog.text

    def test_search_count_list_delete_log_failure(
        self, temp_db_path, monkeypatch, caplog
    ):
        store = self._broken_store(temp_db_path, monkeypatch)
        with caplog.at_level("WARNING", logger="talkpipe.search.lancedb"):
            assert store.vector_search([1.0, 2.0]) == []
            assert store.count() == 0
            assert store.list_ids() == []
            assert store.delete_document("x") is False
        assert caplog.text.count("lance is down") == 4


def test_searching_a_database_that_is_not_there_says_so(tmp_path, caplog):
    path = tmp_path / "typo"
    assert LanceDBDocumentStore(str(path), "docs").vector_search([1.0, 2.0]) == []
    assert "vector database not found at" in caplog.text
    assert not path.exists()  # looking must not create it
