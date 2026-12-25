"""Type checking when a pipeline is put together: ChatterLang and ``|``.

A definite mismatch between declared components warns by default, raises
with ``type_check = error`` and is silent with ``off``. Anything undeclared
is never reported.
"""

import warnings
from collections.abc import Iterable
from typing import Annotated, Any

import pytest

from talkpipe.chatterlang import compiler, registry
from talkpipe.chatterlang.inference import infer_script
from talkpipe.chatterlang.parsers import parse_for_analysis
from talkpipe.pipe import core
from talkpipe.pipe.core import PipeTypeError, PipeTypeWarning, type_check_mode
from talkpipe.pipe.io import echo
from talkpipe.pipe.math import arange, scale
from talkpipe.util.config import reset_config

SET_AS_ON_STRING = 'INPUT FROM echo[data="a,b"]\n| llmPrompt[set_as="answer"]'


@pytest.fixture
def mode(monkeypatch):
    def set_mode(value):
        if value is None:
            monkeypatch.delenv("TALKPIPE_type_check", raising=False)
        else:
            monkeypatch.setenv("TALKPIPE_type_check", value)
        reset_config()

    set_mode(None)
    yield set_mode
    monkeypatch.undo()
    reset_config()


@registry.register_segment("tcUndeclared")
@core.segment()
def tc_undeclared(items: Iterable[Any]) -> Iterable[Any]:
    yield from items


@registry.register_segment("tcNeedsNumber")
@core.segment()
def tc_needs_number(items: Annotated[Iterable[int], "numbers"]) -> Iterable[Any]:
    yield from items


@registry.register_segment("tcTyped")
@core.segment()
def tc_typed(
    items: Iterable[Any],
    count: Annotated[int, "how many"] = 1,
    ratio: float | None = None,
    flag: bool = False,
    label: str = "",
    anything: Any = None,
    either: int | str = 0,
    number: int | float = 1,
    maybe_number: float | int | None = None,
) -> Iterable[Any]:
    yield from items


@registry.register_source("tcTypedSource")
class TcTypedSource(core.AbstractSource[Any]):
    def __init__(self, count: int = 1):
        super().__init__()

    def generate(self):
        yield from ()


class TestMode:
    def test_default_is_warn(self, mode):
        assert type_check_mode() == "warn"

    @pytest.mark.parametrize("value", ["error", "off", "warn", "ERROR"])
    def test_configured(self, mode, value):
        mode(value)
        assert type_check_mode() == value.lower()

    def test_unrecognised_value_falls_back_to_warn(self, mode):
        mode("strict")
        assert type_check_mode() == "warn"

    def test_unrecognised_value_is_logged_once(self, mode, caplog):
        mode("errors")
        with caplog.at_level("WARNING", logger="talkpipe.pipe.core"):
            assert type_check_mode() == "warn"
            assert type_check_mode() == "warn"
        logged = [r.message for r in caplog.records if "'errors'" in r.message]
        assert len(logged) == 1
        assert "warn, error, off" in logged[0]


class TestChatterLang:
    def test_mismatch_warns_and_still_compiles(self, mode):
        with pytest.warns(PipeTypeWarning, match=r"line 2, column 3: tcNeedsNumber"):
            compiled = compiler.compile('INPUT FROM echo[data="a,b"]\n| tcNeedsNumber')
        assert list(compiled()) == ["a", "b"]

    def test_warning_says_how_to_fix_or_silence_it(self, mode):
        with pytest.warns(PipeTypeWarning, match="TALKPIPE_type_check=off"):
            compiler.compile('INPUT FROM echo[data="a,b"] | tcNeedsNumber')

    @pytest.mark.parametrize(
        "script",
        [
            # fillNull adds the fields it is given defaults for
            (
                'INPUT FROM echo[data="a"] | toDict[field_list="_:t"] '
                '| fillNull[extra="x"] | isIn[field="extra", value="x"]'
            ),
            # writeString and writePickle emit the field they wrote
            (
                'INPUT FROM echo[data="a"] | toDict[field_list="_:t"] '
                '| writeString[fname="out.txt", field="t"] '
                '| regexReplace[pattern="a", replacement="b"]'
            ),
            (
                'INPUT FROM echo[data="a"] | toDict[field_list="_:t"] '
                '| writePickle[fname="out.pkl", field="t"] '
                '| regexReplace[pattern="a", replacement="b"]'
            ),
        ],
    )
    def test_working_pipelines_are_not_reported(self, mode, script):
        mode("error")
        compiler.compile(script)

    def test_mismatch_is_reported_once(self, mode):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            compiler.compile('INPUT FROM echo[data="a,b"] | tcNeedsNumber | print')
        assert len([w for w in caught if w.category is PipeTypeWarning]) == 1

    def test_apps_show_a_mismatch_once_as_the_log_line(self, mode, caplog):
        script = 'INPUT FROM echo[data="a,b"] | tcNeedsNumber | print'
        with warnings.catch_warnings(record=True) as shown:
            warnings.resetwarnings()
            compiler.log_type_warnings_only()
            with caplog.at_level("WARNING", logger="talkpipe.chatterlang.compiler"):
                compiler.compile(script)
            echo(data="a") | tc_needs_number()  # from ``|``: never logged
        assert ["tc_needs_number" in str(w.message) for w in shown] == [True]
        assert len([r for r in caplog.records if "tcNeedsNumber" in r.message]) == 1

    def test_an_explicit_filter_outranks_the_apps_quieting(self, mode):
        with warnings.catch_warnings():
            warnings.resetwarnings()
            warnings.simplefilter("error", PipeTypeWarning)
            compiler.log_type_warnings_only()
            with pytest.raises(PipeTypeWarning):
                compiler.compile('INPUT FROM echo[data="a,b"] | tcNeedsNumber')

    def test_error_mode_raises_located_compile_error(self, mode):
        mode("error")
        with pytest.raises(compiler.CompileError) as excinfo:
            compiler.compile(SET_AS_ON_STRING)
        error = excinfo.value
        assert (error.kind, error.line, error.column) == ("type", 2, 3)
        assert error.bad_name == "llmPrompt"
        assert "set_as" in str(error)

    def test_error_mode_raises_before_anything_is_constructed(self, mode):
        mode("error")
        built = []

        @registry.register_segment("tcCountsBuilds")
        class CountsBuilds(core.AbstractSegment[Any, Any]):
            def __init__(self):
                super().__init__()
                built.append(1)

            def transform(self, input_iter):
                yield from input_iter

        with pytest.raises(compiler.CompileError):
            compiler.compile(
                'INPUT FROM echo[data="a"] | tcNeedsNumber | tcCountsBuilds'
            )
        assert built == []

    def test_set_as_onto_a_closed_model(self, mode):
        mode("error")
        with pytest.raises(compiler.CompileError, match="set_as"):
            compiler.compile(
                'INPUT FROM echo[data="q"] | llmEmbed '
                '| searchLanceDB[path="tmp://x", table_name="t"] '
                '| llmPrompt[set_as="answer"]'
            )

    def test_missing_field_on_a_closed_record(self, mode):
        mode("error")
        with pytest.raises(compiler.CompileError, match="nope"):
            compiler.compile(
                'INPUT FROM echo[data="q"] | llmEmbed '
                '| searchLanceDB[path="tmp://x", table_name="t"] '
                '| llmPrompt[field="nope"]'
            )

    def test_off_is_silent(self, mode):
        mode("off")
        with warnings.catch_warnings():
            warnings.simplefilter("error", PipeTypeWarning)
            compiler.compile('INPUT FROM echo[data="a,b"] | tcNeedsNumber')

    @pytest.mark.parametrize(
        "script",
        [
            'INPUT FROM echo[data="a"] | tcUndeclared | tcNeedsNumber',
            'INPUT FROM echo[data="a"] | lambda[expression="item"] | tcNeedsNumber',
            'INPUT FROM echo[data="a"] | toDict[field_list="_:text"] | hash[field_list="text", set_as="h"]',
            "INPUT FROM range[lower=0, upper=3] | scale[multiplier=2]",
        ],
    )
    def test_unknown_or_fitting_pipelines_are_silent_in_error_mode(self, mode, script):
        mode("error")
        with warnings.catch_warnings():
            warnings.simplefilter("error", PipeTypeWarning)
            compiler.compile(script)


class TestParameterLiterals:
    """A quoted string that cannot be the number or boolean a parameter is
    declared as is reported like any other mismatch."""

    @pytest.mark.parametrize(
        ("params", "said"),
        [
            ('count="two"', 'tcTyped: parameter count expects int, but got "two".'),
            ('ratio="hot"', 'tcTyped: parameter ratio expects float, but got "hot".'),
            ('flag="maybe"', 'tcTyped: parameter flag expects bool, but got "maybe".'),
            (
                'number="ten"',
                'tcTyped: parameter number expects int or float, but got "ten".',
            ),
            (
                'maybe_number="ten"',
                'tcTyped: parameter maybe_number expects float or int, but got "ten".',
            ),
        ],
    )
    def test_reported_in_each_mode(self, mode, params, said):
        script = f'INPUT FROM echo[data="a"]\n| tcTyped[{params}]'
        with pytest.warns(PipeTypeWarning, match="line 2, column 3: " + said):
            compiler.compile(script)
        mode("error")
        with pytest.raises(compiler.CompileError, match=said) as excinfo:
            compiler.compile(script)
        error = excinfo.value
        assert (error.kind, error.line, error.column) == ("type", 2, 3)
        mode("off")
        with warnings.catch_warnings():
            warnings.simplefilter("error", PipeTypeWarning)
            compiler.compile(script)

    def test_a_source_parameter_is_checked_too(self, mode):
        mode("error")
        with pytest.raises(compiler.CompileError, match="tcTypedSource: parameter"):
            compiler.compile('INPUT FROM tcTypedSource[count="many"] | print')

    @pytest.mark.parametrize(
        "params",
        [
            # the declared type, and an int where a float is declared
            'count=2, ratio=1, flag=true, label="x"',
            "ratio=0.5, flag=FALSE",
            # text a component may convert: left alone
            'count="2", ratio="0.5", flag="true", count=" 3 "',
            # other literals for a declared type: uncertain, left alone
            "count=2.5, flag=1, label=5, label=true",
            # not simple annotations
            'anything="x", either="x"',
            # a number, written as one or as text that reads as one
            "number=2, maybe_number=0.5",
            'number="2", maybe_number="0.5"',
            # not literals: a constant, a variable, a list, a configured value
            "count=N, ratio=@v, count=[1], count=$tc_count, ratio=$tc_ratio",
            # not a parameter at all is somebody else's finding
            'nonesuch="x"',
        ],
    )
    def test_everything_else_is_left_alone(self, mode, monkeypatch, params):
        monkeypatch.setenv("TALKPIPE_tc_count", "3")
        mode("error")  # also reloads the configuration
        for param in params.split(", "):
            script = f'CONST N = "two"; INPUT FROM echo[data="a"] | tcTyped[{param}]'
            assert infer_script(parse_for_analysis(script)).mismatches == []

    def test_lint_reports_it_where_the_segment_is(self, mode):
        parsed = parse_for_analysis('| print | tcTyped[count="two"]')
        (issue,) = infer_script(parsed).mismatches
        assert (issue.component, issue.param) == ("tcTyped", "count")
        assert (issue.line, issue.column) == (1, 11)


class TestPipeApi:
    def test_mismatch_warns_and_still_builds(self, mode):
        with pytest.warns(PipeTypeWarning, match="tc_needs_number") as caught:
            pipeline = echo(data="a,b") | tc_needs_number()
        assert list(pipeline()) == ["a", "b"]
        assert caught[0].filename == __file__
        assert "TALKPIPE_type_check=off" in str(caught[0].message)

    def test_error_mode_raises_type_error(self, mode):
        mode("error")
        with pytest.raises(PipeTypeError):
            echo(data="a,b") | tc_needs_number()
        assert issubclass(PipeTypeError, TypeError)

    def test_pipeline_then_mismatch(self, mode):
        mode("error")
        left = echo(data="a") | tc_undeclared()
        left | tc_needs_number()  # unknown upstream: nothing to say
        with pytest.raises(PipeTypeError):
            (arange(lower=0, upper=2) | scale(multiplier=2)) | _needs_text()

    def test_off_is_silent(self, mode):
        mode("off")
        with warnings.catch_warnings():
            warnings.simplefilter("error", PipeTypeWarning)
            echo(data="a,b") | tc_needs_number()

    def test_undeclared_is_silent(self, mode):
        mode("error")
        echo(data="a") | tc_undeclared() | tc_needs_number()


@core.segment()
def _needs_text(items: Iterable[str]) -> Iterable[str]:
    yield from items


def test_a_quoted_false_is_reported():
    """Any text counts as true, so a quoted "false" does the opposite."""
    script = 'INPUT FROM echo[data="a"] | sortBy[field="_", descending="false"]'
    [issue] = infer_script(parse_for_analysis(script)).issues
    assert "Text in quotes counts as true: write false" in issue.message
