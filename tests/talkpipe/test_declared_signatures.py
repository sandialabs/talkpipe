"""Declarations that once said less, or other, than the code does."""

from talkpipe import catalog
from talkpipe.pipe.signature import (
    UNKNOWN,
    MapOf,
    Requires,
    check,
    describe,
    from_annotation,
)

TEXT = 'INPUT FROM echo[data="x"]'
DICT = TEXT + ' | toDict[field_list="_:text"]'


def severities(upstream, name, **params):
    """The severities the type check gives ``name`` after ``upstream``."""
    signature = catalog.signature_of(name, **params)
    found = check(catalog.emitted_type(upstream), signature.io, name)
    return [d.severity for d in found]


def test_fill_null_takes_only_dictionaries():
    assert severities(TEXT, "fillNull") == ["mismatch"]
    assert severities(DICT, "fillNull") == []


def test_regex_replace_on_a_field_needs_a_dictionary():
    assert severities(TEXT, "regexReplace", pattern="a", replacement="b") == []
    on_field = {"pattern": "a", "replacement": "b", "field": "text"}
    assert "mismatch" in severities(TEXT, "regexReplace", **on_field)
    assert severities(DICT, "regexReplace", **on_field) == []


def test_lancedb_ingest_stores_whole_dictionaries():
    whole = catalog.signature_of("addToLanceDB").io.requires
    listed = catalog.signature_of("addToLanceDB", metadata_field_list="a").io.requires
    assert Requires(MapOf(UNKNOWN)) in whole
    assert Requires(MapOf(UNKNOWN)) not in listed
    assert "mismatch" in severities(TEXT, "makeVectorDatabase", embedding_field="t")
    assert severities(DICT, "makeVectorDatabase", embedding_field="text") == []


def test_download_image_url_may_give_none():
    emitted = catalog.signature_of("downloadImageURL").emits_text()
    assert emitted.endswith("| None")


def test_index_whoosh_yields_the_indexed_document_as_a_dictionary():
    emits = catalog.signature_of("indexWhoosh", yield_doc=True).io.emits
    assert emits == MapOf(UNKNOWN)


def test_reduce_tsne_emits_an_array():
    import numpy as np

    signature = catalog.signature_of("reduceTSNE")
    assert signature.declared
    assert describe(signature.io.emits) == describe(from_annotation(np.ndarray))
