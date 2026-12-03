"""``"<content>"``: a parameter value that stands for the primary content of
what the previous step emits, resolved when the pipeline is put together.

Covered for both DSLs: each way it resolves, each way it cannot (in every
``type_check`` mode, because the marker is an instruction and not a check),
and the guard against running a segment that still holds it.
"""

import warnings
from collections.abc import Iterable, Iterator
from typing import Annotated, Any, ClassVar, TypedDict

import pytest
from pydantic import BaseModel, ConfigDict

from talkpipe.app.workbench.reference_api import _type_diagnostics
from talkpipe.chatterlang import compiler, register_segment, register_source
from talkpipe.chatterlang.compiler import CompileError
from talkpipe.chatterlang.inference import infer_chain, infer_script
from talkpipe.chatterlang.parsers import parse_for_analysis, script_parser
from talkpipe.llm.chat import LLMPrompt
from talkpipe.pipe import core
from talkpipe.pipe.core import (
    AbstractSegment,
    Pipeline,
    PipeTypeError,
    PipeTypeWarning,
    field_segment,
    segment,
    source,
    suspend_type_checks,
)
from talkpipe.pipe.io import echo
from talkpipe.pipe.math import GT, arange
from talkpipe.pipe.signature import (
    CONTENT,
    INPUT,
    IO,
    STR,
    UNKNOWN,
    Content,
    ContentUnresolved,
    ListOf,
    MapOf,
    Meta,
    content_as_text,
    content_path,
    declare_io,
    from_annotation,
    need,
    union,
)
from talkpipe.util.config import reset_config
from talkpipe.util.data_manipulation import extract_property

MODES = ["warn", "error", "off"]


@pytest.fixture(params=MODES)
def any_mode(request, monkeypatch):
    """Every test that takes this runs once per ``type_check`` mode."""
    monkeypatch.setenv("TALKPIPE_type_check", request.param)
    reset_config()
    yield request.param
    monkeypatch.undo()
    reset_config()


class CmDoc(BaseModel):
    model_config = ConfigDict(extra="allow")
    content: Annotated[str, Content(primary=True)]
    source: Annotated[str, Meta()]


class CmPage(BaseModel):
    content: Annotated[str, Content(primary=True)]


class CmNote(TypedDict):
    body: Annotated[str, Content(primary=True)]


class CmRow(TypedDict):
    title: str
    link: str


DOC = from_annotation(CmDoc)
ROW = from_annotation(CmRow)


@register_source("cmDocs")
@source()
def cm_docs() -> Iterator[CmDoc]:
    yield CmDoc(content="hello", source="s")


@register_source("cmRows")
@source()
def cm_rows() -> Iterator[CmRow]:
    yield {"title": "t", "link": "l"}


@register_source("cmEither")
@source()
def cm_either() -> Iterator[CmDoc | CmPage]:
    yield CmDoc(content="hello", source="s")
    yield CmPage(content="page")


@register_source("cmMixed")
@source()
def cm_mixed() -> Iterator[CmDoc | str]:
    yield CmDoc(content="hello", source="s")


@register_source("cmOpaque")
@source()
def cm_opaque():
    yield CmDoc(content="hello", source="s")


@register_segment("cmUpper")
@field_segment()
def cm_upper(text: str) -> str:
    return text.upper()


@register_segment("cmJoin")
@declare_io(lambda p: IO((need(p, "left", STR), need(p, "right", STR)), STR))
@segment()
def cm_join(
    items: Iterable[Any], left: str, right: str = "_", sep: str = "+"
) -> Iterator[str]:
    for item in items:
        yield extract_property(item, left) + sep + extract_property(item, right)


@register_segment("cmPlain")
class CmPlain(AbstractSegment[Any, Any]):
    """Declares nothing, so ``field`` is not known to be a path."""

    def __init__(self, field: str | None = None):
        super().__init__()
        self.field = field

    def transform(self, input_iter):
        yield from input_iter


@register_segment("cmPicky")
@declare_io(lambda p: IO((need(p, "where"),), STR))
class CmPicky(AbstractSegment[Any, Any]):
    """Declares ``where`` as a path, but works it into state of its own when
    constructed: it cannot be re-pointed afterwards."""

    built: ClassVar[list[str]] = []

    def __init__(self, where: str = "_"):
        super().__init__()
        CmPicky.built.append(where)
        self._read = lambda item: extract_property(item, where)

    def transform(self, input_iter):
        for item in input_iter:
            yield str(self._read(item))


def run(script: str) -> list[Any]:
    return list(compiler.compile(script)())


def stage(script: str, name: str = "cmUpper"):
    result = infer_script(parse_for_analysis(script))
    return result, next(s for s in result.stages if s.name == name)


# --------------------------------------------------------------------------
# The rule
# --------------------------------------------------------------------------


class TestRule:
    """``content_path``: what the marker stands for, given the upstream type."""

    SIGNATURE = IO((need({"field": CONTENT}, "field"),))  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("upstream", "path"),
        [
            (DOC, "content"),
            (from_annotation(CmNote), "body"),
            (from_annotation(CmDoc | CmPage), "content"),
            (STR, "_"),
            (ListOf(STR), "_"),
            (from_annotation(str | int), "_"),
        ],
    )
    def test_resolves(self, upstream, path):
        assert content_path(upstream, self.SIGNATURE, "field", "seg") == path

    @pytest.mark.parametrize(
        ("upstream", "why"),
        [
            (ROW, "no primary content field"),
            (union(DOC, STR), "different places"),
            (union(DOC, from_annotation(CmNote)), "different places"),
            (MapOf(STR), "not declared"),
            (UNKNOWN, "does not declare its output"),
            (INPUT, "does not declare its output"),
        ],
    )
    def test_cannot_resolve(self, upstream, why):
        with pytest.raises(ContentUnresolved) as raised:
            content_path(upstream, self.SIGNATURE, "field", "seg")
        message = str(raised.value)
        assert message.startswith('seg: field="<content>" could not be resolved')
        assert why in message
        assert 'explicitly instead (field="...")' in message

    def test_a_parameter_that_is_not_a_path_keeps_the_text(self):
        assert content_path(DOC, self.SIGNATURE, "other", "seg") is None
        assert content_path(DOC, IO(), "field", "seg") is None
        assert "other is not declared" in content_as_text(self.SIGNATURE, "other")
        assert "does not declare its input" in content_as_text(IO(), "field")

    def test_no_field_path_spells_the_marker(self):
        # Not an attribute, a pydantic field or a TypedDict key. Only a
        # dictionary key could be spelled this way, and "_.<content>" still
        # reads it.
        assert not CONTENT.isidentifier()
        item = {CONTENT: "v"}
        assert extract_property(item, "_." + CONTENT) == "v"


# --------------------------------------------------------------------------
# ChatterLang
# --------------------------------------------------------------------------


class TestChatterLangResolves:
    @pytest.mark.parametrize(
        ("script", "expected"),
        [
            ('INPUT FROM cmDocs | cmUpper[field="<content>"]', ["HELLO"]),
            ('INPUT FROM echo[data="a,b"] | cmUpper[field="<content>"]', ["A", "B"]),
            ('INPUT FROM "a" | cmUpper[field="<content>"]', ["A"]),
            ('INPUT FROM cmEither | cmUpper[field="<content>"]', ["HELLO", "PAGE"]),
            # each step resolves against the step before it
            (
                (
                    'INPUT FROM cmDocs | cmUpper[field="<content>"]'
                    ' | cmUpper[field="<content>"]'
                ),
                ["HELLO"],
            ),
            ('CONST F = "<content>"; INPUT FROM cmDocs | cmUpper[field=F]', ["HELLO"]),
            # every path parameter of a segment, not only one called "field"
            (
                'INPUT FROM cmDocs | cmJoin[left="<content>", right="source"]',
                ["hello+s"],
            ),
            ('INPUT FROM cmDocs | cmPicky[where="<content>"]', ["hello"]),
            (
                'INPUT FROM cmDocs | @d; INPUT FROM @d | cmUpper[field="<content>"]',
                None,
            ),
            ('INPUT FROM cmDocs | fork(cmUpper[field="<content>"])', ["HELLO"]),
            ('INPUT FROM cmDocs -> pool; pool -> cmUpper[field="<content>"]', None),
            (
                (
                    "INPUT FROM cmDocs | @d; LOOP 2 TIMES "
                    '{ INPUT FROM @d | cmUpper[field="<content>"] }'
                ),
                ["HELLO"],
            ),
        ],
    )
    def test_in_every_mode(self, any_mode, script, expected):
        with warnings.catch_warnings():
            warnings.simplefilter("error", PipeTypeWarning)
            compiled = compiler.compile(script)
        if expected is not None:
            assert list(compiled()) == expected

    def test_set_as_keeps_the_item(self, any_mode):
        (item,) = run('INPUT FROM cmDocs | cmUpper[field="<content>", set_as="loud"]')
        assert (item.content, item.loud) == ("hello", "HELLO")

    def test_the_constructor_is_given_the_resolved_path(self):
        CmPicky.built.clear()
        compiler.compile('INPUT FROM cmDocs | cmPicky[where="<content>"]')
        assert CmPicky.built == ["content"]

    def test_the_parsed_script_is_left_alone(self):
        parsed = script_parser.parse('INPUT FROM cmDocs | cmUpper[field="<content>"]')
        first = compiler.compile(parsed)
        assert parsed.pipelines[0].transforms[0].params == {"field": CONTENT}
        assert list(first()) == list(compiler.compile(parsed)()) == ["HELLO"]

    def test_with_the_type_check_suspended(self):
        with suspend_type_checks():
            compiled = compiler.compile(
                'INPUT FROM cmDocs | cmUpper[field="<content>"]'
            )
        assert list(compiled()) == ["HELLO"]

    def test_a_source_has_no_previous_step_so_the_text_is_data(self, any_mode):
        assert run('INPUT FROM echo[data="<content>"]') == ["<content>"]

    def test_not_a_default(self, any_mode):
        # without the marker a segment still receives the whole item
        (item,) = run("INPUT FROM cmDocs | cmPlain")
        assert isinstance(item, CmDoc)


UNRESOLVABLE = [
    ('INPUT FROM cmRows | cmUpper[field="<content>"]', "no primary content field"),
    ('INPUT FROM cmMixed | cmUpper[field="<content>"]', "different places"),
    ('INPUT FROM cmOpaque | cmUpper[field="<content>"]', "does not declare"),
    (
        'INPUT FROM cmDocs | lambda[expression="item"] | cmUpper[field="<content>"]',
        "does not declare",
    ),
    ('| cmUpper[field="<content>"]', "there is no previous step"),
    ('INPUT FROM @never | cmUpper[field="<content>"]', "does not declare"),
    ('INPUT FROM cmDocs | fork(cmPlain, cmUpper) | cmUpper[field="<content>"]', ""),
    (
        (
            "INPUT FROM cmDocs | @d; LOOP 2 TIMES "
            '{ INPUT FROM @d | cmUpper[field="<content>"] | @d }'
        ),
        "on a later one",
    ),
]


class TestChatterLangErrors:
    @pytest.mark.parametrize(("script", "why"), UNRESOLVABLE)
    def test_in_every_mode(self, any_mode, script, why):
        CmPicky.built.clear()
        with pytest.raises(CompileError) as raised:
            compiler.compile("INPUT FROM cmDocs | cmPicky | print;\n" + script)
        error = raised.value
        message = str(error)
        assert error.kind == "type"
        assert error.line == 2
        assert error.bad_name == "cmUpper"
        assert f"ChatterLang, line 2, column {error.column}: {error.bad_name}: " in (
            message
        )
        assert '="<content>" could not be resolved' in message
        assert why in message
        # nothing was constructed
        assert CmPicky.built == []

    def test_it_says_what_the_previous_step_emits(self):
        with pytest.raises(CompileError) as raised:
            compiler.compile('INPUT FROM cmRows | cmUpper[field="<content>"]')
        message = str(raised.value)
        assert "the previous step emits CmRow {title: str, link: str}" in message
        assert 'Name the field explicitly instead (field="...")' in message
        assert (raised.value.line, raised.value.column) == (1, 21)

    def test_a_pipeline_compiled_on_its_own_is_rejected(self, any_mode):
        # there is no script to resolve it in, and nothing is constructed
        # to look up a field called "<content>"
        parsed = script_parser.parse('INPUT FROM cmDocs | cmUpper[field="<content>"]')
        with pytest.raises(CompileError, match="could not be resolved") as raised:
            compiler.compile(parsed.pipelines[0], core.RuntimeComponent())
        assert raised.value.kind == "type"


PLAIN_TEXT = [
    # a declared segment, a parameter that is not a path
    (
        'INPUT FROM cmDocs | cmJoin[left="content", right="source", sep="<content>"]',
        ["hello<content>s"],
        'cmJoin: sep="<content>" is passed as plain text',
    ),
    # a segment that declares nothing
    (
        'INPUT FROM echo[data="a"] | cmPlain[field="<content>"]',
        ["a"],
        (
            'cmPlain: field="<content>" is passed as plain text, not as the previous '
            "step's content: the component does not declare its input."
        ),
    ),
    # beside a path parameter, which is resolved as usual
    (
        'INPUT FROM cmDocs | cmJoin[left="<content>", right="source", sep="<content>"]',
        ["hello<content>s"],
        "sep is not declared as a parameter that names a field",
    ),
]


class TestPlainText:
    """The text ``<content>`` for anything but a path parameter is the value
    it has always been. The type check says so; nothing is ever raised."""

    @pytest.mark.parametrize(("script", "expected", "said"), PLAIN_TEXT)
    def test_chatterlang(self, any_mode, script, expected, said):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            compiled = compiler.compile(script)
        assert list(compiled()) == expected
        messages = [str(w.message) for w in caught if w.category is PipeTypeWarning]
        if any_mode == "off":
            assert messages == []
        else:
            (message,) = messages
            assert message.startswith("ChatterLang, line 1, column ")
            assert said in message

    def test_chatterlang_constructs_with_the_text(self, any_mode):
        CmPicky.built.clear()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", PipeTypeWarning)
            compiler.compile('INPUT FROM "a" | cmPlain[field=["<content>"]] | print')
            parsed = script_parser.parse('| cmJoin[left="_", sep="<content>"]')
            alone = compiler.compile(parsed.pipelines[0], core.RuntimeComponent())
        assert list(alone(["a"])) == ["a<content>a"]

    def test_inference_and_lint(self):
        script = 'INPUT FROM cmDocs\n| cmJoin[left="content", right="source", sep="<content>"]'
        result, found = stage(script, "cmJoin")
        (issue,) = result.plain_content
        assert result.issues == [issue]
        assert result.mismatches == result.unresolved == []
        assert (issue.severity, issue.param) == ("possible", "sep")
        assert (issue.line, issue.column) == (2, 3)
        assert (found.emits, found.resolved) == (STR, None)
        (diagnostic,) = _type_diagnostics(parse_for_analysis(script))
        assert diagnostic["severity"] == "warning"
        (issue,) = infer_chain([cm_docs, (CmPlain, {"field": CONTENT})]).issues
        assert issue.severity == "possible"

    def test_pipe_api(self, any_mode):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            joined = cm_docs() | cm_join(left=CONTENT, right="source", sep=CONTENT)
            plain = CmPlain(field=CONTENT)
            passed = echo(data="a") | plain
        assert list(joined()) == ["hello<content>s"]
        assert (list(passed()), plain.field) == (["a"], CONTENT)
        messages = [str(w.message) for w in caught if w.category is PipeTypeWarning]
        if any_mode == "off":
            assert messages == []
        else:
            assert len(messages) == 2
            assert 'cm_join: sep="<content>" is passed as plain text' in messages[0]
            assert "does not declare its input" in messages[1]
            assert caught[0].filename == __file__

    def test_pipe_api_on_its_own(self, any_mode):
        with warnings.catch_warnings():
            warnings.simplefilter("error", PipeTypeWarning)
            alone = cm_join(left="a", right="a", sep=CONTENT)
            assert list(alone([{"a": "b"}])) == ["b<content>b"]
            assert list(CmPlain(field=CONTENT)(["a"])) == ["a"]


class TestInference:
    def test_typed_as_if_the_path_had_been_written(self):
        marked, found = stage('INPUT FROM cmDocs | cmUpper[field="<content>"]')
        written, same = stage('INPUT FROM cmDocs | cmUpper[field="content"]')
        assert marked.issues == written.issues == []
        assert (found.emits, found.signature) == (same.emits, same.signature)
        assert marked.output == STR
        assert found.resolved == {"field": "content"}
        assert same.resolved is None

    def test_the_whole_item(self):
        result, found = stage('INPUT FROM "a" | cmUpper[field="<content>"]')
        assert result.issues == []
        assert found.resolved == {"field": "_"}

    def test_no_spurious_mismatch(self):
        # read literally, the path "<content>" does not exist in a CmPage
        result, found = stage('INPUT FROM cmEither | cmUpper[field="<content>"]')
        assert result.issues == []
        assert found.emits == STR

    def test_set_as(self):
        result, _ = stage(
            'INPUT FROM cmDocs | cmUpper[field="<content>", set_as="loud"]'
        )
        assert result.issues == []
        assert result.output.fields["loud"].type == STR  # type: ignore[attr-defined]

    def test_unresolved_is_an_issue_and_the_stage_is_unknown(self):
        result, found = stage('INPUT FROM cmRows\n| cmUpper[field="<content>"] | print')
        (issue,) = result.unresolved
        assert result.mismatches == [issue]
        assert (issue.component, issue.line, issue.column) == ("cmUpper", 2, 3)
        assert found.emits == UNKNOWN
        assert found.resolved is None
        assert result.output == UNKNOWN

    def test_chain(self):
        result = infer_chain([cm_docs, (cm_upper, {"field": CONTENT})])
        assert result.issues == []
        assert result.output == STR
        assert result.stages[1].resolved == {"field": "content"}
        (issue,) = infer_chain([cm_rows, (cm_upper, {"field": CONTENT})]).issues
        assert "could not be resolved" in issue.message

    def test_lint_marks_it_an_error(self):
        parsed = parse_for_analysis('INPUT FROM cmRows | cmUpper[field="<content>"]')
        (diagnostic,) = _type_diagnostics(parsed)
        assert diagnostic["severity"] == "error"
        parsed = parse_for_analysis('INPUT FROM cmDocs | cmUpper[field="<content>"]')
        assert _type_diagnostics(parsed) == []


# --------------------------------------------------------------------------
# The pipe API
# --------------------------------------------------------------------------


class TestPipeApiResolves:
    def test_a_record(self, any_mode):
        upper = cm_upper(field=CONTENT)
        pipeline = cm_docs() | upper
        assert upper.field == "content"
        assert list(pipeline()) == ["HELLO"]
        assert upper.describe_io() == cm_upper(field="content").describe_io()
        assert pipeline.describe_io().emits == STR

    def test_a_scalar_is_the_whole_item(self, any_mode):
        assert list((echo(data="a,b") | cm_upper(field=CONTENT))()) == ["A", "B"]

    def test_a_union_that_agrees(self, any_mode):
        assert list((cm_either() | cm_upper(field=CONTENT))()) == ["HELLO", "PAGE"]

    def test_after_a_pipeline_and_before_one(self, any_mode):
        tail = cm_upper(field=CONTENT) | cm_upper(field=CONTENT)
        with pytest.raises(PipeTypeError, match="has not been resolved"):
            list(tail(["a"]))
        pipeline = (cm_docs() | cm_upper(field=CONTENT, set_as="loud")) | tail
        assert list(pipeline()) == ["HELLO"]

    def test_set_as_keeps_the_item(self, any_mode):
        (item,) = (cm_docs() | cm_upper(field=CONTENT, set_as="loud"))()
        assert (item.content, item.loud) == ("hello", "HELLO")

    def test_a_keyword_of_a_function_segment(self, any_mode):
        pipeline = cm_docs() | cm_join(left=CONTENT, right="source", sep="-")
        assert list(pipeline()) == ["hello-s"]

    def test_class_based_segments_that_list_the_attribute(self, any_mode):
        assert list((arange(lower=0, upper=3) | GT(CONTENT, 0))()) == [1, 2]
        assert list((arange(lower=0, upper=3) | GT(field=CONTENT, n=1))()) == [2]
        assert LLMPrompt._path_params == ("field",)

    def test_the_constructor_is_not_run_again(self):
        constructed = []

        class Counted(core.AbstractFieldSegment[Any, Any]):
            def __init__(self, field=None):
                super().__init__(field=field)
                constructed.append(field)

            def process_value(self, value):
                return value

        pipeline = cm_docs() | Counted(field=CONTENT)
        assert constructed == [CONTENT]
        assert list(pipeline()) == ["hello"]

    def test_no_warning_and_no_check_of_the_literal_marker(self):
        with warnings.catch_warnings():
            warnings.simplefilter("error", PipeTypeWarning)
            cm_either() | cm_upper(field=CONTENT)

    def test_not_a_default(self, any_mode):
        (item,) = (cm_docs() | CmPlain())()
        assert isinstance(item, CmDoc)
        assert cm_upper().field is None


class TestPipeApiErrors:
    @pytest.mark.parametrize(
        ("build", "why"),
        [
            (lambda: cm_rows() | cm_upper(field=CONTENT), "no primary content field"),
            (lambda: cm_mixed() | cm_upper(field=CONTENT), "different places"),
            (lambda: cm_opaque() | cm_upper(field=CONTENT), "does not declare"),
            (
                lambda: cm_docs() | CmPlain() | cm_upper(field=CONTENT),
                "does not declare",
            ),
            # a path parameter, but one the segment cannot change once built
            (lambda: cm_docs() | CmPicky(where=CONTENT), 'explicitly instead: where="'),
            (
                lambda: cm_docs() | cm_join(CONTENT),
                'explicitly instead: left="content"',
            ),
        ],
    )
    def test_in_every_mode(self, any_mode, build, why):
        with pytest.raises(PipeTypeError) as raised:
            build()
        message = str(raised.value)
        assert '="<content>"' in message
        assert why in message

    def test_it_names_the_segment_and_what_it_receives(self):
        with pytest.raises(PipeTypeError) as raised:
            cm_rows() | cm_upper(field=CONTENT)
        assert str(raised.value) == (
            'cm_upper: field="<content>" could not be resolved: the previous step '
            "emits CmRow {title: str, link: str}, which has no primary content "
            'field. Name the field explicitly instead (field="...").'
        )

    @pytest.mark.parametrize(
        "execute",
        [
            lambda: cm_upper(field=CONTENT)(["a"]),
            lambda: cm_upper(field=CONTENT).as_function(single_in=True)("a"),
            lambda: list(Pipeline(cm_docs(), cm_upper(field=CONTENT))()),
            lambda: cm_join(left=CONTENT)([{"a": "b"}]),
            lambda: GT(CONTENT, 0)([1]),
        ],
    )
    def test_a_segment_still_holding_the_marker_does_not_run(self, any_mode, execute):
        with pytest.raises(PipeTypeError, match="has not been resolved") as raised:
            execute()
        assert "must name the field explicitly" in str(raised.value)


class TestConformance:
    """The declared output is checked against the resolved path."""

    @pytest.fixture(autouse=True)
    def _conformance(self, monkeypatch):
        monkeypatch.setattr(core, "_check_conformance", True)

    def test_both_dsls(self):
        script = 'INPUT FROM cmDocs | cmUpper[field="<content>", set_as="loud"]'
        (item,) = run(script)
        assert item.loud == "HELLO"
        (item,) = (cm_docs() | cm_upper(field=CONTENT, set_as="loud"))()
        assert item.loud == "HELLO"
        assert run('INPUT FROM cmEither | cmUpper[field="<content>"]') == [
            "HELLO",
            "PAGE",
        ]
        assert list((echo(data="a") | cm_upper(field=CONTENT))()) == ["A"]
