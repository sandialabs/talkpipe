"""What components exist, what they take and emit, and what can come next.

Built on the declared signatures (:mod:`talkpipe.pipe.signature`), for
agents assembling a pipeline and for editors that want to show what fits at
the cursor. Nothing is constructed: every answer comes from the registered
classes and the parameters given.

    >>> from talkpipe import catalog
    >>> catalog.signature_of("readFile").io.emits  # doctest: +SKIP
    >>> for c in catalog.can_follow('INPUT FROM echo[data="a.pdf"] | readFile'):
    ...     print(c.chatterlang(), "->", c.emits)  # doctest: +SKIP
"""

from __future__ import annotations

import difflib
import inspect
import logging
import re
import warnings
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from talkpipe.chatterlang import registry
from talkpipe.pipe.category import Category
from talkpipe.pipe.category import category_of as _declared_category
from talkpipe.pipe.category import is_setup as _declared_setup
from talkpipe.pipe.check import CheckResult, check_of, run_check
from talkpipe.pipe.core import effective_params
from talkpipe.pipe.interact import interaction_of
from talkpipe.pipe.signature import (
    IO,
    STR,
    UNKNOWN,
    Assigns,
    FieldRole,
    Fit,
    Input,
    ListOf,
    MapOf,
    OneOf,
    Params,
    Record,
    Requires,
    Scalar,
    Type,
    Unknown,
    _mentions_input,
    as_type,
    check,
    describe,
    fit,
    resolve_path,
    substitute,
    type_to_dict,
)

__all__ = [
    "Candidate",
    "ComponentSignature",
    "can_follow",
    "can_precede",
    "category_of",
    "check_component",
    "check_params",
    "check_step",
    "describe_candidates",
    "emitted_type",
    "parameters_of",
    "segments",
    "signature_of",
    "sources",
]

Kind = Literal["source", "segment"]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ComponentSignature:
    """A registered component's signature for one set of parameters.

    ``shape_params`` are the parameters the signature depends on: changing
    one of them can change what the component requires or emits.
    ``declared`` is False when the component says nothing about its types.
    ``description`` is the first sentence of its docstring. ``interacts``
    is ``"asks"`` for a component that asks the user something as it runs,
    ``"shows"`` for one that shows them something
    (``talkpipe.pipe.interact``), and empty for the rest. ``category`` is
    what the component is for (``talkpipe.pipe.category.CATEGORIES``, or a
    plugin's own), ``title`` what a list for people calls it and ``words``
    more words to find it by; each is empty when not declared.
    """

    name: str
    kind: Kind
    io: IO
    params: dict[str, Any] = field(default_factory=dict)
    shape_params: tuple[str, ...] = ()
    declared: bool = True
    description: str = ""
    interacts: str = ""
    category: str = ""
    title: str = ""
    words: str = ""

    def requires_text(self) -> str:
        """What the component needs of its input, in words.

        ``"nothing"`` for a source, which takes no input.
        """
        if self.kind == "source":
            return "nothing"
        parts = []
        for requirement in self.io.requires:
            if isinstance(requirement, Assigns):
                parts.append(f"an item that can take the field '{requirement.name}'")
            elif requirement.path is not None:
                wanted = (
                    "a value"
                    if isinstance(requirement.type, Unknown)
                    else describe(requirement.type)
                )
                parts.append(f"{wanted} in the field '{requirement.path}'")
            elif requirement.converts:
                parts.append(f"{describe(requirement.type)} (anything is converted)")
            elif not isinstance(requirement.type, Unknown):
                parts.append(describe(requirement.type))
        return "; ".join(parts) or "anything"

    def emits_text(self) -> str:
        """What the component emits, in words."""
        return describe(self.io.emits)

    def to_dict(self) -> dict[str, Any]:
        """A JSON-serialisable form, for APIs and agent tools."""
        return {
            "name": self.name,
            "kind": self.kind,
            "declared": self.declared,
            "shape_params": list(self.shape_params),
            "input": [_requirement_to_dict(r) for r in self.io.requires],
            "output": type_to_dict(self.io.emits),
            "description": self.description,
            "interacts": self.interacts,
            "category": self.category,
            "title": self.title,
            "words": self.words,
        }


@dataclass(frozen=True)
class Candidate:
    """A segment that can be piped after some upstream.

    ``params`` are the parameters suggested to make it fit (often
    ``field``, pointed at the upstream's primary content). ``emits`` is what
    the pipeline would emit with the segment added. ``fit`` is ``"yes"``,
    ``"possible"`` (it depends on which kind of item turns up) or
    ``"unknown"`` (the segment, or the upstream, declares nothing).
    ``specific`` tells a segment that asks for the kind of item the upstream
    emits (text, a path, a vector) from one that fits because it takes
    anything (``print``, ``firstN``). ``required`` names the parameters the
    segment cannot be built without that ``params`` does not set: a script
    must give them too. ``description`` is the first sentence of its docstring.
    """

    name: str
    emits: Type
    fit: Literal["yes", "possible", "unknown"]
    params: dict[str, Any] = field(default_factory=dict)
    aliases: tuple[str, ...] = ()
    note: str = ""
    specific: bool = False
    kind: Kind = "segment"
    required: tuple[str, ...] = ()
    description: str = ""

    def chatterlang(self) -> str:
        """The segment as it would be written in a script."""
        if not self.params:
            return self.name
        inner = ", ".join(f"{k}={_literal(v)}" for k, v in self.params.items())
        return f"{self.name}[{inner}]"

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "aliases": list(self.aliases),
            "fit": self.fit,
            "params": dict(self.params),
            "chatterlang": self.chatterlang(),
            "output": type_to_dict(self.emits),
            "note": self.note,
            "specific": self.specific,
            "kind": self.kind,
            "required": list(self.required),
            "description": self.description,
        }


def _required(cls: Any, given: dict[str, Any]) -> tuple[str, ...]:
    """The parameters ``cls`` cannot be built without that ``given`` lacks."""
    func = getattr(cls, "_original_func", None)
    try:
        if func is not None:
            params = list(inspect.signature(func).parameters.values())
            if getattr(cls, "_data_param", None) is not None:
                params = params[1:]
        else:
            params = list(inspect.signature(cls.__init__).parameters.values())[1:]
    except (TypeError, ValueError):
        return ()
    defaults = effective_params(cls)
    return tuple(
        p.name
        for p in params
        if p.default is inspect.Parameter.empty
        and p.kind not in (p.VAR_POSITIONAL, p.VAR_KEYWORD)
        and p.name not in defaults
        and p.name not in given
    )


def _description(cls: Any) -> str:
    """The first sentence of a component's docstring, on one line (a first
    sentence that wraps onto the next line is not cut short)."""
    doc = inspect.getdoc(getattr(cls, "_original_func", None) or cls) or ""
    paragraph = " ".join(doc.strip().split("\n\n", 1)[0].split())
    return re.split(r"(?<=[.!?])\s+(?=[A-Z])", paragraph, maxsplit=1)[0]


def _literal(value: Any) -> str:
    if isinstance(value, str):
        return '"' + value.replace('"', '\\"') + '"'
    return str(value)


def _requirement_to_dict(requirement: Requires | Assigns) -> dict[str, Any]:
    if isinstance(requirement, Assigns):
        return {
            "kind": "assigns",
            "field": requirement.name,
            "param": requirement.param,
        }
    return {
        "kind": "requires",
        "path": requirement.path,
        "param": requirement.param,
        "type": type_to_dict(requirement.type),
        "lenient": requirement.lenient,
        "converts": requirement.converts,
    }


def _signature(cls: Any, params: dict[str, Any]) -> tuple[IO, tuple[str, ...]]:
    """``cls``'s signature for ``params`` and the parameters it read."""
    describe_io = getattr(cls, "io_signature", None)
    if describe_io is None:
        return IO(), ()
    try:
        given = Params(effective_params(cls, (), params))
        result = describe_io(given)
    except Exception:
        return IO(), ()
    if not isinstance(result, IO):
        return IO(), ()
    return result, tuple(sorted(given.read))


def _registry(kind: Kind) -> Any:
    return registry.input_registry if kind == "source" else registry.segment_registry


def _lookup(kind: Kind, name: str) -> Any | None:
    """The class registered as ``name``, or None when there is none."""
    try:
        with warnings.catch_warnings():
            # looking a deprecated alias up is not using it
            warnings.simplefilter("ignore", DeprecationWarning)
            return _registry(kind).get(name)
    except Exception as e:
        logger.debug(f"No {kind} named '{name}': {e}")
        return None


def _unknown(name: str, kind: Kind | None, message: str = "") -> KeyError:
    """The ``KeyError`` for a name nobody registered, with the closest
    registered names, as compiling a script with a misspelt step gives."""
    kinds: tuple[Kind, ...] = (kind,) if kind else ("segment", "source")
    names = sorted({n for k in kinds for n in _registry(k).available_names})
    message = message or f"No registered {kind or 'component'} named '{name}'"
    close = [m for m in difflib.get_close_matches(name, names, n=3) if m != name]
    if close:
        message += ". Did you mean " + " or ".join(repr(m) for m in close) + "?"
    return KeyError(message)


def _about(cls: Any) -> dict[str, str]:
    declared = _declared_category(cls)
    return {
        "category": declared.name,
        "title": declared.title,
        "words": declared.words,
    }


def signature_of(
    name: str, kind: Kind | None = None, **params: Any
) -> ComponentSignature:
    """The signature of the registered component ``name`` with ``params``.

    ``kind`` picks between a source and a segment of the same name; left
    out, segments are looked up first. Raises ``KeyError`` for an unknown
    name.
    """
    kinds: tuple[Kind, ...] = (kind,) if kind else ("segment", "source")
    for candidate_kind in kinds:
        cls = _lookup(candidate_kind, name)
        if cls is None:
            continue
        signature, read = _signature(cls, params)
        return ComponentSignature(
            name,
            candidate_kind,
            signature,
            dict(params),
            read,
            declared=not signature.is_unknown,
            description=_description(cls),
            interacts=interaction_of(cls),
            **_about(cls),
        )
    raise _unknown(name, kind)


def parameters_of(name: str, kind: Kind | None = None) -> list[dict[str, Any]]:
    """The parameters the registered component ``name`` takes.

    One dictionary per parameter, ready for JSON or a prompt: ``name``,
    ``annotation`` (its type, as text), ``default`` (as text, empty when
    there is none), ``description``, ``required``, and ``configured_by`` /
    ``configured_default`` for one read from the configuration when left
    unset. It is what ``chatterlang_reference_browser``'s ``show`` lists, for
    a program (or a model) that fills in a candidate's parameters. ``kind``
    is as for :func:`signature_of`; raises ``KeyError`` for an unknown name.
    """
    # imported here: only a caller that asks for parameters needs it
    from talkpipe.util.doc_extraction import (
        detect_component_type,
        extract_component_info,
    )

    kinds: tuple[Kind, ...] = (kind,) if kind else ("segment", "source")
    for candidate_kind in kinds:
        cls = _lookup(candidate_kind, name)
        if cls is None:
            continue
        info = extract_component_info(
            name, cls, detect_component_type(cls, candidate_kind.capitalize())
        )
        return [asdict(p) for p in info.parameters] if info else []
    raise _unknown(name, kind)


def _found(name: str, kind: Kind | None) -> tuple[Kind, Any]:
    """The kind and class registered as ``name``; ``KeyError`` when unknown."""
    kinds: tuple[Kind, ...] = (kind,) if kind else ("segment", "source")
    for candidate_kind in kinds:
        cls = _lookup(candidate_kind, name)
        if cls is not None:
            return candidate_kind, cls
    raise _unknown(name, kind)


def category_of(name: str, kind: Kind | None = None) -> Category:
    """What the registered component ``name`` declares it is for: its
    category, title and search words, without working out its types.

    ``kind`` is as for :func:`signature_of`; raises ``KeyError`` for an
    unknown name.
    """
    return _declared_category(_found(name, kind)[1])


def is_setup(name: str, kind: Kind | None = None) -> bool:
    """Whether the registered component ``name`` declares that it only sets
    something up when the script is built (``declare_setup``), so that a
    statement of it alone asks for no items. False for an unknown name.
    """
    try:
        return _declared_setup(_found(name, kind)[1])
    except KeyError:
        return False


def check_params(name: str, kind: Kind | None = None) -> tuple[str, ...] | None:
    """The parameters the check of the registered component ``name`` depends
    on, or None when it declares no check and so cannot be tested.

    A tool that remembers a passed check keeps it while these parameters
    keep their values. ``kind`` is as for :func:`signature_of`; raises
    ``KeyError`` for an unknown name.
    """
    found_kind, cls = _found(name, kind)
    declared = check_of(cls)
    if declared is None:
        return None
    if declared.depends_on is not None:
        return declared.depends_on
    return tuple(p["name"] for p in parameters_of(name, found_kind))


def check_component(name: str, kind: Kind | None = None, **params: Any) -> CheckResult:
    """Run the check the registered component ``name`` declares, for
    ``params``: whether the outside service it relies on can be used.

    This may send a request to that service. A failure is a result
    (``ok`` False, with the reason); ``KeyError`` is raised for an unknown
    name and ``LookupError`` for a component that declares no check.
    """
    return run_check(_found(name, kind)[1], params)


def check_step(step: str, kind: Kind = "segment") -> CheckResult:
    """:func:`check_component` for a step written in ChatterLang, such as
    ``llmPrompt[model="llama3.2", source=$my_source]``.

    The parameters are read as compiling a script reads them, so a ``$key``
    stands for its configured value; one that is not set, or a value that
    only a whole script gives (a constant, a variable), is a failed result.
    """
    # imported here: the compiler imports half of talkpipe
    from talkpipe.chatterlang.compiler import _resolve_params, remove_comments
    from talkpipe.chatterlang.parsers import script_parser
    from talkpipe.pipe.core import RuntimeComponent

    text = ("INPUT FROM " if kind == "source" else "| ") + remove_comments(step)
    try:
        pipeline = script_parser.parse(text).pipelines[0]
        if kind == "source":
            node = pipeline.input_node
            name = node.source.name
        else:
            node = pipeline.transforms[0]
            name = node.operation.name
        params = _resolve_params(
            node.params, RuntimeComponent(), kind=kind.capitalize(), name=name
        )
    except Exception as e:
        return CheckResult(False, f"{step} cannot be tested on its own: {e}")
    return check_component(name, kind, **params)


def _all(kind: Kind) -> list[ComponentSignature]:
    out = []
    for name, cls in sorted(_registry(kind).all.items()):
        if name in registry.DEPRECATED_ALIASES:
            continue
        signature, read = _signature(cls, {})
        out.append(
            ComponentSignature(
                name,
                kind,
                signature,
                {},
                read,
                declared=not signature.is_unknown,
                description=_description(cls),
                interacts=interaction_of(cls),
                **_about(cls),
            )
        )
    return out


def sources() -> list[ComponentSignature]:
    """Every registered source with its default signature."""
    return _all("source")


def segments() -> list[ComponentSignature]:
    """Every registered segment with its default signature."""
    return _all("segment")


def emitted_type(upstream: Any) -> Type:
    """The type of the items ``upstream`` emits.

    ``upstream`` may be a type from :mod:`talkpipe.pipe.signature`, a Python
    annotation (``str``, a pydantic model, a TypedDict), a signature, a
    constructed source, segment or pipeline, or a ChatterLang script. A script
    that names a source or segment that is not registered raises
    :class:`~talkpipe.chatterlang.compiler.CompileError` naming the closest
    matches, as compiling it would, and so does a script that does not
    parse.
    """
    if isinstance(upstream, Type):
        return upstream
    if isinstance(upstream, ComponentSignature):
        return substitute(upstream.io.emits, UNKNOWN)
    if isinstance(upstream, IO):
        return substitute(upstream.emits, UNKNOWN)
    if isinstance(upstream, str):
        return _script_output(upstream)
    describe_io = getattr(upstream, "describe_io", None)
    if callable(describe_io) and not isinstance(upstream, type):
        return substitute(describe_io().emits, UNKNOWN)
    return as_type(upstream)


def _script_output(script: str) -> Type:
    # imported here: the compiler imports half of talkpipe
    from parsy import ParseError

    from talkpipe.chatterlang.compiler import (
        CompileError,
        _format_parse_error,
        _not_found_message,
        parse_error_location,
        remove_comments,
    )
    from talkpipe.chatterlang.inference import infer_script
    from talkpipe.chatterlang.parsers import parse_for_analysis

    text = remove_comments(script)
    try:
        parsed = parse_for_analysis(text)
    except ParseError as e:
        # a script that does not parse says nothing about what fits after it
        line, column = parse_error_location(text, e)
        raise CompileError(
            _format_parse_error(text, e), line=line, column=column, kind="syntax"
        ) from None
    try:
        inferred = infer_script(parsed)
    except Exception:
        return UNKNOWN
    # A misspelt step would otherwise read as "nothing is known", and every
    # segment would be offered after it: report it as the compiler does.
    for stage in inferred.stages:
        if (
            stage.kind in ("source", "segment")
            and _lookup(stage.kind, stage.name) is None
        ):
            raise CompileError(
                _not_found_message(
                    stage.kind.capitalize(), stage.name, _registry(stage.kind)
                ),
                line=stage.line,
                column=stage.column,
                kind="unknown_name",
                bad_name=stage.name,
            )
    return inferred.output


_ROLE_ORDER = {FieldRole.CONTENT: 1, None: 2, FieldRole.METADATA: 3}


def _text_format(t: Type) -> str:
    """The kind of text ``t`` is, or accepts among others ("path", "url")."""
    if isinstance(t, OneOf):
        return next(filter(None, map(_text_format, t.members)), "")
    return t.format if isinstance(t, Scalar) else ""


def _best_path(
    upstream: Type, wanted: Type, taken: Iterable[str] = ()
) -> tuple[str, bool] | None:
    """The field of ``upstream`` best suited to a need for ``wanted``, and
    whether it is a metadata field.

    The primary content field first, then other content, then unmarked
    fields, then metadata; among equals a definite fit before a possible
    one, and the most recently added field first. When nothing is known
    about what is wanted, only the primary content field is offered; when a
    kind of text is wanted (a path, a web address), only a field of that
    kind.
    """
    if not isinstance(upstream, Record):
        return None
    anything = isinstance(wanted, Unknown)
    wanted_format = _text_format(wanted)
    used = set(taken)
    ranked = []
    for index, (name, spec) in enumerate(upstream.fields.items()):
        if spec.role is FieldRole.INTERNAL or name.startswith("_") or name in used:
            continue
        if anything and not spec.primary:
            continue
        verdict = fit(spec.type, wanted)
        if verdict is Fit.NO:
            continue
        rank = 0 if spec.primary else _ROLE_ORDER.get(spec.role, 2)
        # when a kind of text is wanted (a path, a web address), only a
        # field declared to be that: prose is not a guess at a file name
        if wanted_format and _text_format(spec.type) != wanted_format:
            continue
        ranked.append((rank, -int(verdict), -index, name))
    if not ranked:
        return None
    name = min(ranked)[3]
    return name, upstream.fields[name].role is FieldRole.METADATA


def _asks_for(signature: IO, incoming: Type) -> bool:
    """Whether ``signature`` requires a particular kind of value and
    ``incoming`` is known to supply it: what tells a segment made for the
    items from one that takes anything."""
    for requirement in signature.requires:
        if not isinstance(requirement, Requires):
            continue
        if not isinstance(requirement.type, Scalar | ListOf | MapOf | OneOf | Record):
            continue
        actual = resolve_path(incoming, requirement.path)
        if isinstance(actual, Unknown):
            continue
        # a dictionary of unknown values is made for what asks for a
        # dictionary, not for a declared model it merely might be
        if (
            isinstance(actual, MapOf)
            and isinstance(actual.value, Unknown)
            and not any(
                isinstance(m, MapOf) or (isinstance(m, Scalar) and m.py is dict)
                for m in (
                    requirement.type.members
                    if isinstance(requirement.type, OneOf)
                    else (requirement.type,)
                )
            )
        ):
            continue
        # one that converts anything is made for the type it converts to
        if not requirement.converts or fit(actual, requirement.type) is Fit.YES:
            return True
    return False


def _suggest_params(cls: Any, upstream: Type) -> tuple[dict[str, Any], str]:
    """Parameters that point ``cls`` at the right part of ``upstream``, and
    a note when the best that could be found is a metadata field.

    A step that works on text is never pointed at a metadata field: an id,
    a status or a folder's name is text, but not text to split, search for
    or ask a model about, and a suggestion that has to be recognised as
    wrong is worse than none. A path, a web address or a number is taken
    from metadata, where such values are usually kept.

    A parameter is suggested when the component does not fit as it stands,
    or when it transforms whatever it is given and the upstream has a
    primary content field to give it. Filters and other pass-through
    segments that already fit are left alone.
    """
    signature, _ = _signature(cls, {})
    passes_through = isinstance(signature.emits, Input)
    suggested: dict[str, Any] = {}
    note = ""
    for requirement in signature.requires:
        if not isinstance(requirement, Requires) or not requirement.param:
            continue
        fits_as_is = not check(upstream, IO((requirement,), UNKNOWN))
        open_ended = requirement.path is None and (
            isinstance(requirement.type, Unknown) or requirement.converts
        )
        if fits_as_is and (passes_through or not open_ended):
            continue
        best = _best_path(upstream, requirement.type, suggested.values())
        if best is None or best[0] == requirement.path:
            continue
        # a path or a web address is what was asked for, wherever it is kept
        if best[1] and not _text_format(requirement.type):
            if open_ended or fit(STR, requirement.type) is not Fit.NO:
                continue  # text to work on is not looked for in metadata
            note = f"reads the metadata field '{best[0]}'"
        suggested[requirement.param] = best[0]
    return suggested, note


def _undecided(
    name: str,
    aliases: tuple[str, ...],
    cls: Any,
    error: Exception,
    kind: Kind = "segment",
) -> Candidate:
    """The candidate for a component whose declaration could not be worked
    with: one faulty declaration (a plugin's, say) must not take the answer
    for every other component with it."""
    logger.warning(
        f"The declared types of {kind} '{name}' could not be worked out "
        f"({type(error).__name__}: {error}); it is listed as unknown."
    )
    try:
        required, description = _required(cls, {}), _description(cls)
    except Exception:
        required, description = (), ""
    return Candidate(
        name,
        UNKNOWN,
        "unknown",
        aliases=aliases,
        note="its declared types could not be worked out",
        kind=kind,
        required=required,
        description=description,
    )


def can_follow(
    upstream: Any,
    *,
    include_unknown: bool = True,
    names: Iterable[str] | None = None,
) -> list[Candidate]:
    """The segments that can be piped after ``upstream``.

    ``upstream`` is anything :func:`emitted_type` accepts. Each candidate
    carries the parameters that make it fit and what the pipeline would then
    emit. Segments that definitely cannot work with the upstream's items are
    left out. Segments that declare nothing are included with
    ``fit="unknown"`` unless ``include_unknown`` is False. ``names`` limits
    the answer to those segments.

    Candidates that fit come first (those that ask for what the upstream
    emits before those that take anything), then possible ones, then
    unknown ones.
    """
    incoming = emitted_type(upstream)
    wanted = set(names) if names is not None else None
    by_class: dict[int, tuple[Any, list[str]]] = {}
    # registration order, so a component's first name leads and its aliases follow
    for name, cls in registry.segment_registry.all.items():
        if name in registry.DEPRECATED_ALIASES:
            continue
        if wanted is not None and name not in wanted:
            continue
        by_class.setdefault(id(cls), (cls, []))[1].append(name)

    found = []
    for cls, cls_names in by_class.values():
        name, aliases = cls_names[0], tuple(cls_names[1:])
        signature, read = _signature(cls, {})
        if signature.is_unknown:
            if include_unknown:
                # cast: declared, but by a required parameter not given yet
                defaults = effective_params(cls)
                waiting = [p for p in read if p not in defaults]
                found.append(
                    Candidate(
                        name,
                        UNKNOWN,
                        "unknown",
                        aliases=aliases,
                        note=(
                            f"what it emits depends on {', '.join(waiting)}, "
                            "not set yet"
                            if waiting
                            else "declares no input or output types"
                        ),
                        required=_required(cls, {}),
                        description=_description(cls),
                    )
                )
            continue
        try:
            params, note = _suggest_params(cls, incoming)
            if params:
                signature, _ = _signature(cls, params)
            diagnostics = check(incoming, signature, name)
            if any(d.severity == "mismatch" for d in diagnostics):
                continue
            verdict: Literal["yes", "possible", "unknown"] = "yes"
            if isinstance(incoming, Unknown):
                verdict, note = "unknown", "nothing is known about the incoming items"
            elif diagnostics:
                verdict, note = "possible", diagnostics[0].message
            elif note:
                verdict = "possible"
            # it asks for something, and what it asks for is what arrives
            specific = verdict == "yes" and _asks_for(signature, incoming)
            found.append(
                Candidate(
                    name,
                    substitute(signature.emits, incoming),
                    verdict,
                    params,
                    aliases,
                    note,
                    specific,
                    required=_required(cls, params),
                    description=_description(cls),
                )
            )
        except Exception as e:
            found.append(_undecided(name, tuple(aliases), cls, e))
    order = {"yes": 0, "possible": 1, "unknown": 2}
    return sorted(found, key=lambda c: (order[c.fit], not c.specific, c.name.lower()))


def can_precede(
    downstream: str, *, include_unknown: bool = True, **params: Any
) -> list[Candidate]:
    """The sources and segments whose items the segment ``downstream`` can take.

    The other direction of :func:`can_follow`: for a step that is already
    chosen (``readFile``), what could be put in front of it (``listFiles``).
    ``params`` are the parameters ``downstream`` is given. Each candidate's
    ``kind`` says whether it is a source or a segment, ``emits`` is what the
    two would emit together, and ``specific`` is set when it emits the kind
    of item ``downstream`` asks for.

    A candidate is judged by what it emits with its default parameters. One
    whose output depends on its own input (``print``, ``firstN``) or on
    parameters not given yet is ``"unknown"``, as is every candidate when
    ``downstream`` declares nothing. Those that emit something
    ``downstream`` cannot take are left out. Raises ``KeyError`` when
    ``downstream`` is not a registered segment.
    """
    target = _lookup("segment", downstream)
    if target is None:
        raise _unknown(
            downstream, "segment", f"No segment named {downstream!r} is registered"
        )
    wanted, _ = _signature(target, params)
    order = {"yes": 0, "possible": 1, "unknown": 2}
    found = []
    kinds: tuple[Kind, ...] = ("source", "segment")
    for kind in kinds:
        by_class: dict[int, tuple[Any, list[str]]] = {}
        for name, cls in _registry(kind).all.items():
            if name not in registry.DEPRECATED_ALIASES:
                by_class.setdefault(id(cls), (cls, []))[1].append(name)
        for cls, (name, *aliases) in by_class.values():
            try:
                emitted = _signature(cls, {})[0].emits
                if (
                    wanted.is_unknown
                    or isinstance(emitted, Unknown)
                    or _mentions_input(emitted)
                ):
                    if include_unknown:
                        note = (
                            f"{downstream} declares no input type"
                            if wanted.is_unknown
                            else "what it emits depends on what it is given"
                        )
                        found.append(
                            Candidate(
                                name,
                                UNKNOWN,
                                "unknown",
                                {},
                                tuple(aliases),
                                note,
                                kind=kind,
                                required=_required(cls, {}),
                                description=_description(cls),
                            )
                        )
                    continue
                # the field the downstream would be pointed at, unless it was told
                suggested, note = _suggest_params(target, emitted)
                signature, _ = _signature(target, {**suggested, **params})
                diagnostics = check(emitted, signature, downstream)
                if any(d.severity == "mismatch" for d in diagnostics):
                    continue
                verdict: Literal["yes", "possible", "unknown"] = "yes"
                if diagnostics:
                    verdict, note = "possible", diagnostics[0].message
                elif note:
                    verdict = "possible"
                specific = verdict == "yes" and _asks_for(signature, emitted)
                found.append(
                    Candidate(
                        name,
                        substitute(signature.emits, emitted),
                        verdict,
                        {},
                        tuple(aliases),
                        note,
                        specific,
                        kind,
                        _required(cls, {}),
                        _description(cls),
                    )
                )
            except Exception as e:
                found.append(_undecided(name, tuple(aliases), cls, e, kind))
    return sorted(found, key=lambda c: (order[c.fit], not c.specific, c.name.lower()))


def describe_candidates(
    candidates: Iterable[Candidate], *, descriptions: bool = False
) -> str:
    """One line per candidate: how to write it and what it then emits.

    A candidate with required parameters still to set says which. With
    ``descriptions``, each line ends with what the segment does (the first
    line of its docstring), for a model choosing between them.
    """
    return "\n".join(
        f"{c.chatterlang()} -> {describe(c.emits)}"
        + (f"  ({c.fit})" if c.fit != "yes" else "")
        + (f"  [also needs {', '.join(c.required)}]" if c.required else "")
        + (f"  # {c.description}" if descriptions and c.description else "")
        for c in candidates
    )
