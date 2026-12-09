"""Declared checks: testing the outside service a component relies on."""

import pytest

from talkpipe.pipe.check import (
    Check,
    CheckFailed,
    CheckResult,
    check_of,
    declare_check,
    run_check,
)
from talkpipe.pipe.core import AbstractSegment, segment


def _check_port(params):
    if params["port"] == 0:
        raise CheckFailed("nothing listens on port 0")
    if params["port"] < 0:
        raise ValueError("not a port")
    return f"{params['host']}:{params['port']} answered"


@declare_check(_check_port, depends_on=("host", "port"))
@segment()
def ask(items, host: str = "localhost", port: int = 80, greeting: str = "hi"):
    yield from items


@declare_check(lambda params: None)
class Asker(AbstractSegment):
    def __init__(self, url: str = "http://example.invalid"):
        super().__init__()

    def transform(self, items):
        yield from items


class QuietAsker(Asker):
    pass


@segment()
def plain(items):
    yield from items


def test_a_declared_check_is_found_with_what_it_depends_on():
    assert check_of(ask) == Check(_check_port, ("host", "port"))
    assert check_of(Asker).depends_on is None  # every parameter
    assert check_of(QuietAsker) is check_of(Asker)  # inherited
    assert check_of(plain) is None


def test_the_check_gets_the_given_parameters_over_the_defaults():
    assert run_check(ask, {"port": 8080}) == CheckResult(
        True, "localhost:8080 answered"
    )
    assert run_check(Asker) == CheckResult(True, "")


def test_a_failure_is_a_result_with_the_reason():
    assert run_check(ask, {"port": 0}) == CheckResult(
        False, "nothing listens on port 0"
    )
    # whatever else the check raised is named
    assert run_check(ask, {"port": -1}) == CheckResult(False, "ValueError: not a port")


def test_nothing_is_constructed_to_run_a_check():
    built = []

    @declare_check(lambda params: "fine")
    class Counted(AbstractSegment):
        def __init__(self):
            super().__init__()
            built.append(self)

        def transform(self, items):
            yield from items

    assert run_check(Counted).ok
    assert not built


def test_a_component_without_a_check_cannot_be_run():
    with pytest.raises(LookupError, match="declares no check"):
        run_check(plain)
