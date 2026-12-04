"""Type inference over chains and parsed ChatterLang scripts."""

from collections.abc import Iterable, Iterator
from typing import Annotated, TypedDict

import pytest
from pydantic import BaseModel, ConfigDict

from talkpipe.chatterlang import register_segment, register_source
from talkpipe.chatterlang.inference import infer_chain, infer_script
from talkpipe.chatterlang.parsers import (
    SegmentNode,
    parse_for_analysis,
    script_parser,
)
from talkpipe.pipe.core import field_segment, segment, source
from talkpipe.pipe.signature import (
    INPUT,
    INT,
    STR,
    UNKNOWN,
    Content,
    ListOf,
    Meta,
    OneOf,
    Record,
    declare_io,
    from_annotation,
    same,
)


class TiDoc(BaseModel):
    model_config = ConfigDict(extra="allow")
    content: Annotated[str, Content(primary=True)]
    source: Annotated[str, Meta()]


class TiHit(BaseModel):
    score: float
    doc_id: str


class TiRow(TypedDict):
    title: str
    link: str


DOC = from_annotation(TiDoc)
HIT = from_annotation(TiHit)
ROW = from_annotation(TiRow)


@register_source("tiWords")
@source()
def ti_words(data: str = "a b") -> Iterator[str]:
    yield from data.split()


@register_source("tiRows")
@declare_io(emits=TiRow)
@source()
def ti_rows():
    yield {"title": "t", "link": "l"}


@register_source("tiHits")
@source()
def ti_hits() -> Iterator[TiHit]:
    yield TiHit(score=1.0, doc_id="a")


@register_segment("tiLoad")
@field_segment()
def ti_load(path: str, encoding: str = "utf-8") -> TiDoc:
    return TiDoc(content=path, source=path)


@register_segment("tiSummarize")
@field_segment()
def ti_summarize(text: str, model: str = "m") -> str:
    return text[:1]


@register_segment("tiCount")
@segment()
def ti_count(items: Iterable[str]) -> Iterator[int]:
    for item in items:
        yield len(item)


@register_segment("tiKeep")
@declare_io(same())
@segment()
def ti_keep(items, n: int = 1):
    yield from items


@register_segment("tiWrap")
@declare_io(emits=ListOf(INPUT))
@segment()
def ti_wrap(items):
    yield list(items)


@register_segment("tiOpaque")
@segment()
def ti_opaque(items):
    yield from items


def infer(text: str, **kwargs):
    return infer_script(script_parser.parse(text), **kwargs)


class TestChain:
    def test_types_along_a_chain(self):
        result = infer_chain([ti_words, (ti_load, {"set_as": "doc"})])
        assert [s.kind for s in result.stages] == ["source", "segment"]
        assert result.stages[0].emits == STR
        # set_as on a str: reported, and the type carries on as unknown
        assert [i.severity for i in result.issues] == ["mismatch"]
        assert result.output == UNKNOWN

    def test_segments_only_with_input_type(self):
        result = infer_chain([(ti_summarize, {"field": "content"})], input_type=DOC)
        assert result.issues == []
        assert result.output == STR

    def test_names(self):
        result = infer_chain([ti_count], input_type=INT, names=["count"])
        assert result.issues[0].component == "count"
        assert "count needs str" in result.issues[0].message

    def test_default_name_is_the_function(self):
        result = infer_chain([ti_count], input_type=INT)
        assert result.issues[0].component == "ti_count"


class TestScript:
    def test_happy_path(self):
        result = infer('INPUT FROM tiWords | tiLoad | tiSummarize[field="content"]')
        assert result.issues == []
        assert [s.name for s in result.stages] == ["tiWords", "tiLoad", "tiSummarize"]
        assert [s.emits for s in result.stages] == [STR, DOC, STR]
        assert result.output == STR

    def test_set_as_adds_a_field(self):
        result = infer(
            'INPUT FROM tiWords | tiLoad | tiSummarize[field="content", set_as="sum"]'
        )
        assert result.issues == []
        assert isinstance(result.output, Record)
        assert result.output.fields["sum"].type == STR
        assert result.output.name == "TiDoc"

    def test_set_as_on_a_string_is_located(self):
        result = infer('INPUT FROM tiWords\n  | tiSummarize[set_as="sum"]')
        (issue,) = result.issues
        assert issue.severity == "mismatch"
        assert issue.component == "tiSummarize"
        assert issue.param == "set_as"
        assert (issue.line, issue.column) == (2, 5)
        assert result.mismatches == [issue]

    def test_set_as_on_a_closed_model(self):
        result = infer('INPUT FROM tiHits | tiSummarize[field="doc_id", set_as="s"]')
        (issue,) = result.issues
        assert "TiHit" in issue.message

    def test_missing_field_on_closed_record(self):
        result = infer('INPUT FROM tiRows | tiSummarize[field="body"]')
        (issue,) = result.issues
        assert issue.param == "field"
        assert "'body'" in issue.message

    def test_wrong_type(self):
        result = infer("INPUT FROM tiWords | tiCount | tiCount")
        (issue,) = result.issues
        assert (issue.line, issue.column) == (1, 32)
        assert "needs str" in issue.message

    def test_unknown_components_are_silent(self):
        result = infer('INPUT FROM tiWords | tiOpaque | tiSummarize[set_as="x"]')
        assert result.issues == []
        result = infer('INPUT FROM tiWords | noSuchSegment | tiSummarize[set_as="x"]')
        assert result.issues == []
        result = infer('INPUT FROM noSuchSource | tiSummarize[set_as="x"]')
        assert result.issues == []

    def test_passthrough_keeps_the_type(self):
        result = infer("INPUT FROM tiWords | tiKeep[n=2] | tiCount")
        assert result.issues == []
        assert result.output == INT

    def test_literal_input_is_a_string(self):
        result = infer('INPUT FROM "some text" | tiSummarize[set_as="x"]')
        assert len(result.issues) == 1
        assert result.stages[0].emits == STR

    def test_no_source_uses_the_given_input_type(self):
        assert infer("| tiCount").issues == []
        assert len(infer("| tiCount", input_type=DOC).issues) == 1
        assert infer('| tiSummarize[field="content"]', input_type=DOC).output == STR


class TestConstants:
    def test_script_constant(self):
        result = infer('CONST F = "body"; INPUT FROM tiRows | tiSummarize[field=F]')
        assert len(result.issues) == 1
        result = infer('CONST F = "title"; INPUT FROM tiRows | tiSummarize[field=F]')
        assert result.issues == []

    def test_runtime_constant(self):
        text = "INPUT FROM tiRows | tiSummarize[field=F]"
        assert len(infer(text, constants={"F": "body"}).issues) == 1
        assert infer(text, constants={"F": "title"}).issues == []

    def test_unknown_constant_leaves_the_component_unknown(self):
        result = infer("INPUT FROM tiRows | tiSummarize[field=F] | tiCount")
        assert result.issues == []
        assert result.stages[1].emits == UNKNOWN

    def test_unconfigured_key_is_an_unknown_value(self):
        text = "INPUT FROM tiRows | tiSummarize[field=$ti_no_such_key] | tiCount"
        result = infer_script(parse_for_analysis(text))
        assert result.issues == []
        assert result.stages[1].emits == UNKNOWN
        text = 'INPUT FROM tiRows | tiSummarize[field="body", model=$ti_no_such_key]'
        assert len(infer_script(parse_for_analysis(text)).issues) == 1

    def test_unresolved_parameter_the_signature_ignores(self):
        result = infer('INPUT FROM tiRows | tiSummarize[field="title", model=M]')
        assert result.issues == []
        assert result.output == STR


class TestVariables:
    def test_variable_carries_the_type_across_pipelines(self):
        result = infer(
            "INPUT FROM tiWords | tiLoad | @docs; "
            'INPUT FROM @docs | tiSummarize[field="content"]'
        )
        assert result.issues == []
        assert result.variables == {"docs": DOC}
        assert result.output == STR

    def test_variable_mismatch_is_found(self):
        result = infer("INPUT FROM tiWords | tiCount | @n; INPUT FROM @n | tiCount")
        assert len(result.issues) == 1

    def test_unset_variable_is_unknown(self):
        assert infer("INPUT FROM @preloaded | tiCount").issues == []

    def test_preset_variable(self):
        result = infer("INPUT FROM @v | tiCount", variables={"v": INT})
        assert len(result.issues) == 1

    def test_accum_appends_to_a_variable(self):
        result = infer(
            'INPUT FROM tiWords | accum[variable="all"]; '
            "INPUT FROM tiHits | accum[variable=@all]; "
            "INPUT FROM @all | tiKeep"
        )
        assert result.issues == []
        assert result.variables["all"] == OneOf((STR, HIT))
        assert result.output == OneOf((STR, HIT))

    def test_only_the_last_pipeline_is_the_output(self):
        assert infer("INPUT FROM tiWords; INPUT FROM tiHits").output == HIT


class TestForks:
    def test_inline_fork_is_a_union(self):
        result = infer("INPUT FROM tiWords | fork(tiCount, tiKeep)")
        assert result.issues == []
        assert result.output == OneOf((INT, STR))

    def test_fork_branches_are_checked(self):
        result = infer("INPUT FROM tiWords | tiCount | fork(tiCount, tiKeep)")
        assert len(result.issues) == 1

    def test_fork_branch_with_its_own_source(self):
        result = infer("INPUT FROM tiWords | fork(INPUT FROM tiHits | tiKeep, tiCount)")
        assert result.issues == []
        assert result.output == OneOf((HIT, INT))

    def test_arrow_fork(self):
        result = infer(
            "INPUT FROM tiWords -> pool; INPUT FROM tiHits -> pool; pool -> tiCount"
        )
        # one producer fits, the other does not: possible, not a mismatch
        (issue,) = result.issues
        assert issue.severity == "possible"

    def test_arrow_fork_consumer_before_producer(self):
        result = infer("pool -> tiCount; INPUT FROM tiHits -> pool")
        (issue,) = result.issues
        assert issue.severity == "mismatch"

    def test_arrow_fork_without_producer_is_unknown(self):
        assert infer("pool -> tiCount").issues == []


class TestLoops:
    def test_loop_body_is_checked_once(self):
        result = infer("LOOP 3 TIMES { INPUT FROM tiWords | tiCount | tiCount }")
        assert len(result.issues) == 1
        assert [s.name for s in result.stages] == ["tiWords", "tiCount", "tiCount"]

    def test_variable_stable_across_iterations(self):
        result = infer(
            "INPUT FROM tiWords | @x; LOOP 2 TIMES { INPUT FROM @x | tiKeep | @x }"
        )
        assert result.issues == []
        assert result.variables["x"] == STR

    def test_variable_changing_across_iterations_is_widened(self):
        result = infer(
            "INPUT FROM tiWords | @x; LOOP 2 TIMES { INPUT FROM @x | tiWrap | @x }"
        )
        # str, then list[str], then list[list[str]]: never settles
        assert result.variables["x"] == UNKNOWN

    def test_second_iteration_mismatch_is_found(self):
        result = infer(
            "INPUT FROM tiWords | @x; LOOP 2 TIMES { INPUT FROM @x | tiCount | @x }"
        )
        # iteration 1: str -> int, fine. iteration 2: int -> tiCount, mismatch.
        assert len(result.issues) == 1
        assert result.variables["x"] == INT


class TestPositions:
    def test_nodes_carry_one_based_positions(self):
        script = script_parser.parse('INPUT FROM tiWords[data="x"]\n| tiCount')
        pipeline = script.pipelines[0]
        assert pipeline.input_node.pos == (1, 12)
        assert pipeline.transforms[0].pos == (2, 3)

    def test_position_is_not_part_of_equality(self):
        script = script_parser.parse("| tiCount")
        node = script.pipelines[0].transforms[0]
        assert node == SegmentNode(node.operation, {})
        assert SegmentNode(node.operation, {}).pos is None

    @pytest.mark.parametrize("text", ["| tiCount", "INPUT FROM tiWords | tiCount"])
    def test_hand_built_nodes_have_no_position(self, text):
        script = script_parser.parse(text)
        for pipeline in script.pipelines:
            for node in pipeline.transforms:
                node.pos = None
        result = infer_script(script, input_type=INT)
        for issue in result.issues:
            assert issue.line is None


class TestRagAnswerSegments:
    """The RAG answer segments keep what they retrieve on the item, so they
    need a dictionary (or object) item even when content_field is the whole
    item; a plain string fails at run time."""

    @pytest.mark.parametrize("name", ["ragToText", "ragToBinaryAnswer", "ragToScore"])
    def test_a_string_item_is_a_mismatch(self, name):
        result = infer(
            f'INPUT FROM echo[data="q"] | {name}[path="./db", content_field="_"]'
        )
        assert [issue.component for issue in result.mismatches] == [name]
        # no parameter to drop: the component always stores on the item
        assert "drop the parameter" not in result.mismatches[0].message

    def test_a_wrapped_question_fits(self):
        result = infer(
            'INPUT FROM echo[data="q"] | toDict[field_list="_:text"] '
            '| ragToText[path="./db", content_field="text"]'
        )
        assert result.mismatches == []
