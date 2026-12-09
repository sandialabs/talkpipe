"""Checks a source or segment declares for the outside service it relies on.

A component that parses and has every parameter set may still not work: the
model is not pulled, the server is somewhere else, the key is missing. A
*check* is a short function the component's developer writes that finds out,
for one set of parameters, without running a pipeline. Tools run it on
request (the ChatterLang Composer's test mark on a step); nothing in talkpipe
runs one by itself, since a check may cost a request to a paid service.

Like declared types, checks are optional: a component that declares none is
simply not testable.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any, TypeVar

from talkpipe.pipe.core import effective_params

__all__ = [
    "Check",
    "CheckFailed",
    "CheckResult",
    "check_of",
    "declare_check",
    "run_check",
]


class CheckFailed(Exception):
    """Raised by a check: the service cannot be used, and why."""


#: A check: given the component's parameters, return (a sentence about what
#: answered, or None) when the service works and raise otherwise.
CheckFunction = Callable[[dict[str, Any]], str | None]


@dataclass(frozen=True)
class Check:
    """A declared check. ``depends_on`` names the parameters its result
    depends on; ``None`` means all of them."""

    run: CheckFunction
    depends_on: tuple[str, ...] | None = None


@dataclass(frozen=True)
class CheckResult:
    """What a check found: ``message`` says what answered, or what is wrong."""

    ok: bool
    message: str = ""


_C = TypeVar("_C")


def declare_check(
    run: CheckFunction, *, depends_on: Iterable[str] | None = None
) -> Callable[[_C], _C]:
    """Declare how to test that a source or segment can reach its service.

    Stack it above ``@segment`` / ``@source``, or put it on a class, as with
    ``declare_io``::

        def _check_server(params):
            if not ping(params["url"]):
                raise CheckFailed(f"nothing answers at {params['url']}")
            return f"{params['url']} answered"


        @register_segment("askServer")
        @declare_check(_check_server, depends_on=("url",))
        @segment()
        def askServer(items, url: str, retries: int = 3): ...

    ``run`` receives the parameters the component would run with (the given
    ones over its defaults). It returns when the service works, optionally
    with a sentence saying what answered, and raises when it does not:
    :class:`CheckFailed` with the reason, or whatever the failed call raised.
    It reads the configuration itself for a parameter left unset, as the
    component does.

    ``depends_on`` names the parameters the result depends on, so a tool
    knows that changing any other one leaves a passed check valid. Leave it
    out when every parameter matters.
    """
    declared = Check(run, None if depends_on is None else tuple(depends_on))

    def apply(component: _C) -> _C:
        component.__check__ = declared  # type: ignore[attr-defined]  # set on any class
        return component

    return apply


def check_of(component: Any) -> Check | None:
    """The check ``component`` (a source or segment class) declares, if any."""
    declared = getattr(component, "__check__", None)
    return declared if isinstance(declared, Check) else None


def run_check(component: Any, params: dict[str, Any] | None = None) -> CheckResult:
    """Run the check ``component`` declares, for ``params``.

    Nothing is constructed. A failure is a result, not an exception; only a
    component that declares no check raises (``LookupError``).
    """
    declared = check_of(component)
    if declared is None:
        name = getattr(component, "__name__", component)
        raise LookupError(f"{name} declares no check")
    try:
        said = declared.run(effective_params(component, kwargs=params))
    except CheckFailed as e:
        return CheckResult(False, str(e))
    except Exception as e:
        return CheckResult(False, f"{type(e).__name__}: {e}")
    return CheckResult(True, said or "")
