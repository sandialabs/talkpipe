"""Signatures on components: declarations, annotations, captured parameters."""

from collections.abc import Iterable, Iterator
from typing import Annotated, Any, TypeVar

from pydantic import BaseModel, ConfigDict

from talkpipe.pipe.core import (
    AbstractFieldSegment,
    AbstractSegment,
    AbstractSource,
    Loop,
    Pipeline,
    Script,
    component_io,
    effective_params,
    field_segment,
    segment,
    source,
)
from talkpipe.pipe.fork import ForkSegment
from talkpipe.pipe.signature import (
    INPUT,
    INT,
    IO,
    STR,
    UNKNOWN,
    UNRESOLVED,
    Assigns,
    ListOf,
    OneOf,
    Params,
    Record,
    Requires,
    With,
    declare_io,
    field_io,
    from_annotation,
    same,
)
from talkpipe.util.doc_extraction import extract_component_info, extract_parameters_dict

T = TypeVar("T")


class Doc(BaseModel):
    model_config = ConfigDict(extra="allow")
    content: str


DOC = from_annotation(Doc)


@source()
def words(text: str = "a b", sep: str = " ") -> Iterator[str]:
    yield from text.split(sep)


@source
def numbers() -> Iterator[int]:
    yield from range(3)


@source()
def untyped():
    yield 1


@segment()
def shout(items: Iterable[str], suffix: str = "!") -> Iterator[str]:
    for item in items:
        yield item.upper() + suffix


@segment
def lengths(texts: Iterable[str]) -> Iterator[int]:
    for text in texts:
        yield len(text)


@segment()
def passthrough(items: Iterable[T], n: int = 1) -> Iterator[T]:
    yield from items


@segment()
def anything(items: Iterable[Any]) -> Iterator[Any]:
    yield from items


@segment()
def unannotated(items, flag=False):
    yield from items


@field_segment()
def load(path: Annotated[str, "A path"], encoding: str = "utf-8") -> Doc:
    return Doc(content=path)


@field_segment(multi_emit=True)
def split(text: str, sep: str = " ") -> Iterator[str]:
    yield from text.split(sep)


@field_segment(multi_emit=True)
def split_list(text: str) -> list[str]:
    return text.split()


@field_segment
def bare(value):
    return value


@declare_io(same())
@segment()
def declared_filter(items, keep: int = 1):
    yield from items


@declare_io(emits=Doc)
@source()
def declared_source(n: int = 1):
    yield Doc(content="x")


class Plain(AbstractSegment[Any, Any]):
    def __init__(self, a: int, b: str = "x", **extra: Any):
        super().__init__()
        self.a = a

    def transform(self, input_iter):
        yield from input_iter


class PlainChild(Plain):
    def __init__(self, c: int = 3):
        super().__init__(a=c * 2, b="from child")


@declare_io(lambda p: IO(emits=ListOf(STR) if p["many"] else STR))
class Switch(AbstractSegment[Any, Any]):
    def __init__(self, many: bool = False):
        super().__init__()

    def transform(self, input_iter):
        yield from input_iter


class ClassField(AbstractFieldSegment[Any, Any]):
    def __init__(self, model: str = "m", field: str | None = None, set_as=None):
        super().__init__(field=field, set_as=set_as)

    def process_value(self, value: str) -> str:
        return value


class Overriding(AbstractSegment[Any, Any]):
    @classmethod
    def io_signature(cls, params: Params) -> IO:
        return field_io(params, STR, INT, field="src", set_as="dst")

    def __init__(self, src: str = "_", dst: str | None = None):
        super().__init__()

    def transform(self, input_iter):
        yield from input_iter


class PlainSource(AbstractSource[Any]):
    def generate(self):
        yield 1


class TestAnnotationDerivation:
    def test_source_emits_item_type(self):
        assert component_io(words) == IO(emits=STR)
        assert component_io(numbers) == IO(emits=INT)

    def test_untyped_source_is_unknown(self):
        assert component_io(untyped).is_unknown

    def test_segment_accepts_and_emits(self):
        assert component_io(shout) == IO(requires=(Requires(STR),), emits=STR)
        assert component_io(lengths) == IO(requires=(Requires(STR),), emits=INT)

    def test_same_typevar_is_passthrough(self):
        assert component_io(passthrough) == IO(emits=INPUT)

    def test_any_and_missing_annotations_are_unknown(self):
        assert component_io(anything).is_unknown
        assert component_io(unannotated).is_unknown

    def test_plain_classes_are_unknown(self):
        assert component_io(Plain, {"a": 1}).is_unknown
        assert component_io(PlainSource).is_unknown


class TestFieldSegments:
    def test_value_and_result_from_annotations(self):
        assert component_io(load) == IO(
            requires=(Requires(STR, None, "field"),), emits=DOC
        )

    def test_field_names_the_path(self):
        sig = component_io(load, {"field": "path"})
        assert sig.requires == (Requires(STR, "path", "field"),)

    def test_set_as_emits_input_with_field(self):
        sig = component_io(load, {"field": "path", "set_as": "doc"})
        assert sig.requires == (
            Requires(STR, "path", "field"),
            Assigns("doc", "set_as"),
        )
        assert sig.emits == With(INPUT, "doc", DOC)

    def test_multi_emit_unwraps_iterator(self):
        assert component_io(split).emits == STR
        assert component_io(split, {"set_as": "word"}).emits == With(INPUT, "word", STR)

    def test_multi_emit_unwraps_list(self):
        assert component_io(split_list).emits == STR

    def test_bare_field_segment_is_unknown_value(self):
        assert component_io(bare).is_unknown
        assert component_io(bare, {"set_as": "x"}).emits == With(INPUT, "x", UNKNOWN)

    def test_class_field_segment_knows_only_the_protocol(self):
        assert component_io(ClassField).is_unknown
        sig = component_io(ClassField, {"field": "q", "set_as": "a"})
        assert sig.requires == (Requires(UNKNOWN, "q", "field"), Assigns("a", "set_as"))
        assert sig.emits == With(INPUT, "a", UNKNOWN)


class TestDeclarations:
    def test_declare_io_wins_over_annotations(self):
        assert component_io(declared_filter) == IO(emits=INPUT)
        assert component_io(declared_source) == IO(emits=DOC)

    def test_declaration_function_reads_params(self):
        assert component_io(Switch).emits == STR
        assert component_io(Switch, {"many": True}).emits == ListOf(STR)

    def test_declaration_is_inherited(self):
        class Child(Switch):
            pass

        assert component_io(Child, {"many": True}).emits == ListOf(STR)

    def test_classmethod_override(self):
        sig = component_io(Overriding, {"src": "text", "dst": "n"})
        assert sig.requires == (Requires(STR, "text", "src"), Assigns("n", "dst"))
        assert sig.emits == With(INPUT, "n", INT)

    def test_unresolved_param_makes_it_unknown(self):
        assert component_io(Switch, {"many": UNRESOLVED}).is_unknown
        # a parameter the signature does not read may stay unresolved
        assert component_io(load, {"encoding": UNRESOLVED}).emits == DOC

    def test_failing_declaration_is_unknown(self):
        def boom(params: Params) -> IO:
            raise RuntimeError("nope")

        @declare_io(boom)
        class Broken(Plain):
            pass

        assert component_io(Broken, {"a": 1}).is_unknown

    def test_not_a_component(self):
        assert component_io(dict).is_unknown


class TestEffectiveParams:
    def test_function_defaults_decorator_and_call(self):
        assert effective_params(shout) == {"suffix": "!"}
        assert effective_params(shout, ("?",)) == {"suffix": "?"}
        assert effective_params(shout, (), {"suffix": "."}) == {"suffix": "."}

    def test_decorator_kwargs_are_defaults(self):
        assert effective_params(split)["multi_emit"] is True
        assert effective_params(load) == {
            "encoding": "utf-8",
            "field": None,
            "set_as": None,
            "multi_emit": False,
        }

    def test_source_has_no_data_param(self):
        assert effective_params(words, ("x y",)) == {"text": "x y", "sep": " "}

    def test_class_constructor(self):
        assert effective_params(Plain, (1,), {"extra": 2}) == {
            "a": 1,
            "b": "x",
            "extra": 2,
        }


class TestInstances:
    def test_instance_uses_its_arguments(self):
        assert load(field="p", set_as="doc").describe_io().emits == With(
            INPUT, "doc", DOC
        )
        assert Switch(many=True).describe_io().emits == ListOf(STR)
        assert Switch(True).describe_io().emits == ListOf(STR)
        assert words("x").describe_io() == IO(emits=STR)
        assert numbers().describe_io() == IO(emits=INT)

    def test_outermost_constructor_is_recorded(self):
        child = PlainChild(c=5)
        assert child._init_params == ((), {"c": 5})
        assert child.a == 10

    def test_class_without_init(self):
        assert PlainSource().describe_io().is_unknown

    def test_init_signature_is_preserved(self):
        import inspect

        assert list(inspect.signature(Plain).parameters) == ["a", "b", "extra"]
        assert Plain.__init__.__name__ == "__init__"

    def test_running_is_unaffected(self):
        assert list((words("a b") | shout(suffix="?") | lengths())()) == [2, 2]
        assert list(split(field="t", set_as="w")([{"t": "a b"}])) == [
            {"t": "a b", "w": "a"},
            {"t": "a b", "w": "b"},
        ]


class TestComposites:
    def test_pipeline_from_source(self):
        pipe = words() | shout() | lengths()
        assert pipe.describe_io() == IO(emits=INT)

    def test_pipeline_of_segments_keeps_first_requirement(self):
        pipe = shout() | load(set_as="doc")
        sig = pipe.describe_io()
        assert sig.requires == (Requires(STR),)
        assert sig.emits == UNKNOWN  # set_as on a str: reported elsewhere

    def test_pipeline_composes_input_expressions(self):
        pipe = load(field="a", set_as="b") | split(field="c", set_as="d")
        sig = pipe.describe_io()
        assert sig.requires == (Requires(STR, "a", "field"), Assigns("b", "set_as"))
        assert sig.emits == With(With(INPUT, "b", DOC), "d", STR)

    def test_pipeline_passthrough(self):
        assert (words() | passthrough() | declared_filter()).describe_io().emits == STR

    def test_pipeline_with_unknown_stage(self):
        assert (words() | anything() | passthrough()).describe_io().emits == UNKNOWN

    def test_nested_pipeline(self):
        inner = shout() | lengths()
        assert Pipeline(words(), inner).describe_io() == IO(emits=INT)

    def test_script_emits_what_its_last_segment_does(self):
        script = Script([words() | shout(), numbers() | passthrough()])
        assert script.describe_io().emits == INT
        assert Script([]).describe_io().is_unknown
        assert Script([shout()]).describe_io() == shout().describe_io()

    def test_loop(self):
        loop = Loop(2, Script([words() | lengths()]))
        assert loop.describe_io().emits == INT

    def test_fork_is_the_union_of_branches(self):
        fork = ForkSegment([shout(), lengths()])
        assert fork.describe_io().emits == OneOf((STR, INT))

    def test_fork_with_passthrough_branch(self):
        fork = ForkSegment([passthrough(), load(set_as="doc")])
        emitted = fork.describe_io().emits
        assert emitted == OneOf((INPUT, With(INPUT, "doc", DOC)))
        pipe = declared_source() | fork
        out = pipe.describe_io().emits
        assert isinstance(out, OneOf)
        assert out.members[0] == DOC
        assert isinstance(out.members[1], Record)
        assert "doc" in out.members[1].fields


class TestDocExtractionSkipsDataParameter:
    def test_data_parameter_by_position(self):
        info = extract_component_info("load", load, "Field Segment")
        assert info is not None
        assert [p.name for p in info.parameters] == ["field", "encoding", "set_as"]
        info = extract_component_info("lengths", lengths, "Segment")
        assert info is not None
        assert info.parameters == []

    def test_source_keeps_its_first_parameter(self):
        info = extract_component_info("words", words, "Source")
        assert info is not None
        assert [p.name for p in info.parameters] == ["text", "sep"]

    def test_parameters_dict(self):
        assert list(extract_parameters_dict(load)) == ["encoding", "field", "set_as"]
        assert list(extract_parameters_dict(words)) == ["text", "sep"]


class TestConformanceMode:
    @staticmethod
    def _on(monkeypatch):
        from talkpipe.pipe import core

        monkeypatch.setattr(core, "_check_conformance", True)

    def test_off_by_default(self, monkeypatch):
        from talkpipe.pipe import core

        monkeypatch.setattr(core, "_check_conformance", False)

        @declare_io(emits=int)
        @source()
        def liar():
            yield "not an int"

        assert list(liar()()) == ["not an int"]

    def test_honest_components_pass(self, monkeypatch):
        self._on(monkeypatch)
        assert list((words("a b") | shout() | lengths())()) == [2, 2]
        (item,) = load(field="p", set_as="doc")([{"p": "x"}])
        assert item["doc"].content == "x"

    def test_lying_source_is_caught(self, monkeypatch):
        import pytest

        from talkpipe.pipe.core import SignatureConformanceError

        self._on(monkeypatch)

        @declare_io(emits=int)
        @source()
        def liar():
            yield "not an int"

        with pytest.raises(SignatureConformanceError, match=r"liar declares.*int"):
            list(liar()())

    def test_lying_segment_is_caught(self, monkeypatch):
        import pytest

        from talkpipe.pipe.core import SignatureConformanceError

        self._on(monkeypatch)

        @field_segment()
        def wrong(value: str) -> int:
            return value  # type: ignore[return-value]

        with pytest.raises(SignatureConformanceError):
            list(wrong()(["a"]))
        with pytest.raises(SignatureConformanceError):
            list(wrong(set_as="n")([{"a": 1}]))

    def test_metadata_and_unknown_are_not_checked(self, monkeypatch):
        from talkpipe.pipe.core import Metadata

        self._on(monkeypatch)

        @declare_io(emits=int)
        @source()
        def with_signal():
            yield 1
            yield Metadata(action="flush")

        assert len(list(with_signal()())) == 2
        assert list(anything()(["a", 1])) == ["a", 1]


class TestItemModelRoles:
    def test_extraction_result(self):
        from talkpipe.data.extraction import ExtractionResult
        from talkpipe.pipe.signature import FieldRole

        record = from_annotation(ExtractionResult)
        assert isinstance(record, Record)
        assert record.fields["content"].primary
        assert record.fields["content"].role is FieldRole.CONTENT
        assert {record.fields[n].role for n in ("source", "id", "title")} == {
            FieldRole.METADATA
        }
        assert record.open
        assert record.extensible

    def test_search_result_is_closed(self):
        from talkpipe.pipe.signature import FieldRole
        from talkpipe.search.abstract import SearchResult

        record = from_annotation(SearchResult)
        assert isinstance(record, Record)
        assert not record.extensible
        assert record.fields["document"].primary
        assert record.fields["score"].role is FieldRole.METADATA
        assert SearchResult(score=1.0, doc_id="a").document is None

    def test_dict_shapes(self):
        from talkpipe.data.email import EmailItem
        from talkpipe.data.rss import RssItem
        from talkpipe.data.text.chunking_units import ShingleDetail
        from talkpipe.pipe.signature import conforms

        rss = from_annotation(RssItem)
        assert isinstance(rss, Record)
        assert rss.py is dict
        assert rss.fields["summary"].primary
        email = from_annotation(EmailItem)
        assert isinstance(email, Record)
        assert "from" in email.fields
        assert email.fields["plain_text"].primary
        detail = from_annotation(ShingleDetail)
        assert conforms(
            {"text": "t", "first_paragraph": 0, "last_paragraph": 1}, detail
        )

    def test_llm_answer_models(self):
        from talkpipe.llm.chat import LlmBinaryAnswer, LlmExtractTerms, LlmScore

        for model, primary in (
            (LlmScore.Score, "score"),
            (LlmExtractTerms.Terms, "terms"),
            (LlmBinaryAnswer.Answer, "answer"),
        ):
            record = from_annotation(model)
            assert isinstance(record, Record)
            assert record.fields[primary].primary
