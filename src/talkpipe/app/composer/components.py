"""What talkpipe offers: its components, their types, and what fits where.

The type information comes from ``talkpipe.catalog`` and the ChatterLang
type inference.
"""

from __future__ import annotations

import contextlib
import inspect
import json
import logging
import sys
import time
import typing
import warnings
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import talkpipe
from talkpipe import catalog
from talkpipe.app.composer.model import Kind
from talkpipe.app.composer.pipe_form import files_beside
from talkpipe.app.composer.script import protect_config_keys
from talkpipe.chatterlang.compiler import remove_comments
from talkpipe.chatterlang.inference import infer_script
from talkpipe.chatterlang.parsers import script_parser
from talkpipe.pipe.signature import describe

logger = logging.getLogger(__name__)

FitStatus = Literal["yes", "possible", "unknown", "no"]
#: What talkpipe registers: the other kinds are ChatterLang's own constructs.
Registered = Literal["source", "segment"]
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
    #: The values it can have, when there are only these.
    choices: tuple[str, ...] = ()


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
    #: The extra module file it comes from; empty for an installed one.
    module: str = ""
    #: What it took the place of ("the built-in segment"), if anything.
    replaces: str = ""
    #: Why its module file no longer loads: what is listed is then the
    #: file's last good version, not what Run would use.
    out_of_sync: str = ""
    #: What it is for, what it is called in a list and more words to find it
    #: by, as it declares them (``talkpipe.pipe.category``); else empty.
    category: str = ""
    title: str = ""
    words: str = ""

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


def talkpipe_version() -> str:
    return str(talkpipe.__version__)


def _signature_text(
    name: str, kind: Registered, required: Iterable[str] = ()
) -> tuple[str, str, bool, str]:
    """What the component requires and emits, whether it declares that, and
    how it interacts with the user."""
    try:
        signature = catalog.signature_of(name, kind)
    except Exception as e:
        logger.debug(f"No signature for {kind} {name}: {e}")
        return "", "", False, ""
    return (*_described(signature, kind, required), signature.interacts)


def _about(name: str, kind: Registered) -> dict[str, str]:
    """What the component declares it is for."""
    declared = catalog.category_of(name, kind)
    return {
        "category": declared.name,
        "title": declared.title,
        "words": declared.words,
    }


def _described(
    signature: Any, kind: Kind, required: Iterable[str]
) -> tuple[str, str, bool]:
    if not signature.declared:
        # declared, but as a function of a required parameter not given yet
        # (cast's cast_type): say so rather than "does not declare"
        shape = [p for p in signature.shape_params if p in required]
        if not shape:
            return "", "", False
        depends = "depends on " + ", ".join(shape)
        return ("anything" if kind == "segment" else ""), depends, True
    requires = "" if kind == "source" else signature.requires_text()
    return requires, signature.emits_text(), True


def _check_params(name: str, kind: Registered) -> tuple[str, ...] | None:
    try:
        found = catalog.check_params(name, kind)
    except Exception as e:
        logger.debug(f"No check for {kind} {name}: {e}")
        return None
    return None if found is None else tuple(found)


def _from_module(kind: Registered, name: str) -> tuple[str, str, str]:
    """The ``module``, ``replaces`` and ``out_of_sync`` of a component."""
    registered = _registries()[kind].all.get(name)
    for module in _modules.values():
        # two files may provide the name: the one registered now
        if registered is not None and module.provides.get((kind, name)) is registered:
            return module.path, module.replaces(kind, name), module.error
    return "", "", ""


def _choices(kind: Registered, name: str) -> dict[str, tuple[str, ...]]:
    """The parameters that take one of a few texts (``Literal``), and which."""
    component = _registries()[kind].all.get(name)
    taker = getattr(component, "_original_func", None) or component
    found = {}
    try:
        for param in inspect.signature(taker).parameters.values():
            note = param.annotation
            if typing.get_origin(note) is typing.Annotated:
                note = typing.get_args(note)[0]
            if typing.get_origin(note) is typing.Literal:
                found[param.name] = tuple(map(str, typing.get_args(note)))
    except (TypeError, ValueError):
        pass  # no signature to read: the parameter is typed in as text
    return found


@lru_cache(maxsize=1)
def load_components() -> tuple[Component, ...]:
    """Every source and segment registered with talkpipe, plugins included.

    Imports all of them, which takes a moment the first time.
    """
    from talkpipe.app import chatterlang_reference_generator as reference
    from talkpipe.chatterlang import registry

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        items = reference.analyze_registered_items()
        found: dict[tuple[str, str], Component] = {}
        for item in items:
            kind: Registered = "source" if item.is_source else "segment"
            first = (item.chatterlang_name or item.name).split(",")[0].strip()
            choices = _choices(kind, first)
            params = tuple(
                Param(
                    p.name,
                    p.annotation or "",
                    p.default or "",
                    p.description or "",
                    p.required,
                    p.configured_by or "",
                    p.configured_default or "",
                    p.format or "",
                    choices.get(p.name, ()),
                )
                for p in item.parameters
                if p.name not in HIDDEN_PARAMS
            )
            required = [p.name for p in params if p.required]
            doc = (item.docstring or "").strip()
            summary = doc.partition("\n")[0].strip()
            names = [n.strip() for n in (item.chatterlang_name or item.name).split(",")]
            for name in names:
                if not name or name in registry.DEPRECATED_ALIASES:
                    continue
                requires, emits, declared, interacts = _signature_text(
                    name, kind, required
                )
                found[(kind, name)] = Component(
                    name,
                    kind,
                    summary,
                    doc,
                    params,
                    requires,
                    emits,
                    declared,
                    item.accepts_extra,
                    _check_params(name, kind),
                    interacts,
                    *_from_module(kind, name),
                    **_about(name, kind),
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

    Every registered segment has an entry: the ones talkpipe leaves out as
    definitely unable to take the items are ``"no"``. ``None`` when talkpipe
    cannot work it out.
    """
    try:
        candidates = catalog.can_follow(protect_config_keys(script))
    except Exception as e:
        logger.warning(f"Could not work out what fits: {e}")
        return None
    fits: dict[str, Fit] = {}
    for candidate in candidates:
        fit = _fit(candidate, dict(candidate.params))
        if candidate.name in ALWAYS_FITS and fit.status != "no":
            fit = replace(fit, status="yes", specific=True)
        for name in (candidate.name, *candidate.aliases):
            fits[name] = fit
    no = Fit("no", note="cannot work with the items it would receive here")
    for component in load_components():
        if component.kind == "segment":
            fits.setdefault(component.name, no)
    return fits


def fits_before(
    name: str, params: dict[str, Any] | None = None
) -> dict[tuple[str, str], Fit] | None:
    """How each source and segment fits in front of the segment ``name``.

    Keyed by ``(kind, name)``. ``None`` when talkpipe cannot work it out.
    """
    # the window asks after every change: the parameters, as text, make it
    # a cache key whatever their values are
    return _fits_before(name, json.dumps(params or {}, sort_keys=True, default=str))


@lru_cache(maxsize=256)
def _fits_before(name: str, params: str) -> dict[tuple[str, str], Fit] | None:
    try:
        candidates = catalog.can_precede(name, **json.loads(params))
    except Exception as e:
        logger.warning(f"Could not work out what can come before {name}: {e}")
        return None
    fits: dict[tuple[str, str], Fit] = {}
    for candidate in candidates:
        fit = _fit(candidate, {})
        for alias in (candidate.name, *candidate.aliases):
            fits[(candidate.kind, alias)] = fit
    no = Fit("no", note=f"{name} cannot work with the items it emits")
    for component in load_components():  # every one a source or a segment
        fits.setdefault((component.kind, component.name), no)
    return fits


def _fit(candidate: Any, params: dict[str, Any]) -> Fit:
    return Fit(
        candidate.fit,
        params,
        describe(candidate.emits),
        candidate.note,
        candidate.specific,
    )


@lru_cache(maxsize=64)
def analyse(script: str) -> Analysis:
    """What each line of ``script`` emits and where the types do not fit.

    A script that does not parse gives one ``"error"`` issue, on line 0
    because it belongs to no step. When the inference fails the result is
    empty.
    """
    if not script.strip():
        return Analysis()
    try:
        # a $key is checked as the text it stands for: its value belongs to
        # the machine that runs the workflow and need not be set on this one
        parsed = script_parser.parse(protect_config_keys(remove_comments(script)))
    except Exception as e:
        # line 0: about the script as a whole, not about its first step
        return Analysis(issues=(Issue(0, f"The script does not parse: {e}", "error"),))
    try:
        inferred = infer_script(parsed)
    except Exception as e:
        logger.warning(f"Type inference failed: {e}")
        return Analysis()
    emitted = tuple(describe(stage.emits) for stage in inferred.stages)
    stages = tuple(
        Stage(stage.line, emits)
        for stage, emits in zip(inferred.stages, emitted, strict=True)
        if stage.line is not None
    )
    issues = tuple(
        Issue(issue.line or 1, issue.message, issue.severity)
        for issue in inferred.issues
    )
    return Analysis(stages, issues, emitted)


@dataclass
class Module:
    """An extra module file and what became of loading it."""

    path: str
    #: When the file was last changed, as of the last attempt to load it;
    #: None when it was not there.
    stamp: float | None = None
    #: When it last loaded (``time.time()``); 0 if it never has.
    loaded_at: float = 0.0
    #: Why the last attempt failed; empty when what is listed is the file.
    error: str = ""
    #: What it registered when it last loaded, by (kind, name).
    provides: dict[tuple[Registered, str], Any] = field(default_factory=dict)
    #: What was registered under some of those names before it.
    replaced: dict[tuple[Registered, str], Any] = field(default_factory=dict)

    @property
    def name(self) -> str:
        return Path(self.path).name

    @property
    def status(self) -> Literal["loaded", "out of sync", "not loaded"]:
        """``"out of sync"``: the file no longer loads, and the components
        listed are the ones of its last good load."""
        if not self.error:
            return "loaded"
        return "out of sync" if self.loaded_at else "not loaded"

    def replaces(self, kind: Registered, name: str) -> str:
        """What its component ``name`` took the place of ("the built-in
        segment"); empty when it replaced nothing."""
        original = self.replaced.get((kind, name))
        if original is None:
            return ""
        for other in _modules.values():
            if other is not self and original in other.provides.values():
                return f"the {kind} from {other.name}"
        # a decorated function's class says talkpipe: ask the function
        defined = getattr(original, "_original_func", original)
        package = str(getattr(defined, "__module__", "")).partition(".")[0]
        if package == "talkpipe":
            return f"the built-in {kind}"
        return f"the {kind} from {package or 'elsewhere'}"


#: The module files loaded, by resolved path, in the order they were named.
_modules: dict[str, Module] = {}


def _registries() -> dict[Registered, Any]:
    from talkpipe.chatterlang import registry

    return {"source": registry.input_registry, "segment": registry.segment_registry}


def _module_key(path: str) -> str:
    return str(Path(path).expanduser().resolve())


def modules() -> list[Module]:
    """The module files :func:`sync_modules` was last given."""
    return list(_modules.values())


def module_for(path: str) -> Module | None:
    return _modules.get(_module_key(path))


def module_problems() -> list[str]:
    """One message per module file that could not be loaded."""
    return [f"{m.path}: {m.error}" for m in _modules.values() if m.error]


def _withdraw(module: Module) -> None:
    """Take back what ``module`` registered, putting back what it replaced."""
    registries = _registries()
    for (kind, name), cls in module.provides.items():
        original = module.replaced.get((kind, name))
        if registries[kind].all.get(name) is not cls:
            # another module has replaced it since: that one now stands in
            # for whatever this one had replaced
            for other in _modules.values():
                if other.replaced.get((kind, name)) is cls:
                    if original is None:
                        del other.replaced[(kind, name)]
                    else:
                        other.replaced[(kind, name)] = original
            continue
        registries[kind].remove(name)
        if original is not None:
            registries[kind].register(original, name)
    module.provides, module.replaced = {}, {}


def _load(module: Module, key: str) -> None:
    """Load the file again. If it fails, what it registered the last time
    it loaded stays registered, and nothing of the failed attempt does."""
    if module.stamp is None:
        module.error = "the file does not exist"
        return
    from talkpipe.util.config import load_module_file

    registries = _registries()
    held, held_replaced = dict(module.provides), dict(module.replaced)
    _withdraw(module)
    # .all imports every installed component first, so that one this file
    # replaces is there to be replaced, and to be put back
    before = {kind: found.all for kind, found in registries.items()}
    # the files beside it that it imports: as they are now, and each one's
    # components stay its own
    beside = {f.stem for f in files_beside(Path(key))}
    for stem in beside:
        sys.modules.pop(stem, None)
    try:
        load_module_file(fname=key, fail_on_missing=True)
    except Exception as e:  # whatever the module's own code raises
        cause = e.__cause__ or e
        module.error = f"{type(cause).__name__}: {cause}"
    else:
        module.error = ""
        module.loaded_at = time.time()
    for kind, found in registries.items():
        for name, cls in found.all.items():
            if before[kind].get(name) is cls:
                continue
            made = getattr(cls, "_original_func", cls).__module__
            # registered before the file failed, or by a file beside it: undo it
            if module.error or made in beside:
                found.remove(name)
                if name in before[kind]:
                    found.register(before[kind][name], name)
                continue
            module.provides[(kind, name)] = cls
            if name in before[kind]:
                module.replaced[(kind, name)] = before[kind][name]
    if module.error:
        for (kind, name), cls in held.items():
            registries[kind].register(cls, name)
        module.provides, module.replaced = held, held_replaced


def sync_modules(paths: Iterable[str]) -> list[Module]:
    """Make the module files loaded exactly ``paths``, as they are on disk.

    A file not loaded yet, or changed since, is loaded: the components it
    registers become available, the ones it no longer registers go, and a
    component it had replaced comes back. A file no longer named is
    unloaded. A module is Python code and runs here, in the composer.

    Returns the modules this changed anything about (loaded, failed or
    unloaded); empty when every file is as it was.
    """
    wanted = {_module_key(raw): raw for raw in paths}
    touched: list[Module] = []
    for key in [k for k in _modules if k not in wanted]:
        module = _modules.pop(key)
        _withdraw(module)
        touched.append(module)
    for key, raw in wanted.items():
        try:
            stamp: float | None = Path(key).stat().st_mtime
        except OSError:
            stamp = None
        known = _modules.get(key)
        if known is not None and known.stamp == stamp:
            continue
        module = known or Module(raw)
        _modules[key] = module
        module.stamp = stamp
        _load(module, key)
        touched.append(module)
    if touched:
        clear_caches()
    return touched


def load_modules(paths: list[str]) -> list[str]:
    """:func:`sync_modules`, returning one message per file that could not
    be loaded; the others are loaded regardless."""
    sync_modules(paths)
    return module_problems()


def clear_caches() -> None:
    load_components.cache_clear()
    fits_after.cache_clear()
    _fits_before.cache_clear()
    analyse.cache_clear()
