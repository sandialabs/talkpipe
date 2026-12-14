"""Declared input and output types of sources and segments.

A component's *signature* says what it needs from the items it receives and
what it emits. Signatures are what let a pipeline be checked before it runs,
let a tool pick ``field=`` automatically, and let an agent or a UI list the
segments that can follow a given one.

The model is **gradual**: anything undeclared is :data:`UNKNOWN`, which fits
everything and never produces a diagnostic. It is also **structural**: an item
is described by the fields it has, not by the class it is, because segments
read fields with :func:`~talkpipe.util.data_manipulation.extract_property`
(attribute or key) and add them with ``set_as``.

This module has no dependency on the rest of talkpipe, so anything may import
it.
"""

from __future__ import annotations

import enum
import inspect
import numbers
import types
import typing
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from pathlib import PurePath
from typing import Annotated, Any, Literal, TypeVar, get_args, get_origin

from pydantic import BaseModel

__all__ = [
    "BOOL",
    "BYTES",
    "CONTENT",
    "FLOAT",
    "INPUT",
    "INT",
    "IO",
    "MISSING",
    "NONE",
    "PATH",
    "STR",
    "UNKNOWN",
    "UNRESOLVED",
    "URL",
    "Assigns",
    "ConfiguredBy",
    "Content",
    "ContentUnresolved",
    "Diagnostic",
    "ElementOf",
    "FieldRole",
    "FieldSpec",
    "Fit",
    "Format",
    "Input",
    "Internal",
    "ListOf",
    "MapOf",
    "Meta",
    "OneOf",
    "Params",
    "PathOf",
    "PathStr",
    "Record",
    "Requires",
    "Scalar",
    "Type",
    "Unknown",
    "UnresolvedParam",
    "UrlStr",
    "With",
    "also_reads",
    "as_type",
    "check",
    "conforms",
    "content_as_text",
    "content_path",
    "declare_io",
    "describe",
    "field_io",
    "fit",
    "from_annotation",
    "is_stream_annotation",
    "need",
    "need_each",
    "resolve_path",
    "same",
    "stream_item_annotation",
    "substitute",
    "type_to_dict",
    "union",
]


# --------------------------------------------------------------------------
# Field roles
# --------------------------------------------------------------------------


class FieldRole(enum.Enum):
    """What a field of an item is for.

    ``CONTENT`` is the material a pipeline works on (text, an image, an
    answer). ``METADATA`` describes the item (where it came from, its id, a
    score). ``INTERNAL`` is a working field that tools should not offer to
    users; any field whose name starts with ``_`` is internal.
    """

    CONTENT = "content"
    METADATA = "metadata"
    INTERNAL = "internal"


@dataclass(frozen=True)
class Content:
    """Marks a model or TypedDict field as content.

    Append it to the field's annotation, after the description::

        content: Annotated[str, "The extracted text", Content(primary=True)]

    ``primary`` flags the one field a tool should reach for first when a
    segment needs content and the item has several content fields.
    """

    primary: bool = False


@dataclass(frozen=True)
class Meta:
    """Marks a model or TypedDict field as metadata about the item."""


@dataclass(frozen=True)
class Internal:
    """Marks a model or TypedDict field as an internal working field."""


@dataclass(frozen=True)
class Format:
    """Marks a ``str`` annotation as text of one particular kind.

    The value is still an ordinary ``str``; the mark says what the text
    means, so a tool can tell a file path from prose. Use the ready-made
    :data:`PathStr` and :data:`UrlStr` rather than this directly::

        def readtxt(file_path: Annotated[PathStr, "Path of the file"]): ...
    """

    name: str


@dataclass(frozen=True)
class ConfiguredBy:
    """Marks a parameter that, left unset, is read from the configuration.

    Append it to the parameter's annotation, after the description, with the
    configuration key (``~/.talkpipe.toml``, or ``TALKPIPE_<key>`` in the
    environment)::

        model: Annotated[
            str | None, "The model's name", ConfiguredBy("default_model_name")
        ] = None

    ``default`` is what the component uses when the key is not set either
    (a timeout's built-in 120 seconds); leave it out when there is nothing.

    It documents the fallback for tools and users; reading the key is still
    the component's own job.
    """

    key: str
    default: Any = None


#: A ``str`` that is the path of a file or directory. Usable wherever
#: ``str`` is: as an annotation, and as a pydantic or TypedDict field.
PathStr = Annotated[str, Format("path")]
#: A ``str`` that is a web address.
UrlStr = Annotated[str, Format("url")]


# --------------------------------------------------------------------------
# Types
# --------------------------------------------------------------------------


class Type:
    """Base class of every type in the signature model."""


@dataclass(frozen=True)
class Unknown(Type):
    """Nothing is known. Fits everything; never produces a diagnostic."""


@dataclass(frozen=True)
class Scalar(Type):
    """An item that is an instance of one Python class (``str``, ``int``, …).

    ``format`` narrows a ``str`` to text of one kind ("path", "url"): see
    :class:`Format`. It never makes a fit fail: any string may be a path,
    so a string of another kind, or of none, fits as ``MAYBE``.
    """

    py: type
    format: str = ""


@dataclass(frozen=True)
class ListOf(Type):
    """A list whose elements have one type."""

    item: Type


@dataclass(frozen=True)
class MapOf(Type):
    """A dictionary with arbitrary string keys and values of one type."""

    value: Type


@dataclass(frozen=True)
class FieldSpec:
    """One field of a :class:`Record`."""

    type: Type
    role: FieldRole | None = None
    primary: bool = False
    description: str = ""
    required: bool = True


@dataclass(frozen=True)
class Record(Type):
    """A fielded item: a dictionary, a pydantic model, or any object with fields.

    ``open`` means fields beyond the declared ones may be present, so a path
    that is not declared is unknown rather than missing. ``extensible`` means
    a new field can be added with ``set_as``. ``py`` is the class the items
    are instances of when that is known (``dict`` for a TypedDict).
    """

    fields: Mapping[str, FieldSpec] = field(default_factory=dict)
    open: bool = False
    extensible: bool = True
    name: str = ""
    py: type | None = None


@dataclass(frozen=True)
class OneOf(Type):
    """Any one of several types. Build it with :func:`union`."""

    members: tuple[Type, ...]


@dataclass(frozen=True)
class Input(Type):
    """Stands for the type of the items a segment receives."""


@dataclass(frozen=True)
class With(Type):
    """``base`` with the field ``name`` added (what ``set_as`` produces)."""

    base: Type
    name: str
    type: Type
    role: FieldRole | None = None

    def __post_init__(self) -> None:
        # a Python annotation (int, a model) is taken as in declare_io(emits=...)
        object.__setattr__(self, "base", as_type(self.base))
        object.__setattr__(self, "type", as_type(self.type))


@dataclass(frozen=True)
class PathOf(Type):
    """The type found at ``path`` inside ``base``."""

    base: Type
    path: str | None


@dataclass(frozen=True)
class ElementOf(Type):
    """The element type of ``base`` when it is a list."""

    base: Type


@dataclass(frozen=True)
class _Missing(Type):
    """Result of :func:`resolve_path` when the path definitely does not exist."""


UNKNOWN = Unknown()
INPUT = Input()
MISSING = _Missing()
STR = Scalar(str)
PATH = Scalar(str, "path")
URL = Scalar(str, "url")
INT = Scalar(int)
FLOAT = Scalar(float)
BOOL = Scalar(bool)
BYTES = Scalar(bytes)
NONE = Scalar(type(None))

# Classes whose instances can neither take a new attribute nor be mistaken
# for a fielded item. Mismatches between these are definite.
_PRIMITIVES: frozenset[type] = frozenset(
    {str, bytes, int, float, bool, complex, type(None)}
)


def union(*members: Type) -> Type:
    """The union of ``members``, flattened and without duplicates.

    Unknown absorbs everything: a union with an unknown member is unknown.
    """
    flat: list[Type] = []
    for member in members:
        for m in member.members if isinstance(member, OneOf) else (member,):
            if isinstance(m, Unknown):
                return UNKNOWN
            if m not in flat:
                flat.append(m)
    if not flat:
        return UNKNOWN
    if len(flat) == 1:
        return flat[0]
    return OneOf(tuple(flat))


# --------------------------------------------------------------------------
# Building types from annotations
# --------------------------------------------------------------------------

_ITERABLE_ORIGINS: tuple[Any, ...] = ()


def _iterable_origins() -> tuple[Any, ...]:
    global _ITERABLE_ORIGINS
    if not _ITERABLE_ORIGINS:
        import collections.abc as cabc

        _ITERABLE_ORIGINS = (
            cabc.Iterable,
            cabc.Iterator,
            cabc.Generator,
            cabc.AsyncIterator,
            cabc.AsyncIterable,
            cabc.AsyncGenerator,
        )
    return _ITERABLE_ORIGINS


def stream_item_annotation(annotation: Any) -> Any:
    """The item annotation of ``Iterable[T]`` / ``Iterator[T]`` / ``Generator[T, …]``.

    Returns ``Any`` when ``annotation`` is not a parameterised stream type.
    """
    if get_origin(annotation) is Annotated:
        annotation = get_args(annotation)[0]
    if get_origin(annotation) in _iterable_origins():
        args = get_args(annotation)
        return args[0] if args else Any
    return Any


def is_stream_annotation(annotation: Any) -> bool:
    """True for ``Iterable``/``Iterator``/``Generator`` annotations, bare or not."""
    if get_origin(annotation) is Annotated:
        annotation = get_args(annotation)[0]
    origins = _iterable_origins()
    return annotation in origins or get_origin(annotation) in origins


def _split_annotated(annotation: Any) -> tuple[Any, tuple[Any, ...]]:
    if get_origin(annotation) is Annotated:
        base, *extras = get_args(annotation)
        inner, more = _split_annotated(base)
        return inner, (*more, *extras)
    return annotation, ()


def _field_spec(name: str, annotation: Any, extras: tuple[Any, ...]) -> FieldSpec:
    role: FieldRole | None = None
    primary = False
    description = ""
    for extra in extras:
        if isinstance(extra, Content):
            role, primary = FieldRole.CONTENT, extra.primary
        elif isinstance(extra, Meta):
            role = FieldRole.METADATA
        elif isinstance(extra, Internal):
            role = FieldRole.INTERNAL
        elif isinstance(extra, str) and not description:
            description = extra
    if role is None and name.startswith("_"):
        role = FieldRole.INTERNAL
    return FieldSpec(
        type=_formatted(from_annotation(annotation), extras),
        role=role,
        primary=primary,
        description=description,
    )


def _formatted(t: Type, extras: tuple[Any, ...]) -> Type:
    """``t`` with the format a :class:`Format` among ``extras`` gives it."""
    if t == STR:
        for extra in extras:
            if isinstance(extra, Format):
                return Scalar(str, extra.name)
    return t


_RECORD_CACHE: dict[type, Record] = {}
_IN_PROGRESS: set[type] = set()


def _record_from_model(cls: type[BaseModel]) -> Type:
    cached = _RECORD_CACHE.get(cls)
    if cached is not None:
        return cached
    if cls in _IN_PROGRESS:  # a model that refers to itself
        return UNKNOWN
    _IN_PROGRESS.add(cls)
    try:
        fields: dict[str, FieldSpec] = {}
        for name, info in cls.model_fields.items():
            inner, extras = _split_annotated(info.annotation)
            spec = _field_spec(name, inner, (*extras, *info.metadata))
            if not spec.description and info.description:
                spec = replace(spec, description=info.description)
            fields[name] = spec
        allows_extra = cls.model_config.get("extra") == "allow"
        record = Record(
            fields=fields,
            open=allows_extra,
            extensible=allows_extra,
            name=cls.__name__,
            py=cls,
        )
    finally:
        _IN_PROGRESS.discard(cls)
    _RECORD_CACHE[cls] = record
    return record


def _record_from_typeddict(cls: type) -> Type:
    cached = _RECORD_CACHE.get(cls)
    if cached is not None:
        return cached
    if cls in _IN_PROGRESS:
        return UNKNOWN
    _IN_PROGRESS.add(cls)
    try:
        try:
            hints = typing.get_type_hints(cls, include_extras=True)
        except Exception:
            return UNKNOWN
        required = getattr(cls, "__required_keys__", frozenset(hints))
        fields: dict[str, FieldSpec] = {}
        for name, annotation in hints.items():
            inner, extras = _split_annotated(annotation)
            if get_origin(inner) in (typing.Required, typing.NotRequired):
                inner = get_args(inner)[0]
                inner, more = _split_annotated(inner)
                extras = (*more, *extras)
            spec = _field_spec(name, inner, extras)
            fields[name] = replace(spec, required=name in required)
        record = Record(
            fields=fields, open=False, extensible=True, name=cls.__name__, py=dict
        )
    finally:
        _IN_PROGRESS.discard(cls)
    _RECORD_CACHE[cls] = record
    return record


def from_annotation(annotation: Any) -> Type:
    """Translate a Python annotation into a signature :class:`Type`.

    ``Any``, type variables, callables and anything else that cannot be
    described become :data:`UNKNOWN`. Pydantic models and TypedDicts become
    :class:`Record`; their fields take roles from :class:`Content`,
    :class:`Meta` and :class:`Internal` markers in ``Annotated``.
    """
    if isinstance(annotation, Type):
        return annotation
    annotation, extras = _split_annotated(annotation)
    if annotation is str:
        return _formatted(STR, extras)
    if annotation is None or annotation is type(None):
        return NONE
    if annotation is Any or annotation is inspect.Parameter.empty:
        return UNKNOWN
    if annotation is object or isinstance(annotation, TypeVar | str):
        return UNKNOWN

    origin = get_origin(annotation)
    args = get_args(annotation)
    if origin is typing.Union or origin is types.UnionType:
        return union(*(from_annotation(a) for a in args))
    if origin is Literal:
        kinds = {type(a) for a in args}
        return Scalar(kinds.pop()) if len(kinds) == 1 else UNKNOWN
    if origin is list or annotation is list:
        return ListOf(from_annotation(args[0]) if args else UNKNOWN)
    if origin is dict or annotation is dict:
        return MapOf(from_annotation(args[1]) if len(args) == 2 else UNKNOWN)
    if origin is not None:
        # tuple[...], set[...], Sequence[...] and the like: keep the class.
        return Scalar(origin) if isinstance(origin, type) else UNKNOWN

    if typing.is_typeddict(annotation):
        return _record_from_typeddict(annotation)
    if isinstance(annotation, type):
        if issubclass(annotation, BaseModel):
            return _record_from_model(annotation)
        return Scalar(annotation)
    supertype = getattr(annotation, "__supertype__", None)  # typing.NewType
    if supertype is not None:
        return from_annotation(supertype)
    return UNKNOWN


def as_type(value: Any) -> Type:
    """A :class:`Type` from either a Type or a Python annotation."""
    return value if isinstance(value, Type) else from_annotation(value)


# --------------------------------------------------------------------------
# Paths
# --------------------------------------------------------------------------


def _path_segments(path: str | None) -> list[str]:
    if not path:
        return []
    return [seg for seg in path.split(".") if seg != "_"]


def _resolve_segment(t: Type, seg: str) -> Type:
    if isinstance(t, Unknown | Input | With | PathOf | ElementOf):
        return UNKNOWN
    if isinstance(t, OneOf):
        found = [_resolve_segment(m, seg) for m in t.members]
        present = [f for f in found if not isinstance(f, _Missing)]
        return union(*present) if present else MISSING
    if isinstance(t, Record):
        spec = t.fields.get(seg)
        if spec is not None:
            return spec.type
        if t.py is not None and hasattr(t.py, seg):
            return UNKNOWN
        return UNKNOWN if t.open else MISSING
    if isinstance(t, MapOf):
        return UNKNOWN if hasattr(dict, seg) else t.value
    if isinstance(t, ListOf):
        if seg.isdigit():
            return t.item
        return UNKNOWN if hasattr(list, seg) else MISSING
    if isinstance(t, Scalar):
        # extract_property reads (and calls) attributes, so "upper" on a str
        # is a real path. What it returns is not modelled.
        return UNKNOWN if hasattr(t.py, seg) else MISSING
    return MISSING


def resolve_path(t: Type, path: str | None) -> Type:
    """The type found at ``path`` in ``t``, or :data:`MISSING`.

    Mirrors :func:`talkpipe.util.data_manipulation.extract_property`: ``None``
    and ``"_"`` mean the whole item, paths are dotted, and a step may be a
    field, a dictionary key, an attribute or a list index.
    """
    current = t
    for seg in _path_segments(path):
        current = _resolve_segment(current, seg)
        if isinstance(current, _Missing):
            return MISSING
    return current


# --------------------------------------------------------------------------
# Evaluating expressions over the input
# --------------------------------------------------------------------------


def _mentions_input(t: Type) -> bool:
    if isinstance(t, Input):
        return True
    if isinstance(t, With):
        return _mentions_input(t.base) or _mentions_input(t.type)
    if isinstance(t, PathOf | ElementOf):
        return _mentions_input(t.base)
    if isinstance(t, ListOf):
        return _mentions_input(t.item)
    if isinstance(t, MapOf):
        return _mentions_input(t.value)
    if isinstance(t, OneOf):
        return any(_mentions_input(m) for m in t.members)
    if isinstance(t, Record):
        return any(_mentions_input(s.type) for s in t.fields.values())
    return False


def _with_field(base: Type, name: str, value: Type, role: FieldRole | None) -> Type:
    spec = FieldSpec(
        type=value,
        role=role
        if role is not None
        else (FieldRole.INTERNAL if name.startswith("_") else None),
    )
    if isinstance(base, Unknown):
        return Record(fields={name: spec}, open=True, extensible=True)
    if isinstance(base, Record):
        return replace(base, fields={**base.fields, name: spec})
    if isinstance(base, MapOf):
        return Record(fields={name: spec}, open=True, extensible=True, py=dict)
    if isinstance(base, OneOf):
        return union(*(_with_field(m, name, value, role) for m in base.members))
    # A scalar or a list cannot take a field; check() reports that. Carry on
    # with unknown so one mistake does not cascade down the pipeline.
    return UNKNOWN


def _element_of(base: Type) -> Type:
    if isinstance(base, ListOf):
        return base.item
    if isinstance(base, OneOf):
        return union(*(_element_of(m) for m in base.members))
    return UNKNOWN


def substitute(t: Type, input_type: Type) -> Type:
    """Evaluate ``t`` with :data:`INPUT` standing for ``input_type``.

    ``input_type`` may itself mention :data:`INPUT`, which composes two
    segments' output expressions into one.
    """
    if isinstance(t, Input):
        return input_type
    if isinstance(t, With):
        base = substitute(t.base, input_type)
        value = substitute(t.type, input_type)
        if _mentions_input(base):
            return With(base, t.name, value, t.role)
        return _with_field(base, t.name, value, t.role)
    if isinstance(t, PathOf):
        base = substitute(t.base, input_type)
        if _mentions_input(base):
            return PathOf(base, t.path)
        found = resolve_path(base, t.path)
        return UNKNOWN if isinstance(found, _Missing) else found
    if isinstance(t, ElementOf):
        base = substitute(t.base, input_type)
        return ElementOf(base) if _mentions_input(base) else _element_of(base)
    if isinstance(t, ListOf):
        return ListOf(substitute(t.item, input_type))
    if isinstance(t, MapOf):
        return MapOf(substitute(t.value, input_type))
    if isinstance(t, OneOf):
        return union(*(substitute(m, input_type) for m in t.members))
    if isinstance(t, Record) and _mentions_input(t):
        return replace(
            t,
            fields={
                name: replace(spec, type=substitute(spec.type, input_type))
                for name, spec in t.fields.items()
            },
        )
    return t


# --------------------------------------------------------------------------
# Compatibility
# --------------------------------------------------------------------------


class Fit(enum.IntEnum):
    """How an actual type fits an expected one."""

    NO = 0
    MAYBE = 1
    YES = 2


def _is_path(t: Scalar) -> bool:
    return isinstance(t.py, type) and issubclass(t.py, PurePath)


def _is_primitive(t: Type) -> bool:
    return isinstance(t, Scalar) and t.py in _PRIMITIVES


def _subclass(actual: type, expected: type) -> bool:
    if expected is float and actual in (int, float) and actual is not bool:
        return True
    try:
        return issubclass(actual, expected)
    except TypeError:
        return False


def _fit_record(actual: Type, expected: Record) -> Fit:
    worst = Fit.YES
    for name, spec in expected.fields.items():
        if not spec.required or spec.role is FieldRole.INTERNAL:
            continue
        found = _resolve_segment(actual, name)
        if isinstance(found, _Missing):
            return Fit.NO
        worst = min(worst, fit(found, spec.type))
        if worst is Fit.NO:
            return Fit.NO
    return worst


def fit(actual: Type, expected: Type) -> Fit:
    """Whether items of type ``actual`` satisfy a need for ``expected``.

    ``NO`` is returned only when the mismatch is certain. Anything that
    depends on duck typing or on which member of a union turns up is
    ``MAYBE``; anything involving an unknown type is ``YES``.
    """
    if isinstance(expected, Unknown | Input | With | PathOf | ElementOf):
        return Fit.YES
    if isinstance(actual, Unknown | Input | With | PathOf | ElementOf):
        return Fit.YES
    if isinstance(actual, OneOf):
        fits = [fit(m, expected) for m in actual.members]
        if all(f is Fit.YES for f in fits):
            return Fit.YES
        return Fit.NO if all(f is Fit.NO for f in fits) else Fit.MAYBE
    if isinstance(expected, OneOf):
        return max((fit(actual, m) for m in expected.members), default=Fit.YES)

    if isinstance(expected, Scalar):
        if isinstance(actual, Scalar):
            if _subclass(actual.py, expected.py):
                # a string that is not known to be the kind of text wanted
                # (a path, a web address) may or may not be
                wanted = expected.format
                return Fit.MAYBE if wanted and wanted != actual.format else Fit.YES
            if actual.py is float and expected.py is int:
                # an ``int`` annotation is routinely fed floats and works
                return Fit.MAYBE
            both = _is_primitive(actual) and _is_primitive(expected)
            # a number is never a path object; a str may be made into one
            never = (
                _is_path(expected) and _is_primitive(actual) and actual.py is not str
            )
            return Fit.NO if both or never else Fit.MAYBE
        if (
            isinstance(actual, Record)
            and actual.py is not None
            and _subclass(actual.py, expected.py)
        ):
            return Fit.YES
        if _is_primitive(expected) or _is_path(expected):
            return Fit.NO  # nor is a record or a list
        if isinstance(actual, ListOf) and _subclass(list, expected.py):
            return Fit.YES
        if isinstance(actual, MapOf) and _subclass(dict, expected.py):
            return Fit.YES
        return Fit.MAYBE
    if isinstance(expected, ListOf):
        if isinstance(actual, ListOf):
            return fit(actual.item, expected.item)
        if _is_primitive(actual) or isinstance(actual, Record | MapOf):
            return Fit.NO
        return Fit.MAYBE
    if isinstance(expected, MapOf):
        if isinstance(actual, MapOf):
            return fit(actual.value, expected.value)
        if isinstance(actual, Record):
            if actual.py is None or _subclass(actual.py, dict):
                return Fit.YES
            return Fit.NO
        if _is_primitive(actual) or isinstance(actual, ListOf):
            return Fit.NO
        return Fit.MAYBE
    if isinstance(expected, Record):
        if _is_primitive(actual) or isinstance(actual, ListOf):
            return Fit.NO
        if isinstance(actual, Scalar):
            return Fit.MAYBE
        return _fit_record(actual, expected)
    return Fit.YES


# --------------------------------------------------------------------------
# Signatures
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Requires:
    """The item, or the value at ``path`` in it, must be of ``type``.

    ``param`` names the component parameter that supplied ``path`` (usually
    ``field``), which is what lets a tool fill that parameter in.

    ``lenient`` says the component carries on when the field is not there
    (it reads ``None``): a missing field is then reported as possible, never
    as a mismatch.

    ``converts`` says the component turns whatever it is given into
    ``type`` itself (a prompt segment calls ``str`` on its item): the type
    is what it is made for, and no other type is a mismatch.
    """

    type: Type
    path: str | None = None
    param: str | None = None
    lenient: bool = False
    converts: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "type", as_type(self.type))


@dataclass(frozen=True)
class Assigns:
    """The item must be able to take a new field called ``name``."""

    name: str
    param: str | None = None


@dataclass(frozen=True)
class IO:
    """What a component requires of its input and what it emits.

    ``emits`` may be an expression over :data:`INPUT`, for a segment whose
    output depends on what it is given (a filter emits ``INPUT``; ``set_as``
    emits ``With(INPUT, name, T)``). A source has no requirements.
    """

    requires: tuple[Requires | Assigns, ...] = ()
    emits: Type = UNKNOWN

    def __post_init__(self) -> None:
        # IO((), int) means what declare_io(emits=int) means
        object.__setattr__(self, "emits", as_type(self.emits))

    @property
    def is_unknown(self) -> bool:
        """True when the signature constrains nothing and says nothing."""
        return isinstance(self.emits, Unknown) and all(
            isinstance(r, Requires) and r.path is None and isinstance(r.type, Unknown)
            for r in self.requires
        )

    def also_emits(self, other: Any) -> IO:
        """The same signature, emitting ``other`` as well (a mixed stream)."""
        return replace(self, emits=union(self.emits, as_type(other)))


class UnresolvedParam(LookupError):
    """A signature read a parameter whose value is not known yet.

    Raised from :class:`Params` and caught by whoever asked for the
    signature, which then treats the component as unknown.
    """


class _Unresolved:
    def __repr__(self) -> str:
        return "UNRESOLVED"


UNRESOLVED: Any = _Unresolved()


class Params(Mapping[str, Any]):
    """The parameters a component is (or would be) constructed with.

    Reading a parameter that was not given returns ``None``. Reading one
    whose value cannot be known statically raises :class:`UnresolvedParam`.
    ``read`` collects the names a signature looked at: those are the
    parameters that decide the component's shape.
    """

    def __init__(self, values: Mapping[str, Any] | None = None) -> None:
        self._values: dict[str, Any] = dict(values or {})
        self.read: set[str] = set()

    def __getitem__(self, key: str) -> Any:
        self.read.add(key)
        value = self._values.get(key)
        if value is UNRESOLVED:
            raise UnresolvedParam(key)
        return value

    def __iter__(self) -> Iterator[str]:
        return iter(self._values)

    def __len__(self) -> int:
        return len(self._values)

    def __repr__(self) -> str:
        return f"Params({self._values!r})"


IODeclaration = IO | Callable[[Params], IO]

_C = TypeVar("_C")


def declare_io(
    declaration: IODeclaration | None = None,
    *,
    accepts: Any = UNKNOWN,
    emits: Any = UNKNOWN,
) -> Callable[[_C], _C]:
    """Declare the signature of a source or segment.

    Stack it above ``@segment`` / ``@source`` / ``@field_segment``, or put it
    on a class::

        @register_source("rss")
        @declare_io(emits=RssItem)
        @source()
        def rss(...): ...

        @declare_io(same())  # a filter or a side effect: emits what it gets
        @segment()
        def firstN(items, n=1): ...

        @declare_io(lambda p: field_io(p, STR, ListOf(STR)))  # depends on params
        class MySegment(AbstractSegment): ...

    Pass either a ready :class:`IO`, a function from :class:`Params` to
    :class:`IO` for a component whose shape depends on its parameters, or
    ``accepts`` / ``emits`` as Python annotations or signature types.
    """
    decl: IODeclaration
    if declaration is not None:
        decl = declaration
    else:
        accepted = as_type(accepts)
        requires: tuple[Requires | Assigns, ...] = (
            () if isinstance(accepted, Unknown) else (Requires(accepted),)
        )
        decl = IO(requires=requires, emits=as_type(emits))

    def apply(component: _C) -> _C:
        component.__io__ = decl  # type: ignore[attr-defined]  # set on any class
        return component

    return apply


def need(
    params: Params, param: str, value: Any = UNKNOWN, *, converts: bool = False
) -> Requires:
    """A requirement that the path named by ``params[param]`` holds ``value``.

    No path (``None``, ``""`` or ``"_"``) means the whole item. ``converts``
    is for a component that turns any value into ``value`` itself: see
    :class:`Requires`.
    """
    path = params[param]
    if not isinstance(path, str) or path in ("", "_"):
        path = None
    return Requires(type=as_type(value), path=path, param=param, converts=converts)


def need_each(
    params: Params, param: str, value: Any = UNKNOWN, *, lenient: bool = False
) -> tuple[Requires, ...]:
    """A requirement for every path a field-list parameter names.

    The parameter holds one path or several separated by commas, each
    optionally followed by ``:label`` (``"title,meta.author:author"``); ``_``
    is the whole item and requires nothing.
    """
    listed = params[param]
    if not isinstance(listed, str):
        return ()
    paths = (part.split(":", 1)[0].strip() for part in listed.split(","))
    return tuple(
        Requires(as_type(value), path, param, lenient)
        for path in paths
        if path and path != "_"
    )


def also_reads(
    declaration: IODeclaration,
    *params: str,
    value: Any = UNKNOWN,
    lenient: bool | Callable[[Params], bool] = False,
) -> Callable[[Params], IO]:
    """``declaration``, plus the fields the parameters ``params`` name.

    For a component that reads fields beside its main input: a list of
    fields to print, the field holding a subject line::

        @declare_io(also_reads(same(), "subject_field", "body_fields"))

    ``lenient`` (a flag, or a function of the parameters) marks fields the
    component does without when they are missing: see :class:`Requires`.
    """

    def declared(p: Params) -> IO:
        base = declaration if isinstance(declaration, IO) else declaration(p)
        soft = lenient(p) if callable(lenient) else lenient
        extra = tuple(
            requirement
            for name in params
            for requirement in need_each(p, name, value, lenient=soft)
        )
        return replace(base, requires=(*base.requires, *extra))

    return declared


def field_io(
    params: Params,
    value: Any = UNKNOWN,
    result: Any = UNKNOWN,
    *,
    field: str = "field",
    set_as: str = "set_as",
    role: FieldRole | None = None,
    converts: bool = False,
) -> IO:
    """The signature of the ``field`` / ``set_as`` protocol.

    The component reads ``value`` from the path named by its ``field``
    parameter (or the whole item) and produces ``result``. Without
    ``set_as`` it emits the result; with it, it emits the incoming item with
    the result stored under that name. ``converts`` marks a component that
    turns whatever it reads into ``value`` itself: see :class:`Requires`.
    """
    requirement = need(params, field, value, converts=converts)
    target = params[set_as]
    result_type = as_type(result)
    if isinstance(target, str) and target:
        return IO(
            requires=(requirement, Assigns(target, set_as)),
            emits=With(INPUT, target, result_type, role),
        )
    return IO(requires=(requirement,), emits=result_type)


def same(accepts: Any = UNKNOWN) -> IO:
    """The signature of a component that emits the items it receives.

    Filters, side effects (print, write, index) and flow control are all
    ``same()``.
    """
    accepted = as_type(accepts)
    requires: tuple[Requires | Assigns, ...] = (
        () if isinstance(accepted, Unknown) else (Requires(accepted),)
    )
    return IO(requires=requires, emits=INPUT)


# --------------------------------------------------------------------------
# The content marker
# --------------------------------------------------------------------------

#: A parameter value that stands for "the primary content of what the
#: previous step emits". It is replaced by a real path when the pipeline is
#: put together (by the ChatterLang compiler, or by ``|``), never per item.
CONTENT = "<content>"


class ContentUnresolved(LookupError):
    """:data:`CONTENT` could not be turned into a path. The message says why."""


def _primary_content(t: Type) -> str:
    """Where the primary content of an item of type ``t`` is: a field name,
    or ``"_"`` for the item itself. Raises ``ContentUnresolved`` with the
    reason as a clause when that cannot be said."""
    if isinstance(t, Record):
        primary = [name for name, spec in t.fields.items() if spec.primary]
        if len(primary) == 1:
            return primary[0]
        raise ContentUnresolved(
            f"the previous step emits {describe(t)}, which has "
            + ("more than one" if primary else "no")
            + " primary content field"
        )
    if isinstance(t, OneOf):
        paths = {_primary_content(member) for member in t.members}
        if len(paths) == 1:
            return paths.pop()
        raise ContentUnresolved(
            f"the previous step emits {describe(t)}, and those keep their "
            "content in different places"
        )
    if isinstance(t, MapOf):
        raise ContentUnresolved(
            f"the previous step emits {describe(t)}, a dictionary whose fields "
            "are not declared"
        )
    if isinstance(t, Scalar | ListOf):
        return "_"
    raise ContentUnresolved(
        "nothing is declared about the items it receives (there is no previous "
        "step, or that step does not declare its output)"
    )


def _names_path(signature: IO, param: str) -> bool:
    return any(isinstance(r, Requires) and r.param == param for r in signature.requires)


def content_as_text(signature: IO, param: str, component: str = "") -> str:
    """The note for a ``param`` given the text of :data:`CONTENT` that is not
    a path parameter, where it is ordinary text and not the marker."""
    said = f'{component}: {param}="{CONTENT}"' if component else f'{param}="{CONTENT}"'
    reason = (
        "the component does not declare its input"
        if signature.is_unknown
        else f"{param} is not declared as a parameter that names a field of "
        "the incoming item"
    )
    return (
        f"{said} is passed as plain text, not as the previous step's content: {reason}."
    )


def content_path(
    upstream: Type, signature: IO, param: str, component: str = ""
) -> str | None:
    """The path :data:`CONTENT` stands for in the parameter ``param``.

    ``upstream`` is the type of the items the component receives and
    ``signature`` is the component's own, for the parameters it was given.
    The marker only has a meaning for a parameter the signature records
    (with :func:`need`) as a path into the incoming item; for any other the
    answer is ``None``: the value is ordinary text and stays as it is.

    A record with a primary content field gives that field's name; a scalar
    or a list gives ``"_"``, the whole item. Anything else raises
    :class:`ContentUnresolved`: an unknown or undeclared upstream, a record
    with no primary content field, a dictionary whose fields are not
    declared, or a union whose members disagree.
    """
    if not _names_path(signature, param):
        return None
    said = f'{component}: {param}="{CONTENT}"' if component else f'{param}="{CONTENT}"'
    try:
        return _primary_content(upstream)
    except ContentUnresolved as e:
        raise ContentUnresolved(
            f"{said} could not be resolved: {e}. Name the field explicitly "
            f'instead ({param}="...").'
        ) from None


# --------------------------------------------------------------------------
# Checking
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Diagnostic:
    """One finding from checking a component against what it receives.

    ``severity`` is ``"mismatch"`` when the component cannot work with the
    incoming items, and ``"possible"`` when it might not (only some members
    of a union fit, or the fit depends on duck typing).
    """

    severity: Literal["mismatch", "possible"]
    message: str
    component: str = ""
    param: str | None = None


def _where(req: Requires) -> str:
    if req.path is None:
        return "the incoming item"
    source = f' (from {req.param}="{req.path}")' if req.param else ""
    return f"the field '{req.path}'{source}"


def check(upstream: Type, signature: IO, component: str = "") -> list[Diagnostic]:
    """Check what ``signature`` requires against items of type ``upstream``."""
    found: list[Diagnostic] = []
    label = component or "This component"
    for req in signature.requires:
        if isinstance(req, Assigns):
            verdict = _can_assign(upstream, req.name)
            if verdict is Fit.YES:
                continue
            via = f'{req.param}="{req.name}"' if req.param else f"'{req.name}'"
            found.append(
                Diagnostic(
                    severity="mismatch" if verdict is Fit.NO else "possible",
                    message=(
                        f"{label} stores its result on the item ({via}), but it "
                        f"receives {describe(upstream)}, which cannot take a new "
                        'field. Wrap the value first, e.g. toDict[field_list="_:text"]'
                        + (
                            ", or drop the parameter to emit the result itself."
                            if req.param
                            else "."  # a field the component always sets
                        )
                    ),
                    component=component,
                    param=req.param,
                )
            )
            continue
        actual = resolve_path(upstream, req.path)
        if isinstance(actual, _Missing):
            found.append(
                Diagnostic(
                    severity="possible" if req.lenient else "mismatch",
                    message=(
                        f"{label} reads {_where(req)}, but it receives "
                        f"{describe(upstream)}, which has no such field."
                        + (" It carries on without it." if req.lenient else "")
                    ),
                    component=component,
                    param=req.param,
                )
            )
            continue
        verdict = fit(actual, req.type)
        if verdict is Fit.YES or req.converts:
            continue
        found.append(
            Diagnostic(
                severity="mismatch" if verdict is Fit.NO else "possible",
                message=(
                    f"{label} needs {describe(req.type)} in {_where(req)}, "
                    + (
                        f"but receives {describe(actual)}."
                        if verdict is Fit.NO
                        else f"and receives {describe(actual)}, which may or "
                        "may not be that."
                    )
                    + _conversion_hint(actual, req.type, verdict)
                ),
                component=component,
                param=req.param,
            )
        )
    return found


def _conversion_hint(actual: Type, wanted: Type, verdict: Fit) -> str:
    """How to turn plain text into what a segment wants, when ``cast`` can:
    a number, or the path or web address a plain string may be."""
    given = actual.members if isinstance(actual, OneOf) else (actual,)
    if not all(isinstance(t, Scalar) and t.py is str and not t.format for t in given):
        return ""
    wants = [
        t
        for t in (wanted.members if isinstance(wanted, OneOf) else (wanted,))
        if isinstance(t, Scalar)
    ]
    kinds = [t.format for t in wants if t.py is str and t.format]
    if verdict is Fit.MAYBE and kinds:
        return (
            f' Plain text may be a {kinds[0]}; put cast[cast_type="{kinds[0]}"] '
            "before it to say so."
        )
    numbers = [t.py.__name__ for t in wants if t.py in (int, float)]
    if verdict is Fit.NO and numbers:
        return f' Convert it first, e.g. cast[cast_type="{numbers[0]}"].'
    return ""


def _can_assign(t: Type, name: str) -> Fit:
    if isinstance(t, OneOf):
        fits = [_can_assign(m, name) for m in t.members]
        if all(f is Fit.YES for f in fits):
            return Fit.YES
        return Fit.NO if all(f is Fit.NO for f in fits) else Fit.MAYBE
    if isinstance(t, Record):
        return Fit.YES if t.extensible or name in t.fields else Fit.NO
    if isinstance(t, ListOf) or _is_primitive(t):
        return Fit.NO
    return Fit.YES


# --------------------------------------------------------------------------
# Describing and serialising
# --------------------------------------------------------------------------


def describe(t: Type) -> str:
    """A short, human-readable rendering of ``t`` for messages and docs."""
    if isinstance(t, Unknown):
        return "unknown"
    if isinstance(t, _Missing):
        return "nothing"
    if isinstance(t, Input):
        return "the input item"
    if isinstance(t, Scalar):
        if t.format:
            return t.format
        return "None" if t.py is type(None) else t.py.__name__
    if isinstance(t, ListOf):
        return f"list[{describe(t.item)}]"
    if isinstance(t, MapOf):
        return f"dict[str, {describe(t.value)}]"
    if isinstance(t, OneOf):
        return " | ".join(describe(m) for m in t.members)
    if isinstance(t, With):
        return f"{describe(t.base)} with '{t.name}': {describe(t.type)}"
    if isinstance(t, PathOf):
        if not _path_segments(t.path):  # no path, or "_": the base itself
            return describe(t.base)
        return f"'{t.path}' of {describe(t.base)}"
    if isinstance(t, ElementOf):
        return f"each element of {describe(t.base)}"
    if isinstance(t, Record):
        visible = [
            f"{name}: {describe(spec.type)}"
            for name, spec in t.fields.items()
            if spec.role is not FieldRole.INTERNAL
        ]
        if t.open:
            visible.append("...")
        body = "{" + ", ".join(visible) + "}"
        return f"{t.name} {body}" if t.name else f"an item {body}"
    return repr(t)


def type_to_dict(t: Type) -> dict[str, Any]:
    """A JSON-serialisable description of ``t`` for APIs and agent tools."""
    out: dict[str, Any] = {"text": describe(t)}
    if isinstance(t, Unknown | _Missing):
        out["kind"] = "unknown"
    elif isinstance(t, Input):
        out["kind"] = "input"
    elif isinstance(t, Scalar):
        out["kind"] = "scalar"
        out["type"] = describe(replace(t, format=""))
        if t.format:
            out["format"] = t.format
    elif isinstance(t, ListOf):
        out["kind"] = "list"
        out["item"] = type_to_dict(t.item)
    elif isinstance(t, MapOf):
        out["kind"] = "map"
        out["value"] = type_to_dict(t.value)
    elif isinstance(t, OneOf):
        out["kind"] = "union"
        out["members"] = [type_to_dict(m) for m in t.members]
    elif isinstance(t, With):
        out["kind"] = "input_with_field"
        out["base"] = type_to_dict(t.base)
        out["field"] = t.name
        out["type"] = type_to_dict(t.type)
    elif isinstance(t, PathOf):
        out["kind"] = "path"
        out["base"] = type_to_dict(t.base)
        out["path"] = t.path
    elif isinstance(t, ElementOf):
        out["kind"] = "element"
        out["base"] = type_to_dict(t.base)
    elif isinstance(t, Record):
        out["kind"] = "record"
        out["name"] = t.name
        out["open"] = t.open
        out["extensible"] = t.extensible
        out["fields"] = [
            {
                "name": name,
                "type": type_to_dict(spec.type),
                "role": spec.role.value if spec.role else None,
                "primary": spec.primary,
                "description": spec.description,
            }
            for name, spec in t.fields.items()
        ]
    return out


# --------------------------------------------------------------------------
# Runtime conformance
# --------------------------------------------------------------------------

_SAMPLE = 20


def _has_field(value: Any, name: str) -> tuple[bool, Any]:
    if isinstance(value, Mapping):
        return (name in value, value.get(name))
    if hasattr(value, name):
        return True, getattr(value, name)
    return False, None


def conforms(value: Any, t: Type) -> bool:
    """Whether a real ``value`` is an instance of the declared type ``t``.

    Used to keep declarations honest in tests. Expressions over the input
    should be evaluated with :func:`substitute` first; any that remain are
    accepted.
    """
    if isinstance(t, Unknown | Input | PathOf | ElementOf | _Missing):
        return True
    if isinstance(t, With):
        present, inner = _has_field(value, t.name)
        return present and conforms(inner, t.type) and conforms(value, t.base)
    if isinstance(t, OneOf):
        return any(conforms(value, m) for m in t.members)
    if isinstance(t, Scalar):
        # numpy scalars are numbers without being int or float
        if t.py is float:
            return isinstance(value, numbers.Real) and not isinstance(value, bool)
        if t.py is int:
            return isinstance(value, numbers.Integral)
        return isinstance(value, t.py)
    if isinstance(t, ListOf):
        if not isinstance(value, list | tuple):
            return False
        return all(conforms(v, t.item) for v in value[:_SAMPLE])
    if isinstance(t, MapOf):
        if not isinstance(value, Mapping):
            return False
        return all(conforms(v, t.value) for v in list(value.values())[:_SAMPLE])
    if isinstance(t, Record):
        if value is None or isinstance(value, str | bytes | int | float | bool | list):
            return False
        if t.py is not None and t.py is not dict and isinstance(value, t.py):
            return True
        for name, spec in t.fields.items():
            if not spec.required or spec.role is FieldRole.INTERNAL:
                continue
            present, inner = _has_field(value, name)
            if not present or not conforms(inner, spec.type):
                return False
        return True
    return True
