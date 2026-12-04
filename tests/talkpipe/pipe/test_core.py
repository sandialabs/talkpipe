from collections.abc import Iterable

import pytest
from numpy import random

import talkpipe.pipe.core as core
from talkpipe.pipe.io import Print


@core.segment()
def add_one(items: Iterable[int]) -> Iterable[int]:
    for item in items:
        yield item + 1


@core.segment()
def double(items: Iterable[float]) -> Iterable[float]:
    for item in items:
        yield item * 2


@core.segment(multiplier=2)
def scale(items: Iterable[int], multiplier: int) -> Iterable[int]:
    for item in items:
        yield item * multiplier


@core.segment(offset=0)
def add(items: Iterable[int], offset: int) -> Iterable[int]:
    for item in items:
        yield item + offset


@core.segment(divisor=2)
def divide(items: Iterable[int], divisor: int) -> Iterable[int]:
    for x in items:
        yield x // divisor


@core.source()
def randomInts(n: int) -> Iterable[int]:
    yield from random.randint(0, 100, n)


def test_ordering():
    composed0 = add_one() | double() | scale(multiplier=3)
    composed2 = (add_one() | double()) | scale(multiplier=3)
    composed1 = add_one() | (double() | scale(multiplier=3))

    assert list(composed0([1])) == [12]
    assert list(composed2([1])) == [12]
    assert list(composed1([1])) == [12]


def test_piping_into_an_uncalled_segment_says_to_call_it():
    """`a() | b` (parentheses forgotten) names the fix, not registerUpstream."""
    for build in (lambda: add_one() | double, lambda: add_one() | double() | Print):
        with pytest.raises(TypeError, match=r"call it to create .*\| \w+\(\)"):
            build()


def test_direct_call():

    composed = add_one() | double() | scale(multiplier=3)
    assert list(composed([1])) == [12]


def test_operation_decorator_noparams():
    pipe = add_one()

    assert list(pipe.transform([42])) == [43]
    assert list(pipe.transform([1, 2, 3])) == [2, 3, 4]

    pipe = add_one() | double()

    assert list(pipe.transform([1, 2, 3])) == [4, 6, 8]


def test_operation_decorator_named_params():

    pipe = scale()

    assert list(pipe.transform([1, 2, 3])) == [2, 4, 6]

    pipe = scale(multiplier=3)

    assert list(pipe.transform([1, 2, 3])) == [3, 6, 9]

    pipe = add(offset=10)

    assert list(pipe.transform([1, 2, 3])) == [11, 12, 13]

    pipe = scale(multiplier=2) | add(offset=10) | scale(multiplier=3)

    assert list(pipe.transform([1, 2, 3])) == [36, 42, 48]

    pipe = divide()
    assert list(pipe.transform([10])) == [5]


def test_bare_decorators_take_the_functions_parameters():
    # @segment and @source without parentheses work like @segment() and
    # @source(): the function's own parameters become the component's
    @core.segment
    def repeat(items, times: int = 2):
        for item in items:
            yield item * times

    @core.source
    def count(n: int = 3):
        yield from range(n)

    assert list(repeat().transform(["a"])) == ["aa"]
    assert list(repeat(times=3).transform(["a"])) == ["aaa"]
    assert list(count()()) == [0, 1, 2]
    assert list((count(n=2) | repeat(times=10))()) == [0, 10]


def test_input_operation():

    pipe = randomInts(10) | add_one()

    ints = list(pipe.transform())
    assert len(ints) == 10


def test_runtime_component():

    class GetAVar(core.AbstractSource):
        def __init__(self, var_name: str):
            super().__init__()
            self.var_name = var_name

        def generate(self):
            yield from self.runtime.variable_store[self.var_name]

    class SetAVar(core.AbstractSegment):
        def __init__(self, var_name: str):
            super().__init__()
            self.var_name = var_name

        def transform(self, items):
            list_of_items = list(items)
            self.runtime.variable_store[self.var_name] = list_of_items
            yield list_of_items

    runtime = core.RuntimeComponent()
    gav = GetAVar("var1")
    gav.runtime = runtime
    sav = SetAVar("var1")
    sav.runtime = runtime
    sav = sav.as_function(single_in=True, single_out=True)

    sav("A string")
    assert list(gav()) == ["A string"]


def test_function_segment():

    @core.field_segment()
    def add_two(item: int) -> int:
        return item + 2

    pipe = add_two()
    assert list(pipe([1, 2, 3])) == [3, 4, 5]

    pipe = add_two(field="x")
    assert list(pipe([{"x": 1, "y": 2}, {"x": 2}, {"x": 3}])) == [3, 4, 5]

    pipe = add_two(field="x", set_as="z")
    assert list(pipe([{"x": 1, "y": 2}, {"x": 2}, {"x": 3}])) == [
        {"x": 1, "y": 2, "z": 3},
        {"x": 2, "z": 4},
        {"x": 3, "z": 5},
    ]

    @core.field_segment()
    def add_n(item: int, n: int) -> int:
        return item + n

    pipe = add_n(n=3)
    assert list(pipe([1, 2, 3])) == [4, 5, 6]

    pipe = add_n(n=3, field="x")
    assert list(pipe([{"x": 1, "y": 2}, {"x": 2}, {"x": 3}])) == [4, 5, 6]

    pipe = add_n(n=3, field="x", set_as="z")
    assert list(pipe([{"x": 1, "y": 2}, {"x": 2}, {"x": 3}])) == [
        {"x": 1, "y": 2, "z": 4},
        {"x": 2, "z": 5},
        {"x": 3, "z": 6},
    ]


def test_metadata_bypass():

    @core.segment(process_metadata=True)
    def CountEvenMetadata(items: Iterable[int]) -> Iterable[int]:
        yield len(list(items))

    @core.segment(process_metadata=False)
    def CountNonMetadata(items: Iterable[int]) -> Iterable[int]:
        yield len(list(items))

    class MyFakeMetadata(core.Metadata):
        pass

    data = [1, 2, "three", MyFakeMetadata(), "4", 5]
    pipe = CountEvenMetadata().as_function(single_in=False, single_out=True)
    ans = pipe(data)
    assert ans == 6

    pipe = CountNonMetadata().as_function(single_in=False, single_out=False)
    ans = list(pipe(data))
    assert len(ans) == 1
    assert ans[0] == 5

    pipe = (CountEvenMetadata() | Print()).as_function(single_in=False, single_out=True)
    ans = pipe(data)
    assert ans == 6

    pipe = (CountNonMetadata() | Print()).as_function(single_in=False, single_out=False)
    ans = list(pipe(data))
    assert len(ans) == 1
    assert ans[0] == 5


@core.segment()
def passthrough(items):
    yield from items


@pytest.mark.parametrize("value", ["hello", b"hello"])
def test_as_function_warns_on_bare_string(value):
    f = passthrough().as_function()
    with pytest.warns(UserWarning, match="single_in=True") as record:
        result = f(value)
    assert len(record) == 1
    assert result == list(value)


@pytest.mark.parametrize(
    ("kwargs", "arg"),
    [
        ({"single_in": True}, "hello"),
        ({}, ["hello", "world"]),
        ({}, (s for s in ["hello", "world"])),
    ],
)
def test_as_function_no_warning_for_items(recwarn, kwargs, arg):
    passthrough().as_function(**kwargs)(arg)
    assert not [w for w in recwarn if issubclass(w.category, UserWarning)]


def test_compiled_pipeline_warns_on_bare_string(capsys):
    from talkpipe.chatterlang import compiler

    f = compiler.compile("| print").as_function()
    with pytest.warns(UserWarning, match="one character at a time"):
        assert f("hi") == ["h", "i"]


def test_bad_keyword_on_function_component_lists_valid_parameters():
    """A mistyped parameter keeps Python's sentence and names the valid ones."""

    @core.segment()
    def scale(items, multiplier: int = 1):
        return [item * multiplier for item in items]

    @core.field_segment()
    def shout(value, suffix: str = "!"):
        return value.upper() + suffix

    @core.source()
    def numbers(count: int = 3):
        yield from range(count)

    assert list(scale(multiplier=2)([1, 2])) == [2, 4]
    for run, valid in [
        (lambda: list(scale(mult=2)([1])), "multiplier, process_metadata"),
        (
            lambda: list(shout(sufix="?")(["a"])),
            "suffix, field, set_as, multi_emit, process_metadata",
        ),
        (lambda: list(numbers(cnt=1)()), "count, process_metadata"),
    ]:
        with pytest.raises(TypeError) as excinfo:
            run()
        msg = str(excinfo.value)
        assert "got an unexpected keyword argument" in msg
        assert msg.endswith(f"Valid parameters: {valid}.")


def test_type_error_inside_function_segment_body_is_not_rewritten():
    """Only a keyword the caller supplied and the function lacks is rewritten."""

    def helper():
        return []

    @core.segment()
    def broken(items, multiplier: int = 1):
        return helper(multiplier=multiplier)

    @core.segment()
    def anything(items, **options):
        raise TypeError("anything() got an unexpected keyword argument 'mult'")

    for seg in (broken(multiplier=2), anything(mult=2)):
        with pytest.raises(TypeError) as excinfo:
            list(seg([1]))
        assert "Valid parameters" not in str(excinfo.value)


def test_single_out_error_says_what_to_change():
    run = add_one().as_function(single_out=True)
    with pytest.raises(ValueError, match=r"Expected 1 result, got 2: single_out=True"):
        run([1, 2])
