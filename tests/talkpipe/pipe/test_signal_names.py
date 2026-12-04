"""``Signal`` and friends: the documented names for in-stream control objects.

They sit beside ``Metadata`` / ``is_metadata`` / ``create_metadata`` /
``process_metadata``, which all keep working.
"""

import inspect
from collections.abc import Iterable
from typing import Any

import pytest

from talkpipe.chatterlang import compiler, registry
from talkpipe.pipe import core
from talkpipe.pipe.core import (
    Metadata,
    Signal,
    create_metadata,
    create_signal,
    is_metadata,
    is_signal,
)
from talkpipe.pipe.metadata import Flush


@registry.register_segment("snSeen")
@core.segment()
def seen(items: Iterable[Any]) -> Iterable[Any]:
    for item in items:
        yield "signal" if is_signal(item) else item


@registry.register_segment("snClassSeen")
class ClassSeen(core.AbstractSegment[Any, Any]):
    def __init__(self, label: str = "signal"):
        super().__init__()
        self.label = label

    def transform(self, input_iter):
        for item in input_iter:
            yield self.label if is_signal(item) else item


class OwnParameter(core.AbstractSegment[Any, Any]):
    def __init__(self, process_signals: bool = False):
        super().__init__(process_metadata=process_signals)
        self.given = process_signals

    def transform(self, input_iter):
        yield from input_iter


STREAM = [1, Flush(), 2]


def test_signal_is_metadata():
    assert Signal is Metadata
    assert isinstance(Flush(), Signal)
    made = create_signal(action="flush")
    assert type(made) is type(create_metadata(action="flush"))
    assert is_signal(made)
    assert is_metadata(made)
    assert not is_signal("flush")


def test_decorated_segment_accepts_process_signals():
    assert [x for x in seen()(STREAM) if not is_signal(x)] == [1, 2]
    assert list(seen(process_signals=True)(STREAM)) == [1, "signal", 2]
    assert list(seen(process_metadata=True)(STREAM)) == [1, "signal", 2]


def test_decorators_accept_process_signals():
    @core.segment(process_signals=True)
    def all_items(items: Iterable[Any]) -> Iterable[Any]:
        for item in items:
            yield "signal" if is_signal(item) else item

    @core.field_segment(process_signals=True)
    def each(item: Any) -> Any:
        return item

    @core.source(process_signals=True)
    def numbers() -> Iterable[int]:
        yield 1

    assert list(all_items()(STREAM)) == [1, "signal", 2]
    assert list(all_items(process_signals=False)(STREAM))[1] != "signal"
    assert each().process_signals is True
    assert each(process_signals=False).process_signals is False
    assert numbers().process_signals is True


def test_class_segment_accepts_process_signals_without_declaring_it():
    assert list(ClassSeen(label="s", process_signals=True)(STREAM)) == [1, "s", 2]
    assert [x for x in ClassSeen()(STREAM) if not is_signal(x)] == [1, 2]
    # the constructor's own signature is still what tools see
    assert list(inspect.signature(ClassSeen.__init__).parameters) == ["self", "label"]


def test_a_constructor_with_its_own_process_signals_receives_it():
    own = OwnParameter(process_signals=True)
    assert (own.given, own.process_metadata) == (True, True)


def test_attribute_mirrors_process_metadata():
    segment = seen()
    assert segment.process_signals is False
    segment.process_signals = True
    assert segment.process_metadata is True
    assert core.Pipeline(seen()).process_signals is True


def test_chatterlang_accepts_process_signals():
    old = compiler.compile("| snSeen[process_metadata=True]")
    for name in ("snSeen", "snClassSeen"):
        new = compiler.compile(f"| {name}[process_signals=True]")
        assert list(new(STREAM)) == list(old(STREAM))
    with pytest.raises(compiler.CompileError):
        compiler.compile("| snSeen[process_signal=True]")


class SuperSignals(core.AbstractSegment[Any, Any]):
    """Passes process_signals up to the base class, as the docs show."""

    def __init__(self):
        super().__init__(process_signals=True)

    def transform(self, input_iter):
        for item in input_iter:
            yield "signal" if is_signal(item) else item


def test_base_classes_take_process_signals():
    assert list(SuperSignals()(STREAM)) == [1, "signal", 2]

    class Quiet(core.AbstractSource[Any]):
        def __init__(self):
            super().__init__(process_signals=True)

        def generate(self):
            yield 1

    assert Quiet().process_signals is True


@core.segment()
def doubled(items: Iterable[Any]) -> Iterable[Any]:
    for item in items:
        yield item * 2


def test_signals_pass_through_every_segment_of_a_longer_chain():
    @core.source()
    def stream() -> Iterable[Any]:
        yield from STREAM

    # each ordinary segment passes the signal on to the next step, however
    # the chain was put together
    assert list((stream() | doubled() | SuperSignals())()) == [2, "signal", 4]
    assert list((stream() | doubled() | doubled() | SuperSignals())()) == [
        4,
        "signal",
        8,
    ]
    assert list((doubled() | doubled() | SuperSignals())(STREAM)) == [4, "signal", 8]
    # the last step of a pipeline still keeps them out of the results
    assert list((stream() | doubled() | doubled())()) == [4, 8]


def test_chatterlang_signals_reach_a_step_behind_an_ordinary_one():
    script = (
        'INPUT FROM echo[data="a,b"] | flushN[n=1] | lambda[expression="item"]'
        " | snSeen[process_signals=True]"
    )
    assert list(compiler.compile(script)()) == ["a", "signal", "b", "signal"]
