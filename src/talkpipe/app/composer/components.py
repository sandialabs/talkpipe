"""What talkpipe offers: its components, their types, and what fits where.

This is the only module that imports talkpipe. The type information
(``talkpipe.catalog`` and the ChatterLang type inference) arrived in talkpipe
after 1.4; on a release without it everything here still works and simply
reports that nothing is known, so the app degrades to an untyped editor.
"""

from __future__ import annotations

import contextlib
import importlib
import logging
import warnings
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from talkpipe.app.composer.model import Kind
from talkpipe.app.composer.script import protect_config_keys

logger = logging.getLogger(__name__)

FitStatus = Literal["yes", "possible", "unknown", "no"]
#: Where the test of the outside service a step relies on stands.
CheckState = Literal["untested", "testing", "passed", "failed"]

#: Parameters every component accepts that are not worth a form row.
HIDDEN_PARAMS = frozenset({"self", "process_metadata", "process_signals"})

#: Shown as made for whatever a step emits: looking at the items, or at the
#: first few, is useful after any step, so these are listed with the best
#: fits and not among the segments that merely take anything.
ALWAYS_FITS = frozenset({"print", "diagPrint", "firstN"})


@dataclass(frozen=True)
class Param:
    name: str
    annotation: str = ""
    default: str = ""
    description: str = ""
    #: The step cannot run without a value (talkpipe says so; older
    #: releases do not, and then nothing is marked).
    required: bool = False
    #: The configuration key talkpipe reads when the parameter is left
    #: unset; empty when there is none.
    configured_by: str = ""
    #: What applies when that setting is empty too (a built-in timeout).
    configured_default: str = ""
    #: "path" or "url" for text that is a file's path or a web address.
    format: str = ""


@dataclass(frozen=True)
class Component:
    """A registered source or segment, as shown in the palette, or one of
    ChatterLang's own constructs (``flow_components``)."""

    name: str
    kind: Kind
    summary: str = ""
    doc: str = ""
    params: tuple[Param, ...] = ()
    requires: str = ""
    emits: str = ""
    declared: bool = False
    #: The component takes ``**kwargs``: any parameter name is accepted.
    accepts_extra: bool = False
    #: The parameters its test of the outside service it relies on depends
    #: on; None when it has no such test (``talkpipe.pipe.check``).
    check_params: tuple[str, ...] | None = None
    #: "asks" when it asks the user something as it runs, "shows" when it
    #: shows them something (``talkpipe.pipe.interact``); else empty.
    interacts: str = ""

    def param(self, name: str) -> Param | None:
        return next((p for p in self.params if p.name == name), None)


@dataclass(frozen=True)
class Fit:
    """Whether a segment can follow some point in a workflow.

    ``params`` are the parameters talkpipe suggests to make it fit, ``emits``
    what the pipeline would emit with it added. ``specific`` is set on a
    segment that fits because it asks for this kind of item, and not on one
    that fits because it takes anything.
    """

    status: FitStatus
    params: dict[str, Any] = field(default_factory=dict)
    emits: str = ""
    note: str = ""
    specific: bool = False

    @property
    def shade(self) -> str:
        """The status as the component list shows it: ``"yes"`` is split
        into ``"yes"`` (asks for this) and ``"any"`` (takes anything)."""
        return "any" if self.status == "yes" and not self.specific else self.status


@dataclass(frozen=True)
class Stage:
    """One line of a script and what flows out of it."""

    line: int
    emits: str


@dataclass(frozen=True)
class Issue:
    line: int
    message: str
    severity: Literal["mismatch", "possible", "error"] = "mismatch"


@dataclass(frozen=True)
class Analysis:
    stages: tuple[Stage, ...] = ()
    issues: tuple[Issue, ...] = ()
    #: What every stage emits, in talkpipe's order (``Script.order``).
    #: ``stages`` leaves out the ones talkpipe gives no line for: a fork,
    #: and a variable used as a step.
    sequence: tuple[str, ...] = ()

    def emits_at(self, line: int) -> str:
        return next((s.emits for s in self.stages if s.line == line), "")


def _catalog() -> Any | None:
    # by name: these modules are absent from older talkpipe releases
    try:
        return importlib.import_module("talkpipe.catalog")
    except ImportError:
        return None


def has_type_information() -> bool:
    """True when the installed talkpipe can say what fits where."""
    return _catalog() is not None


def talkpipe_version() -> str:
    import talkpipe

    return str(getattr(talkpipe, "__version__", "unknown"))


def _first_line(text: str) -> str:
    for line in (text or "").strip().splitlines():
        if line.strip():
            return line.strip()
    return ""


def _signature_text(
    name: str, kind: Kind, required: Iterable[str] = ()
) -> tuple[str, str, bool, str]:
    """What the component requires and emits, whether it declares that, and
    how it interacts with the user."""
    catalog = _catalog()
    if catalog is None:
        return "", "", False, ""
    try:
        signature = catalog.signature_of(name, kind)
    except Exception as e:
        logger.debug(f"No signature for {kind} {name}: {e}")
        return "", "", False, ""
    described = _described(signature, kind, required)
    # by name: older talkpipe releases say nothing about interaction
    return (*described, getattr(signature, "interacts", ""))


def _described(
    signature: Any, kind: Kind, required: Iterable[str]
) -> tuple[str, str, bool]:
    if not signature.declared:
        # declared, but as a function of a required parameter not given yet
        # (cast's cast_type): say so rather than "does not declare"
        shape = [p for p in getattr(signature, "shape_params", ()) if p in required]
        if not shape:
            return "", "", False
        depends = "depends on " + ", ".join(shape)
        return ("anything" if kind == "segment" else ""), depends, True
    requires = "" if kind == "source" else signature.requires_text()
    return requires, signature.emits_text(), True


def _check_params(name: str, kind: Kind) -> tuple[str, ...] | None:
    # by name: checks arrived in talkpipe after the type information did
    declared = getattr(_catalog(), "check_params", None)
    if declared is None:
        return None
    try:
        found = declared(name, kind)
    except Exception as e:
        logger.debug(f"No check for {kind} {name}: {e}")
        return None
    return None if found is None else tuple(found)


@lru_cache(maxsize=1)
def load_components() -> tuple[Component, ...]:
    """Every source and segment registered with talkpipe, plugins included.

    Imports all of them, which takes a moment the first time.
    """
    from talkpipe.app import chatterlang_reference_generator as reference
    from talkpipe.chatterlang import registry

    deprecated = set(getattr(registry, "DEPRECATED_ALIASES", {}))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        items = reference.analyze_registered_items()
        found: dict[tuple[str, str], Component] = {}
        for item in items:
            kind: Kind = "source" if item.is_source else "segment"
            params = tuple(
                Param(
                    p.name,
                    p.annotation or "",
                    p.default or "",
                    p.description or "",
                    bool(getattr(p, "required", False)),
                    getattr(p, "configured_by", "") or "",
                    getattr(p, "configured_default", "") or "",
                    getattr(p, "format", "") or "",
                )
                for p in item.parameters
                # older talkpipe lists **kwargs as a parameter
                if p.name not in HIDDEN_PARAMS and p.name != "kwargs"
            )
            accepts_extra = bool(getattr(item, "accepts_extra", False)) or any(
                p.name == "kwargs" for p in item.parameters
            )
            names = [n.strip() for n in (item.chatterlang_name or item.name).split(",")]
            for name in names:
                if not name or name in deprecated:
                    continue
                requires, emits, declared, interacts = _signature_text(
                    name, kind, [p.name for p in params if p.required]
                )
                found[(kind, name)] = Component(
                    name,
                    kind,
                    _first_line(item.docstring),
                    (item.docstring or "").strip(),
                    params,
                    requires,
                    emits,
                    declared,
                    accepts_extra,
                    _check_params(name, kind),
                    interacts,
                )
    return tuple(sorted(found.values(), key=lambda c: (c.kind, c.name.lower())))


def read_components(progress: Callable[[int, int], None]) -> tuple[Component, ...]:
    """``load_components``, calling ``progress(done, total)`` as the sources
    and segments are imported one by one, which is what takes the time."""
    from talkpipe.chatterlang import registry

    names = [
        (found, name)
        for found in (registry.input_registry, registry.segment_registry)
        for name in found.list_entry_points()
    ]
    progress(0, len(names))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        for done, (found, name) in enumerate(names, 1):
            # one that cannot be imported is left out by load_components
            with contextlib.suppress(KeyError):
                found.get(name)
            progress(done, len(names))
    return load_components()


#: The name each of ChatterLang's own constructs has in the component list.
FLOW_NAMES: dict[str, str] = {"variable": "Variable", "fork": "Fork", "loop": "Loop"}


def flow_components() -> tuple[Component, ...]:
    """ChatterLang's own constructs, offered beside the registered
    components: a variable, a fork and a loop."""
    fork_params = (
        Param(
            "mode",
            "str",
            "broadcast",
            "How items are shared out: broadcast (each item down every "
            "branch) or round_robin (each item down one branch in turn).",
        ),
        Param(
            "max_queue_size",
            "int",
            "100",
            "How many items may wait in front of a branch before the fork "
            "holds back its input.",
        ),
        Param(
            "num_threads",
            "int",
            "",
            "Worker threads running the branches (one per branch if unset).",
        ),
    )
    return (
        Component(
            "Variable",
            "variable",
            "A named variable, written @name.",
            "A named variable, written @name.\n\n"
            "Linked after a step (| @name) it keeps the items that pass "
            "through it and passes them on. As the first step of a pipeline "
            "(INPUT FROM @name) it emits what the variable holds. Variables "
            "are how one pipeline hands its items to a later one, and how a "
            "loop carries items from one pass to the next.",
            (Param("name", "str", "", "The variable's name, without the @.", True),),
        ),
        Component(
            "Fork",
            "fork",
            "Sends every item down each of its branches.",
            "Sends every item down each of its branches.\n\n"
            "Each link out of a fork starts a branch. The branches run side by "
            "side. Link the last step of every branch to one common step to "
            "carry on with what all of them emit, in the order it arrives; "
            "otherwise the pipeline ends with the branches. Written "
            "fork(branch, branch).",
            fork_params,
        ),
        Component(
            "Loop",
            "loop",
            "A frame: the pipelines inside it run a number of times.",
            "A frame: the pipelines inside it run a number of times.\n\n"
            "A pipeline belongs to the loop when its first step is inside the "
            "frame. Items do not pass from one pipeline to the next, or from "
            "one pass to the next, by themselves: store them in a variable "
            "(| @name) and read it back (INPUT FROM @name). Written "
            "LOOP 3 TIMES { ... }.",
            (
                Param(
                    "times",
                    "int",
                    "",
                    "How many times the frame's pipelines run.",
                    True,
                ),
            ),
        ),
    )


def find_component(name: str, kind: Kind) -> Component | None:
    return next(
        (c for c in load_components() if c.name == name and c.kind == kind), None
    )


@lru_cache(maxsize=256)
def fits_after(script: str) -> dict[str, Fit] | None:
    """How each segment fits after the pipeline ``script``.

    ``None`` when the installed talkpipe has no type information. Otherwise
    every registered segment has an entry: the ones talkpipe leaves out as
    definitely unable to take the items are ``"no"``.
    """
    catalog = _catalog()
    if catalog is None:
        return None
    try:
        candidates = catalog.can_follow(protect_config_keys(script))
    except Exception as e:
        logger.warning(f"Could not work out what fits: {e}")
        return None
    describe = _describe()
    fits: dict[str, Fit] = {}
    for candidate in candidates:
        fit = Fit(
            candidate.fit,
            dict(candidate.params),
            describe(candidate.emits),
            candidate.note,
            getattr(candidate, "specific", False),
        )
        if candidate.name in ALWAYS_FITS and fit.status != "no":
            fit = replace(fit, status="yes", specific=True)
        for name in (candidate.name, *candidate.aliases):
            fits[name] = fit
    for component in load_components():
        if component.kind == "segment":
            fits.setdefault(
                component.name,
                Fit("no", note="cannot work with the items it would receive here"),
            )
    return fits


def fits_before(
    name: str, params: dict[str, Any] | None = None
) -> dict[tuple[str, str], Fit] | None:
    """How each source and segment fits in front of the segment ``name``.

    Keyed by ``(kind, name)``. ``None`` when the installed talkpipe has no
    type information or cannot answer for what comes before a step.
    """
    catalog = _catalog()
    can_precede = getattr(catalog, "can_precede", None)
    if can_precede is None:
        return None
    try:
        candidates = can_precede(name, **(params or {}))
    except Exception as e:
        logger.warning(f"Could not work out what can come before {name}: {e}")
        return None
    describe = _describe()
    fits: dict[tuple[str, str], Fit] = {}
    for candidate in candidates:
        fit = Fit(
            candidate.fit,
            {},
            describe(candidate.emits),
            candidate.note,
            candidate.specific,
        )
        for alias in (candidate.name, *candidate.aliases):
            fits[(candidate.kind, alias)] = fit
    for component in load_components():
        if component.kind in ("source", "segment"):
            fits.setdefault(
                (component.kind, component.name),
                Fit("no", note=f"{name} cannot work with the items it emits"),
            )
    return fits


def _describe() -> Any:
    return importlib.import_module("talkpipe.pipe.signature").describe


@lru_cache(maxsize=64)
def analyse(script: str) -> Analysis:
    """What each line of ``script`` emits and where the types do not fit.

    A script that does not parse gives one ``"error"`` issue, on line 0
    because it belongs to no step. Without type
    information the result is empty.
    """
    if not script.strip():
        return Analysis()
    try:
        from talkpipe.chatterlang.compiler import remove_comments
        from talkpipe.chatterlang.parsers import script_parser
    except ImportError:  # pragma: no cover - talkpipe always has these
        return Analysis()
    try:
        # a $key is checked as the text it stands for: its value belongs to
        # the machine that runs the workflow and need not be set on this one
        parsed = script_parser.parse(protect_config_keys(remove_comments(script)))
    except Exception as e:
        # line 0: about the script as a whole, not about its first step
        return Analysis(issues=(Issue(0, f"The script does not parse: {e}", "error"),))
    try:
        infer_script = importlib.import_module(
            "talkpipe.chatterlang.inference"
        ).infer_script
    except ImportError:
        return Analysis()
    try:
        inferred = infer_script(parsed)
    except Exception as e:
        logger.warning(f"Type inference failed: {e}")
        return Analysis()
    describe = _describe()
    stages = tuple(
        Stage(stage.line, describe(stage.emits))
        for stage in inferred.stages
        if stage.line is not None
    )
    issues = tuple(
        Issue(issue.line or 1, issue.message, issue.severity)
        for issue in inferred.issues
    )
    return Analysis(
        stages, issues, tuple(describe(stage.emits) for stage in inferred.stages)
    )


_loaded_modules: dict[str, float] = {}


def load_modules(paths: list[str]) -> list[str]:
    """Load extra module files so the components they register can be used.

    A module is Python code and runs here, in the composer. A file already
    loaded and unchanged is skipped. Returns one message per file that could
    not be loaded; the others are loaded regardless.
    """
    problems: list[str] = []
    changed = False
    for raw in paths:
        path = Path(raw).expanduser()
        try:
            stamp = path.stat().st_mtime
        except OSError:
            problems.append(f"{raw}: the file does not exist")
            continue
        key = str(path.resolve())
        if _loaded_modules.get(key) == stamp:
            continue
        try:
            from talkpipe.util.config import load_module_file

            load_module_file(fname=str(path), fail_on_missing=True)
        except Exception as e:  # whatever the module's own code raises
            problems.append(f"{raw}: {type(e).__name__}: {e}")
            continue
        _loaded_modules[key] = stamp
        changed = True
    if changed:
        clear_caches()
    return problems


def clear_caches() -> None:
    load_components.cache_clear()
    fits_after.cache_clear()
    analyse.cache_clear()
