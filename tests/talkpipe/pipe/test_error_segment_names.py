"""Run-time errors name the segment that raised them."""

from collections.abc import Iterable

import pytest

from talkpipe.chatterlang import compiler
from talkpipe.pipe import core
from talkpipe.pipe.fork import fork


@core.segment()
def explode(items: Iterable[int]) -> Iterable[int]:
    for item in items:
        if item == 2:
            raise ValueError("boom")
        yield item


@core.segment()
def relay(items: Iterable[int]) -> Iterable[int]:
    yield from items


@core.source()
def numbers():
    yield from [1, 2, 3]


@core.segment()
def rewrap(items: Iterable[int]) -> Iterable[int]:
    try:
        yield from items
    except ValueError as exc:
        raise RuntimeError("wrapped") from exc


def run(pipeline) -> BaseException:
    with pytest.raises(Exception) as exc:
        list(pipeline())
    return exc.value


def test_pipe_api_names_the_segment_by_class():
    err = run(numbers() | explode() | relay())
    assert core.raised_in(err) == "explodeOperation"
    assert "Raised in segment 'explodeOperation'." in err.__notes__
    assert core.describe_error(err) == "boom (in segment 'explodeOperation')"


def test_error_is_not_blamed_on_the_segments_it_passes_through():
    err = run(numbers() | relay() | explode() | relay() | relay())
    assert core.raised_in(err) == "explodeOperation"
    assert len(err.__notes__) == 1


def test_a_segment_that_raises_its_own_error_is_named():
    err = run(numbers() | explode() | rewrap())
    assert isinstance(err, RuntimeError)
    assert core.raised_in(err) == "rewrapOperation"


def test_a_source_is_named():
    @core.source()
    def broken():
        raise OSError("no such file")
        yield

    assert core.raised_in(run(broken() | relay())) == "brokenInput"


def test_a_fork_branch_is_named():
    err = run(numbers() | fork(relay(), explode()))
    assert core.raised_in(err) == "explodeOperation"


def test_error_type_and_message_are_unchanged():
    err = run(numbers() | explode())
    assert type(err) is ValueError
    assert str(err) == "boom"


def test_describe_error_without_a_segment_is_the_message():
    assert core.describe_error(KeyError("k")) == str(KeyError("k"))
    assert core.raised_in(KeyError("k")) is None


@pytest.mark.parametrize(
    "script",
    [
        'INPUT FROM echo[data="1,2,3"] | firstN[n="2"] | print',
        '| firstN[n="2"]',
        'INPUT FROM echo[data="1,2"] | fork(print, firstN[n="2"]) | print',
        'INPUT FROM echo[data="1,2"] | firstN[n="2"]; INPUT FROM echo[data="3"]',
    ],
)
def test_chatterlang_names_the_segment_as_written(script):
    function = compiler.compile(script).as_function()
    with pytest.raises(ValueError) as exc:
        function(["1"])
    assert core.raised_in(exc.value) == "firstN"


def test_chatterlang_script_prints_the_segment(capsys, monkeypatch):
    from talkpipe.app import chatterlang_script

    monkeypatch.setattr(
        "sys.argv",
        ["chatterlang_script", "--script", 'INPUT FROM echo[data="1"] | firstN[n="2"]'],
    )
    with pytest.raises(SystemExit):
        chatterlang_script.main()
    assert capsys.readouterr().err.rstrip().endswith("(in segment 'firstN')")
