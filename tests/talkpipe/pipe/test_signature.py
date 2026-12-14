"""The signature type model: annotations, paths, fit, checking, conformance."""

from pathlib import Path
from typing import Annotated, Any, Literal, NewType, NotRequired, TypedDict, TypeVar

import pytest
from pydantic import BaseModel, ConfigDict

from talkpipe.pipe.signature import (
    BOOL,
    FLOAT,
    INPUT,
    INT,
    IO,
    MISSING,
    NONE,
    PATH,
    STR,
    UNKNOWN,
    UNRESOLVED,
    Assigns,
    Content,
    ElementOf,
    FieldRole,
    FieldSpec,
    Fit,
    Internal,
    ListOf,
    MapOf,
    Meta,
    OneOf,
    Params,
    PathOf,
    Record,
    Requires,
    Scalar,
    UnresolvedParam,
    With,
    check,
    conforms,
    declare_io,
    describe,
    field_io,
    fit,
    from_annotation,
    is_stream_annotation,
    need,
    resolve_path,
    same,
    stream_item_annotation,
    substitute,
    type_to_dict,
    union,
)


class Doc(BaseModel):
    """An open, extensible item like ExtractionResult."""

    model_config = ConfigDict(extra="allow")

    content: Annotated[str, "The text", Content(primary=True)]
    title: Annotated[str, "A title", Content()]
    source: Annotated[str, "Where it came from", Meta()]
    scratch: Annotated[str, Internal()] = ""


class Hit(BaseModel):
    """A closed item like SearchResult."""

    score: float
    doc_id: str
    document: dict[str, str] | None = None


class Feed(TypedDict):
    title: Annotated[str, "Headline", Content(primary=True)]
    link: Annotated[str, Meta()]
    author: NotRequired[str]


DOC = from_annotation(Doc)
HIT = from_annotation(Hit)
FEED = from_annotation(Feed)


class TestFromAnnotation:
    @pytest.mark.parametrize(
        ("annotation", "expected"),
        [
            (str, STR),
            (int, INT),
            (None, NONE),
            (Any, UNKNOWN),
            (object, UNKNOWN),
            (TypeVar("T"), UNKNOWN),
            (list[str], ListOf(STR)),
            (list, ListOf(UNKNOWN)),
            (dict[str, int], MapOf(INT)),
            (dict, MapOf(UNKNOWN)),
            (str | None, OneOf((STR, NONE))),
            (Annotated[str, "described"], STR),
            (Literal["a", "b"], STR),
            (NewType("DocID", str), STR),
            (Path, Scalar(Path)),
            (tuple[int, int], Scalar(tuple)),
            (str | Any, UNKNOWN),
            (STR, STR),
        ],
    )
    def test_plain(self, annotation, expected):
        assert from_annotation(annotation) == expected

    def test_pydantic_model_is_a_record_with_roles(self):
        assert isinstance(DOC, Record)
        assert DOC.name == "Doc"
        assert DOC.py is Doc
        assert DOC.open
        assert DOC.extensible
        content = DOC.fields["content"]
        assert content.type == STR
        assert content.role is FieldRole.CONTENT
        assert content.primary
        assert content.description == "The text"
        assert DOC.fields["title"].role is FieldRole.CONTENT
        assert not DOC.fields["title"].primary
        assert DOC.fields["source"].role is FieldRole.METADATA
        assert DOC.fields["scratch"].role is FieldRole.INTERNAL

    def test_model_without_extra_is_closed(self):
        assert isinstance(HIT, Record)
        assert not HIT.open
        assert not HIT.extensible
        assert HIT.fields["score"].type == FLOAT
        assert HIT.fields["score"].role is None
        assert HIT.fields["document"].type == OneOf((MapOf(STR), NONE))

    def test_typeddict_is_a_dict_record(self):
        assert isinstance(FEED, Record)
        assert FEED.py is dict
        assert not FEED.open
        assert FEED.extensible
        assert FEED.fields["title"].primary
        assert FEED.fields["link"].role is FieldRole.METADATA
        assert FEED.fields["title"].required
        assert not FEED.fields["author"].required

    def test_underscore_fields_are_internal(self):
        class Working(TypedDict):
            _background: str
            answer: str

        record = from_annotation(Working)
        assert isinstance(record, Record)
        assert record.fields["_background"].role is FieldRole.INTERNAL
        assert record.fields["answer"].role is None

    def test_self_referential_model_terminates(self):
        class Node(BaseModel):
            name: str
            children: list["Node"] = []

        Node.model_rebuild()
        record = from_annotation(Node)
        assert isinstance(record, Record)
        assert record.fields["children"].type == ListOf(UNKNOWN)

    def test_stream_annotations(self):
        from collections.abc import Generator, Iterable, Iterator

        assert stream_item_annotation(Iterable[str]) is str
        assert stream_item_annotation(Iterator[Doc]) is Doc
        assert stream_item_annotation(Generator[int, None, None]) is int
        assert stream_item_annotation(Annotated[Iterable[str], "items"]) is str
        assert stream_item_annotation(list[str]) is Any
        assert stream_item_annotation(Iterable) is Any
        assert is_stream_annotation(Iterator[str])
        assert is_stream_annotation(Iterable)
        assert not is_stream_annotation(list[str])


class TestUnion:
    def test_flattens_and_dedupes(self):
        assert union(STR, union(INT, STR)) == OneOf((STR, INT))

    def test_single_member_collapses(self):
        assert union(STR, STR) == STR

    def test_unknown_absorbs(self):
        assert union(STR, UNKNOWN) == UNKNOWN

    def test_empty_is_unknown(self):
        assert union() == UNKNOWN


class TestResolvePath:
    @pytest.mark.parametrize(
        ("t", "path", "expected"),
        [
            (STR, None, STR),
            (STR, "_", STR),
            (DOC, "content", STR),
            (DOC, "_.content", STR),
            (DOC, "not_declared", UNKNOWN),  # open record
            (HIT, "not_declared", MISSING),  # closed record
            (HIT, "model_dump", UNKNOWN),  # a real attribute of the class
            (HIT, "document.title", STR),
            (FEED, "title", STR),
            (FEED, "nope", MISSING),
            (ListOf(DOC), "0.content", STR),
            (ListOf(DOC), "content", MISSING),
            (MapOf(INT), "anything", INT),
            (STR, "upper", UNKNOWN),  # extract_property calls str.upper
            (STR, "content", MISSING),
            (UNKNOWN, "a.b.c", UNKNOWN),
            (union(DOC, FEED), "title", STR),
            (union(STR, INT), "content", MISSING),
        ],
    )
    def test_cases(self, t, path, expected):
        assert resolve_path(t, path) == expected


class TestSubstitute:
    def test_input(self):
        assert substitute(INPUT, STR) == STR

    def test_with_on_record_adds_field(self):
        out = substitute(With(INPUT, "answer", STR), FEED)
        assert isinstance(out, Record)
        assert out.fields["answer"].type == STR
        assert out.fields["title"].type == STR
        assert out.py is dict

    def test_with_on_unknown_is_an_open_record(self):
        out = substitute(With(INPUT, "answer", STR), UNKNOWN)
        assert out == Record(
            fields={"answer": FieldSpec(STR)}, open=True, extensible=True
        )

    def test_with_on_scalar_is_unknown(self):
        assert substitute(With(INPUT, "answer", STR), STR) == UNKNOWN

    def test_with_underscore_name_is_internal(self):
        out = substitute(With(INPUT, "_ragprompt", STR), UNKNOWN)
        assert isinstance(out, Record)
        assert out.fields["_ragprompt"].role is FieldRole.INTERNAL

    def test_with_on_union_maps_members(self):
        out = substitute(With(INPUT, "x", INT), union(DOC, FEED))
        assert isinstance(out, OneOf)
        assert all(isinstance(m, Record) and "x" in m.fields for m in out.members)

    def test_path_of(self):
        assert substitute(PathOf(INPUT, "content"), DOC) == STR
        assert substitute(PathOf(INPUT, "nope"), HIT) == UNKNOWN

    def test_element_of(self):
        assert substitute(ElementOf(INPUT), ListOf(STR)) == STR
        assert substitute(ElementOf(INPUT), STR) == UNKNOWN

    def test_list_of_input(self):
        assert substitute(ListOf(INPUT), DOC) == ListOf(DOC)

    def test_record_of_paths(self):
        shape = Record(fields={"text": FieldSpec(PathOf(INPUT, "content"))})
        out = substitute(shape, DOC)
        assert isinstance(out, Record)
        assert out.fields["text"].type == STR

    def test_composition_keeps_expressions(self):
        # second segment's output in terms of the first segment's input
        first = With(INPUT, "a", STR)
        second = With(INPUT, "b", INT)
        composed = substitute(second, first)
        assert composed == With(With(INPUT, "a", STR), "b", INT)
        out = substitute(composed, FEED)
        assert isinstance(out, Record)
        assert {"a", "b", "title"} <= set(out.fields)


class TestFit:
    @pytest.mark.parametrize(
        ("actual", "expected", "verdict"),
        [
            (STR, STR, Fit.YES),
            (INT, FLOAT, Fit.YES),
            (BOOL, INT, Fit.YES),
            (STR, INT, Fit.NO),
            (UNKNOWN, STR, Fit.YES),
            (STR, UNKNOWN, Fit.YES),
            (DOC, STR, Fit.NO),
            (STR, DOC, Fit.NO),
            (ListOf(STR), STR, Fit.NO),
            (STR, ListOf(STR), Fit.NO),
            (ListOf(INT), ListOf(FLOAT), Fit.YES),
            (ListOf(STR), ListOf(FLOAT), Fit.NO),
            (Scalar(Path), STR, Fit.MAYBE),  # duck typing: not certain
            (STR, Scalar(Path), Fit.MAYBE),
            (union(STR, NONE), STR, Fit.MAYBE),
            (union(STR, INT), STR, Fit.MAYBE),
            (union(INT, FLOAT), STR, Fit.NO),
            (STR, union(STR, INT), Fit.YES),
            (DOC, union(STR, INT), Fit.NO),
            (FEED, MapOf(UNKNOWN), Fit.YES),
            (DOC, MapOf(UNKNOWN), Fit.NO),
            (MapOf(STR), MapOf(STR), Fit.YES),
            (STR, MapOf(UNKNOWN), Fit.NO),
            (DOC, Scalar(Doc), Fit.YES),
            (FEED, Scalar(dict), Fit.YES),
            (ListOf(STR), Scalar(list), Fit.YES),
            (INPUT, STR, Fit.YES),
        ],
    )
    def test_cases(self, actual, expected, verdict):
        assert fit(actual, expected) is verdict

    def test_record_needs_required_fields(self):
        needs = Record(fields={"title": FieldSpec(STR), "link": FieldSpec(STR)})
        assert fit(FEED, needs) is Fit.YES
        assert fit(HIT, needs) is Fit.NO
        assert fit(DOC, needs) is Fit.YES  # open: link may be there

    def test_record_field_type_mismatch(self):
        needs = Record(fields={"score": FieldSpec(STR)})
        assert fit(HIT, needs) is Fit.NO

    def test_optional_and_internal_fields_are_not_required(self):
        needs = Record(
            fields={
                "title": FieldSpec(STR),
                "extra": FieldSpec(STR, required=False),
                "_work": FieldSpec(STR, role=FieldRole.INTERNAL),
            }
        )
        assert fit(FEED, needs) is Fit.YES


class TestParams:
    def test_missing_reads_as_none_and_is_recorded(self):
        p = Params({"field": "content"})
        assert p["field"] == "content"
        assert p["set_as"] is None
        assert p.read == {"field", "set_as"}
        assert dict(p) == {"field": "content"}
        assert len(p) == 1

    def test_unresolved_raises(self):
        p = Params({"set_as": UNRESOLVED})
        with pytest.raises(UnresolvedParam):
            p["set_as"]


class TestHelpers:
    def test_need_whole_item(self):
        for value in (None, "", "_"):
            assert need(Params({"field": value}), "field", STR) == Requires(
                STR, None, "field"
            )

    def test_need_path(self):
        assert need(Params({"field": "a.b"}), "field", str) == Requires(
            STR, "a.b", "field"
        )

    def test_field_io_emits_result(self):
        sig = field_io(Params({"field": "content"}), str, Doc)
        assert sig.requires == (Requires(STR, "content", "field"),)
        assert sig.emits == DOC

    def test_field_io_with_set_as(self):
        sig = field_io(Params({"set_as": "answer"}), str, int)
        assert sig.requires == (
            Requires(STR, None, "field"),
            Assigns("answer", "set_as"),
        )
        assert sig.emits == With(INPUT, "answer", INT)

    def test_field_io_custom_param_names(self):
        sig = field_io(
            Params({"query_field": "q", "out": "hits"}),
            str,
            list[Hit],
            field="query_field",
            set_as="out",
        )
        assert sig.requires[0] == Requires(STR, "q", "query_field")
        assert sig.emits == With(INPUT, "hits", ListOf(HIT))

    def test_same(self):
        assert same() == IO(emits=INPUT)
        assert same(dict) == IO(requires=(Requires(MapOf(UNKNOWN)),), emits=INPUT)

    def test_also_emits(self):
        assert IO(emits=Doc and DOC).also_emits(str).emits == OneOf((DOC, STR))

    def test_is_unknown(self):
        assert IO().is_unknown
        assert not same().is_unknown

    def test_declare_io_with_types(self):
        @declare_io(accepts=str, emits=Doc)
        class Thing:
            pass

        assert Thing.__io__ == IO(requires=(Requires(STR),), emits=DOC)

    def test_declare_io_with_function(self):
        def decl(p: Params) -> IO:
            return field_io(p, STR, STR)

        @declare_io(decl)
        class Thing:
            pass

        assert Thing.__io__ is decl

    def test_signatures_built_by_hand_take_python_annotations(self):
        # as declare_io(accepts=, emits=), need() and field_io() do
        assert IO((), int) == IO((), INT)
        assert IO((Requires(str, "name"),), INPUT).requires == (Requires(STR, "name"),)
        added = With(INPUT, "length", int)
        assert added == With(INPUT, "length", INT)
        assert describe(substitute(added, from_annotation(Doc))).endswith(
            "length: int, ...}"
        )
        # a number piped on from such a signature is a number, not a mismatch
        assert check(IO((), int).emits, IO((Requires(INT),), FLOAT)) == []

    def test_declare_io_emits_only(self):
        @declare_io(emits=Feed)
        class Thing:
            pass

        assert Thing.__io__ == IO(emits=FEED)


class TestCheck:
    def test_ok_is_silent(self):
        assert check(DOC, field_io(Params({"field": "content"}), STR, STR)) == []

    def test_unknown_upstream_is_silent(self):
        sig = field_io(Params({"field": "x", "set_as": "y"}), STR, STR)
        assert check(UNKNOWN, sig) == []

    def test_set_as_on_string(self):
        sig = field_io(Params({"set_as": "answer"}), STR, STR)
        (diag,) = check(STR, sig, "llmPrompt")
        assert diag.severity == "mismatch"
        assert diag.param == "set_as"
        assert diag.component == "llmPrompt"
        assert 'set_as="answer"' in diag.message
        assert "toDict" in diag.message

    def test_set_as_on_closed_model(self):
        sig = field_io(Params({"field": "doc_id", "set_as": "answer"}), STR, STR)
        (diag,) = check(HIT, sig, "llmPrompt")
        assert diag.severity == "mismatch"
        assert "Hit" in diag.message

    def test_set_as_existing_field_of_closed_model(self):
        sig = field_io(Params({"field": "doc_id", "set_as": "doc_id"}), STR, STR)
        assert check(HIT, sig) == []

    def test_missing_field(self):
        sig = field_io(Params({"field": "nope"}), STR, STR)
        (diag,) = check(FEED, sig, "llmEmbed")
        assert diag.severity == "mismatch"
        assert diag.param == "field"
        assert "'nope'" in diag.message
        assert "no such field" in diag.message

    def test_wrong_type_at_field(self):
        sig = field_io(Params({"field": "score"}), STR, STR)
        (diag,) = check(HIT, sig, "llmEmbed")
        assert diag.severity == "mismatch"
        assert "needs str" in diag.message
        assert "receives float" in diag.message

    def test_whole_item_wrong_type(self):
        (diag,) = check(DOC, IO(requires=(Requires(STR),)), "splitText")
        assert diag.severity == "mismatch"
        assert "the incoming item" in diag.message

    def test_union_is_only_possible(self):
        (diag,) = check(union(STR, NONE), IO(requires=(Requires(STR),)))
        assert diag.severity == "possible"

    def test_text_where_a_number_is_needed_suggests_cast(self):
        (diag,) = check(STR, IO(requires=(Requires(union(INT, FLOAT)),)), "scale")
        assert diag.severity == "mismatch"
        assert 'cast[cast_type="int"]' in diag.message

    def test_plain_text_where_a_path_is_needed_reads_as_possible(self):
        (diag,) = check(STR, IO(requires=(Requires(PATH),)), "readFile")
        assert diag.severity == "possible"
        assert "but receives" not in diag.message
        assert "may or may not be" in diag.message
        assert 'cast[cast_type="path"]' in diag.message

    def test_set_as_on_union_of_record_and_string(self):
        sig = field_io(Params({"set_as": "x"}), UNKNOWN, STR)
        (diag,) = check(union(DOC, STR), sig)
        assert diag.severity == "possible"

    def test_set_as_on_list(self):
        sig = field_io(Params({"set_as": "x"}), UNKNOWN, STR)
        (diag,) = check(ListOf(DOC), sig)
        assert diag.severity == "mismatch"


class TestDescribe:
    @pytest.mark.parametrize(
        ("t", "text"),
        [
            (STR, "str"),
            (NONE, "None"),
            (UNKNOWN, "unknown"),
            (ListOf(STR), "list[str]"),
            (MapOf(INT), "dict[str, int]"),
            (union(STR, NONE), "str | None"),
            (INPUT, "the input item"),
            (With(INPUT, "a", STR), "the input item with 'a': str"),
            (HIT, "Hit {score: float, doc_id: str, document: dict[str, str] | None}"),
        ],
    )
    def test_cases(self, t, text):
        assert describe(t) == text

    def test_open_record_and_internal_fields(self):
        assert describe(DOC) == "Doc {content: str, title: str, source: str, ...}"

    def test_anonymous_record(self):
        assert describe(Record(fields={"a": FieldSpec(STR)})) == "an item {a: str}"

    def test_type_to_dict_record(self):
        out = type_to_dict(DOC)
        assert out["kind"] == "record"
        assert out["name"] == "Doc"
        content = out["fields"][0]
        assert content == {
            "name": "content",
            "type": {"text": "str", "kind": "scalar", "type": "str"},
            "role": "content",
            "primary": True,
            "description": "The text",
        }

    def test_type_to_dict_is_json_serialisable(self):
        import json

        for t in (
            UNKNOWN,
            INPUT,
            ListOf(DOC),
            MapOf(STR),
            union(STR, HIT),
            With(INPUT, "a", STR),
            PathOf(INPUT, "a"),
            ElementOf(INPUT),
        ):
            json.dumps(type_to_dict(t))


class TestConforms:
    def test_scalars(self):
        assert conforms("a", STR)
        assert not conforms(1, STR)
        assert conforms(1, FLOAT)
        assert not conforms(True, FLOAT)
        assert conforms(None, NONE)
        import numpy as np

        assert conforms(np.int64(3), INT)
        assert conforms(np.float32(3.5), FLOAT)
        assert not conforms(3.5, INT)
        assert conforms(object(), UNKNOWN)

    def test_lists_and_maps(self):
        assert conforms(["a", "b"], ListOf(STR))
        assert not conforms(["a", 1], ListOf(STR))
        assert not conforms("ab", ListOf(STR))
        assert conforms({"a": 1}, MapOf(INT))
        assert not conforms({"a": "x"}, MapOf(INT))

    def test_union(self):
        assert conforms(None, union(STR, NONE))
        assert not conforms(1, union(STR, NONE))

    def test_model_instance(self):
        assert conforms(Doc(content="c", title="t", source="s"), DOC)
        assert not conforms("text", DOC)

    def test_structural_record(self):
        assert conforms({"title": "t", "link": "l"}, FEED)
        assert conforms({"title": "t", "link": "l", "extra": 1}, FEED)
        assert not conforms({"title": "t"}, FEED)
        assert not conforms({"title": 1, "link": "l"}, FEED)

    def test_dict_shaped_like_a_model(self):
        assert conforms({"content": "c", "title": "t", "source": "s"}, DOC)

    def test_with(self):
        t = substitute(With(INPUT, "answer", STR), UNKNOWN)
        assert conforms({"answer": "a", "other": 1}, t)
        assert not conforms({"other": 1}, t)
        assert not conforms("a", t)
        assert conforms({"answer": "a"}, With(INPUT, "answer", STR))
