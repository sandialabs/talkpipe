"""Segments say which fields their parameters make them read."""

import pytest

from talkpipe import catalog
from talkpipe.pipe.signature import (
    IO,
    STR,
    Params,
    Requires,
    also_reads,
    check,
    need_each,
    same,
)

TEXT = 'INPUT FROM echo[data="x"]'
READ = TEXT + " | listFiles | readFile"


def problems(upstream, name, **params):
    """The severities the type check gives ``name`` after ``upstream``."""
    signature = catalog.signature_of(name, **params)
    found = check(catalog.emitted_type(upstream), signature.io, name)
    return [d.severity for d in found]


def test_a_field_list_names_one_requirement_per_path():
    reads = need_each(
        Params({"field_list": "title, meta.author:author,_"}), "field_list"
    )
    assert [(r.path, r.param) for r in reads] == [
        ("title", "field_list"),
        ("meta.author", "field_list"),
    ]
    assert need_each(Params({}), "field_list") == ()
    assert need_each(Params({"field_list": "_"}), "field_list") == ()
    assert need_each(Params({"key": "id"}), "key", STR, lenient=True) == (
        Requires(STR, "id", "key", True),
    )


def test_also_reads_adds_to_a_declaration():
    declared = also_reads(same(), "subject_field", "body_fields")
    io = declared(Params({"subject_field": "title", "body_fields": "a,b:B"}))
    assert [r.path for r in io.requires] == ["title", "a", "b"]
    assert io.emits == same().emits
    soft = also_reads(lambda p: IO(emits=STR), "f", lenient=lambda p: not p["strict"])
    assert soft(Params({"f": "a"})).requires[0].lenient
    assert not soft(Params({"f": "a", "strict": True})).requires[0].lenient


def test_a_missing_field_is_a_mismatch_unless_the_segment_carries_on():
    hard = IO((Requires(STR, "subject", "field"),), STR)
    soft = IO((Requires(STR, "subject", "field", lenient=True),), STR)
    assert [d.severity for d in check(STR, hard, "x")] == ["mismatch"]
    found = check(STR, soft, "x")
    assert [d.severity for d in found] == ["possible"]
    assert "carries on without it" in found[0].message
    as_dict = catalog.signature_of("debounce", key_field="id").to_dict()
    assert as_dict["input"][0]["lenient"] is True


@pytest.mark.parametrize(
    ("name", "params"),
    [
        ("print", {"field_list": "nosuch"}),
        ("log", {"field_list": "nosuch"}),
        ("hash", {"field_list": "nosuch"}),
        ("toDict", {"field_list": "nosuch"}),
        ("setAs", {"field_list": "nosuch:x"}),
        ("writeString", {"fname": "out.txt", "field": "nosuch"}),
        ("writePickle", {"fname": "out.pkl", "field": "nosuch"}),
        ("writeCsv", {"fname": "out.csv", "fields": "nosuch"}),
        ("writeCsv", {"fname": "out.csv", "fields": ["title", "nosuch"]}),
        ("fillTemplate", {"template": "About {nosuch}"}),
        ("sendEmail", {"subject_field": "nosuch", "body_fields": "content"}),
        ("sendEmail", {"subject_field": "title", "body_fields": "content,nosuch:N"}),
        ("gt", {"field": "nosuch", "n": 1}),
        ("isIn", {"field": "nosuch", "value": "a"}),
    ],
)
def test_segments_that_fail_without_a_field_say_so(name, params):
    # a string has no fields, and a file has no such field
    assert "mismatch" in problems(TEXT, name, **params)


@pytest.mark.parametrize(
    ("name", "params"),
    [
        ("concat", {"fields": "nosuch"}),
        ("longestStr", {"field_list": "nosuch"}),
        ("formatItem", {"field_list": "nosuch"}),
        ("diagPrint", {"field_list": "nosuch"}),
        (
            "distinctBloomFilter",
            {"capacity": 10, "error_rate": 0.1, "field_list": "nosuch"},
        ),
        ("debounce", {"key_field": "nosuch"}),
        ("lambdaFilter", {"expression": "item", "field": "nosuch"}),
        ("makeLists", {"field": "nosuch"}),
        ("appendRagSources", {"partial_answer_field": "nosuch"}),
        ("mongoInsert", {"fields": "nosuch"}),
        ("indexWhoosh", {"index_path": "i", "field_list": "nosuch"}),
        ("hash", {"field_list": "nosuch", "fail_on_missing": False}),
        ("toDict", {"field_list": "nosuch", "fail_on_missing": False}),
        (
            "writeCsv",
            {"fname": "out.csv", "fields": "nosuch", "fail_on_missing": False},
        ),
        ("fillTemplate", {"template": "{nosuch}", "fail_on_missing": False}),
    ],
)
def test_segments_that_carry_on_without_a_field_are_only_doubtful(name, params):
    assert problems(TEXT, name, **params) == ["possible"]


def test_a_field_that_is_there_raises_nothing():
    assert problems(READ, "print", field_list="content,source") == []
    assert problems(READ, "formatItem", field_list="title,content") == []
    assert problems(READ, "fillTemplate", template="{title}: {content}") == []
    assert (
        problems(READ, "sendEmail", subject_field="title", body_fields="content") == []
    )
    # the whole item needs no field
    assert problems(TEXT, "print") == []
    assert problems(TEXT, "print", field_list="_") == []
    assert problems(TEXT, "hash") == []
    assert problems(TEXT, "fillTemplate", template="Summarise: {_}") == []


def test_a_template_read_from_a_field_looks_inside_it():
    signature = catalog.signature_of("fillTemplate", template="{name}", field="meta")
    paths = [r.path for r in signature.io.requires if isinstance(r, Requires)]
    assert "meta.name" in paths


def test_what_follows_a_string_no_longer_includes_field_readers_set_up_for_fields():
    after = {c.name for c in catalog.can_follow(TEXT, names=["sendEmail", "print"])}
    assert "print" in after  # prints the item
    # sendEmail's fields are required parameters: not known yet, so not ruled out
    assert "sendEmail" in after
