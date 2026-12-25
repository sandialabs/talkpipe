"""Core definitions for the Pipe Framework

This module contains the core definitions for the Pipe Framework.
This includes the abstract base classes for creating input generators
and operations, as well as the Pipeline class for chaining operations together.
"""

import contextlib
import contextvars
import copy
import functools
import inspect
import logging
import os
import re
import warnings
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable, Iterator
from typing import (
    Annotated,
    Any,
    ClassVar,
    Concatenate,
    Generic,
    ParamSpec,
    Protocol,
    TypeVar,
    get_type_hints,
    overload,
)

from pydantic import BaseModel, ConfigDict

from talkpipe.pipe.signature import (
    CONTENT,
    INPUT,
    IO,
    UNKNOWN,
    ContentUnresolved,
    Params,
    Requires,
    Type,
    Unknown,
    check,
    conforms,
    content_as_text,
    content_path,
    describe,
    field_io,
    from_annotation,
    is_stream_annotation,
    stream_item_annotation,
    substitute,
)
from talkpipe.util import data_manipulation
from talkpipe.util.config import get_config
from talkpipe.util.constants import CHECK_SIGNATURES, TYPE_CHECK
from talkpipe.util.iterators import bypass

logger = logging.getLogger(__name__)

T = TypeVar("T")
U = TypeVar("U")
P = ParamSpec("P")


class Metadata(BaseModel):
    """Metadata objects flowing through pipelines.

    Metadata objects are used to send control signals or metadata through
    pipelines alongside regular data items. By default, metadata is passed
    through segments without processing, but segments can opt-in to process
    metadata by setting `process_metadata=True`.

    This is useful for implementing features like flushing buffers, sending
    end-of-stream signals, or passing configuration updates through pipelines.

    Metadata inherits from Pydantic BaseModel, allowing arbitrary fields to be
    added dynamically. This makes it easy to create metadata with specific
    attributes while maintaining type safety and validation.

    Examples:
        # Create metadata with specific fields
        flush_signal = Metadata(action="flush", buffer_id="main")

        # Create from dictionary (allows arbitrary fields)
        flush_signal = Metadata(**{"action": "flush", "timestamp": "2025-01-15"})

        # Check if an item is metadata
        if is_metadata(item):
            if item.action == "flush":
                # Handle flush
                pass

        # Segments can easily differentiate metadata from regular items
        @segment()
        def my_transform(items):
            for item in items:
                if is_metadata(item):
                    yield item  # Pass through or handle
                else:
                    yield process(item)
    """

    model_config = ConfigDict(extra="allow")  # Allow arbitrary fields


def is_metadata(obj: Any) -> bool:
    """Check if an object is a Metadata instance.

    Args:
        obj: Object to check

    Returns:
        True if obj is a Metadata instance, False otherwise

    Examples:
        if is_metadata(item):
            # Handle metadata - access fields directly
            if item.action == "flush":
                # Handle flush
                pass
    """
    return isinstance(obj, Metadata)


#: The documented name for the in-stream control objects. ``Metadata`` is the
#: same class and keeps working; "metadata" otherwise means the fields that
#: describe an item (its source, id, score), as opposed to its content.
Signal = Metadata


def is_signal(obj: Any) -> bool:
    """True for an in-stream control object (a :class:`Signal`).

    The same check as :func:`is_metadata`, under the name that says what
    these objects are: signals such as :class:`Flush` travel through a
    pipeline beside the data items and are not themselves data.
    """
    return isinstance(obj, Metadata)


def create_signal(**kwargs: Any) -> Metadata:
    """Create a :class:`Signal` with the given fields.

    The same as :func:`create_metadata`.
    """
    return Metadata(**kwargs)


def create_metadata(**kwargs: Any) -> Metadata:
    """Create a Metadata object with the provided fields.

    This is a convenience function for creating metadata objects.
    You can also use Metadata(**kwargs) directly.

    Args:
        **kwargs: Fields to set on the metadata object

    Returns:
        A Metadata instance with the provided fields

    Examples:
        # In a source or segment
        yield create_metadata(action="flush", buffer_id="main")
        # Equivalent to:
        yield Metadata(action="flush", buffer_id="main")

        # From dictionary
        data = {"action": "flush", "timestamp": "2025-01-15"}
        yield create_metadata(**data)
    """
    return Metadata(**kwargs)


class RuntimeComponent:
    """A class to store runtime variables and constants.  This is available to all
    segments and sources for pipelines compiled from a chatterlang script.
    """

    _variable_store: dict[str, Any]
    _const_store: dict[str, Any]

    def __init__(self) -> None:
        self._variable_store = {}
        self._const_store = {}

    @property
    def variable_store(self) -> dict[str, Any]:
        return self._variable_store

    @variable_store.setter
    def variable_store(self, value: dict[str, Any]) -> None:
        self._variable_store = value

    @property
    def const_store(self) -> dict[str, Any]:
        return self._const_store

    @const_store.setter
    def const_store(self, value: dict[str, Any]) -> None:
        self._const_store = value

    def add_constants(
        self,
        constants: Annotated[dict[str, Any], "Dictionary of constants to add"],
        override: Annotated[
            bool,
            "If True, new constants override existing ones. If False, existing constants are preserved.",
        ] = True,
    ) -> None:
        """Add constants to the const_store."""
        if override:
            self._const_store.update(constants)
        else:
            for key, value in constants.items():
                if key not in self._const_store:
                    self._const_store[key] = value


class HasRuntimeComponent:
    """A mixin class to add a runtime component to a segment or source."""

    _runtime: RuntimeComponent | None = None

    #: The name the component was written with in a ChatterLang script, set
    #: by the compiler; run-time errors name the segment by it (see
    #: :func:`raised_in`). ``None`` for components built with the pipe API,
    #: which are named by their class.
    chatterlang_name: str | None = None

    @property
    def runtime(self) -> RuntimeComponent | None:
        return self._runtime

    @runtime.setter
    def runtime(self, value: RuntimeComponent) -> None:
        self._runtime = value


def _keyword_names(
    func: Callable[..., Any], wrapper_params: tuple[str, ...], skip_first: bool = False
) -> list[str] | None:
    """Keyword parameters a decorator-made component accepts.

    ``wrapper_params`` are the names the generated class handles itself.
    ``skip_first`` drops the function's first parameter, which is the input
    stream or item rather than a setting. Returns None when the function
    cannot be introspected or takes ``**kwargs``, i.e. when any name may be
    valid.
    """
    try:
        params = list(inspect.signature(func).parameters.values())
    except (TypeError, ValueError):
        return None
    if any(p.kind == p.VAR_KEYWORD for p in params):
        return None
    if skip_first:
        params = params[1:]
    names = [
        p.name for p in params if p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)
    ]
    return names + list(wrapper_params)


_UNEXPECTED_KEYWORD = re.compile(r"got an unexpected keyword argument '(\w+)'")


def _call_function(
    func: Callable[..., Any],
    valid: list[str] | None,
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
) -> Any:
    """Call a decorated function, naming its valid parameters on a bad keyword.

    Only a keyword the caller supplied and the function does not accept is
    rewritten, so a ``TypeError`` raised inside the function body passes
    through untouched.
    """
    try:
        return func(*args, **kwargs)
    except TypeError as e:
        match = _UNEXPECTED_KEYWORD.search(str(e))
        if (
            valid is None
            or match is None
            or match[1] not in kwargs
            or match[1] in valid
        ):
            raise
        raise TypeError(f"{e}. Valid parameters: {', '.join(valid)}.") from e


def filter_out_metadata(input_iter: Iterable[Any]) -> Iterable[Any]:
    yield from (item for item in input_iter if not is_metadata(item))


def _reject_uncalled(other: Any) -> None:
    """Raise a clear TypeError when ``|`` is given a class instead of an instance.

    ``echo(...) | uppercase`` (parentheses forgotten) otherwise fails inside
    ``registerUpstream`` with a message about a missing argument.
    """
    if isinstance(other, type):
        # Decorator-made classes are named after their function elsewhere.
        func = getattr(other, "_original_func", None)
        name = getattr(func, "__name__", other.__name__)
        raise TypeError(
            f"Cannot pipe into '{name}' itself: call it to create the source "
            f"or segment first, e.g. `... | {name}()`."
        )


# --------------------------------------------------------------------------
# Signatures: what a component requires and emits (see talkpipe.pipe.signature)
# --------------------------------------------------------------------------

_EMPTY = inspect.Parameter.empty
_POSITIONAL = (
    inspect.Parameter.POSITIONAL_ONLY,
    inspect.Parameter.POSITIONAL_OR_KEYWORD,
)


def _capture_init_params(cls: type) -> None:
    """Make instances of ``cls`` remember the arguments they were built with.

    Wraps an ``__init__`` defined on ``cls`` itself. The outermost
    constructor wins, so a subclass that calls ``super().__init__`` records
    its own arguments, not the ones it passes up. ``functools.wraps`` keeps
    the original signature visible to ``inspect``.
    """
    init = cls.__dict__.get("__init__")
    if init is None or getattr(init, "_captures_init_params", False):
        return

    try:
        own_signals = "process_signals" in inspect.signature(init).parameters
    except (TypeError, ValueError):
        own_signals = False

    @functools.wraps(init)
    def __init__(self: Any, *args: Any, **kwargs: Any) -> None:
        if "_init_params" not in self.__dict__:
            self.__dict__["_init_params"] = (args, dict(kwargs))
        # ``process_signals`` is the documented spelling of
        # ``process_metadata``; every component accepts it, whether or not
        # its own constructor names it.
        if own_signals or "process_signals" not in kwargs:
            init(self, *args, **kwargs)
            return
        signals = kwargs.pop("process_signals")
        init(self, *args, **kwargs)
        self.process_metadata = bool(signals)

    __init__._captures_init_params = True  # type: ignore[attr-defined]  # marker on the wrapper
    cls.__init__ = __init__  # type: ignore[misc]  # replacing the constructor is the point


def _accept_process_signals(decorator_kwargs: dict[str, Any]) -> None:
    """Let a decorator take ``process_signals=``, as a constructor does."""
    if "process_signals" in decorator_kwargs:
        decorator_kwargs["process_metadata"] = bool(
            decorator_kwargs.pop("process_signals")
        )


def _function_hints(func: Callable[..., Any]) -> dict[str, Any]:
    try:
        return get_type_hints(func, include_extras=True)
    except Exception:  # unresolvable forward references and the like
        return {}


def _first_parameter(func: Callable[..., Any]) -> str | None:
    try:
        params = list(inspect.signature(func).parameters.values())
    except (TypeError, ValueError):
        return None
    return params[0].name if params else None


def effective_params(
    component: type,
    args: tuple[Any, ...] = (),
    kwargs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """The named parameters ``component(*args, **kwargs)`` would run with.

    Layers, lowest first: the defaults in the signature, the keyword
    arguments given to ``@segment(...)`` / ``@source(...)`` /
    ``@field_segment(...)``, positional arguments, keyword arguments. Used to
    ask a component for its signature without constructing it.
    """
    func = getattr(component, "_original_func", None)
    if func is not None:
        params = list(inspect.signature(func).parameters.values())
        if getattr(component, "_data_param", None) is not None:
            params = params[1:]
    else:
        params = list(inspect.signature(component.__init__).parameters.values())[1:]  # type: ignore[misc]  # reading the constructor's signature
    out: dict[str, Any] = {p.name: p.default for p in params if p.default is not _EMPTY}
    if func is not None:
        out.update(getattr(component, "_wrapper_defaults", {}))
        out.update(getattr(component, "_decorator_kwargs", {}))
    positional = [p.name for p in params if p.kind in _POSITIONAL]
    out.update(zip(positional, args, strict=False))
    out.update(kwargs or {})
    return out


def component_io(
    component: type,
    kwargs: dict[str, Any] | None = None,
    args: tuple[Any, ...] = (),
) -> IO:
    """The signature of a source or segment class for the given parameters.

    Nothing is constructed. A component that declares nothing, whose
    signature depends on a value that is not known yet, or whose declaration
    fails, is unknown.
    """
    describe = getattr(component, "io_signature", None)
    if describe is None:
        return IO()
    try:
        result = describe(Params(effective_params(component, args, kwargs)))
    except Exception as e:
        logger.debug(
            f"No signature for {getattr(component, '__name__', component)}: {e}"
        )
        return IO()
    return result if isinstance(result, IO) else IO()


def _declared_io(cls: type, params: Params) -> IO | None:
    declaration = getattr(cls, "__io__", None)
    if declaration is None:
        return None
    if isinstance(declaration, IO):
        return declaration
    result: IO = declaration(params)
    return result


def _stream_io(cls: type) -> IO:
    """Signature of a ``@segment`` / ``@source`` function from its annotations.

    ``Iterable[T]`` in and ``Iterator[U]`` out give ``T`` and ``U``. ``Any``
    and missing annotations are unknown. The same type variable on both
    sides means the segment emits what it receives.
    """
    func = getattr(cls, "_original_func", None)
    if func is None:
        return IO()
    hints = _function_hints(func)
    out_item = stream_item_annotation(hints.get("return", Any))
    data_param = getattr(cls, "_data_param", None)
    if data_param is None:
        return IO(emits=from_annotation(out_item))
    in_item = stream_item_annotation(hints.get(data_param, Any))
    if isinstance(in_item, TypeVar) and in_item is out_item:
        return IO(emits=INPUT)
    accepted = from_annotation(in_item)
    declared = IO(emits=from_annotation(out_item))
    if accepted == UNKNOWN:
        return declared
    return IO(requires=(Requires(accepted),), emits=declared.emits)


def _field_value_io(cls: type, params: Params) -> IO:
    """Signature of a field segment: the ``field`` / ``set_as`` protocol.

    A ``@field_segment`` function's first-parameter and return annotations
    are the value read and the result produced. A class-based field segment
    says nothing about either unless it declares a signature, but ``set_as``
    still means "the incoming item with a field added".
    """
    value: Type = UNKNOWN
    result: Type = UNKNOWN
    func = getattr(cls, "_original_func", None)
    data_param = getattr(cls, "_data_param", None)
    if func is not None and data_param is not None:
        hints = _function_hints(func)
        value = from_annotation(hints.get(data_param, Any))
        returned = hints.get("return", Any)
        if params["multi_emit"]:
            if is_stream_annotation(returned):
                result = from_annotation(stream_item_annotation(returned))
            else:
                listed = from_annotation(returned)
                result = getattr(listed, "item", UNKNOWN)
        else:
            result = from_annotation(returned)
    return field_io(params, value, result)


class SignatureConformanceError(AssertionError):
    """A component emitted an item that its declared signature does not allow.

    Raised only in conformance mode (``TALKPIPE_CHECK_SIGNATURES=1``), which
    exists so a test suite can prove that declarations describe what the
    components really emit.
    """


# Read once at import: this is a switch for test runs, not a runtime setting.
_check_conformance = os.environ.get(f"TALKPIPE_{CHECK_SIGNATURES}", "") == "1"


def _conforming(component: Any, stream: Iterator[Any]) -> Iterator[Any]:
    """In conformance mode, check each emitted item against the declaration."""
    if not _check_conformance or not getattr(component, "_check_emitted", True):
        return stream
    expected = substitute(component.describe_io().emits, UNKNOWN)
    if isinstance(expected, Unknown):
        return stream

    def checked() -> Iterator[Any]:
        for item in stream:
            if not is_metadata(item) and not conforms(item, expected):
                name = getattr(
                    getattr(component, "_original_func", None),
                    "__name__",
                    type(component).__name__,
                )
                raise SignatureConformanceError(
                    f"{name} declares that it emits {describe(expected)}, but "
                    f"emitted {type(item).__name__}: {item!r:.200}"
                )
            yield item

    return checked()


def _instance_io(component: Any) -> IO:
    args, kwargs = component.__dict__.get("_init_params", ((), {}))
    return component_io(type(component), kwargs, args)


class PipeTypeWarning(UserWarning):
    """A segment was piped after something whose items it cannot work with."""


class PipeTypeError(TypeError):
    """Raised instead of :class:`PipeTypeWarning` when ``type_check`` is
    ``"error"``."""


_TYPE_CHECK_MODES = ("warn", "error", "off")
_unrecognized_modes: set[str] = set()
_type_checks_suspended: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "talkpipe_type_checks_suspended", default=False
)


def type_check_mode() -> str:
    """How a definite type mismatch between components is handled.

    ``"warn"`` (the default), ``"error"`` or ``"off"``, from the
    ``type_check`` configuration value (``TALKPIPE_type_check`` in the
    environment, ``type_check = ...`` in ``~/.talkpipe.toml``).
    """
    try:
        value = str(get_config().get(TYPE_CHECK, "warn")).strip().lower()
    except Exception:
        return "warn"
    if value not in _TYPE_CHECK_MODES:
        if value not in _unrecognized_modes:
            _unrecognized_modes.add(value)
            logger.warning(
                f"Unrecognized type_check value {value!r}; using 'warn'. "
                f"Expected one of: {', '.join(_TYPE_CHECK_MODES)}."
            )
        return "warn"
    return value


def type_checks_suspended() -> bool:
    """True while something else (the ChatterLang compiler) is doing the
    checking and ``|`` should stay quiet."""
    return _type_checks_suspended.get()


@contextlib.contextmanager
def suspend_type_checks() -> Iterator[None]:
    """Build pipelines without the ``|`` type check, within this context."""
    token = _type_checks_suspended.set(True)
    try:
        yield
    finally:
        _type_checks_suspended.reset(token)


_SILENCE_HINT = (
    " (Type check: if the component's declared types are wrong, fix its item "
    "annotations or its @declare_io; to turn the check off set "
    "TALKPIPE_type_check=off.)"
)


def _component_label(component: Any) -> str:
    func = getattr(component, "_original_func", None)
    return str(getattr(func, "__name__", type(component).__name__))


def _check_pipe(left: Any, right: Any) -> None:
    """Check ``left | right``: can ``right`` work with what ``left`` emits?

    Only a definite mismatch is reported, as a warning or an error according
    to :func:`type_check_mode`. An undeclared component on either side is
    unknown and never reported.
    """
    if _type_checks_suspended.get() or isinstance(right, AbstractSource):
        return
    mode = type_check_mode()
    if mode == "off":
        return
    try:
        upstream = substitute(left.describe_io().emits, UNKNOWN)
        found = check(upstream, right.describe_io(), _component_label(right))
    except Exception as e:  # a faulty declaration must not break a pipeline
        logger.debug(f"Type check skipped: {e}")
        return
    mismatches = [d for d in found if d.severity == "mismatch"]
    if not mismatches:
        return
    message = mismatches[0].message + _SILENCE_HINT
    if mode == "error":
        raise PipeTypeError(message)
    # stacklevel 3: _check_pipe <- __or__ <- the line that wrote ``a | b``
    warnings.warn(message, PipeTypeWarning, stacklevel=3)


def _is_content(value: Any) -> bool:
    return isinstance(value, str) and value == CONTENT


def _content_params(component: Any, paths: bool = True) -> list[str]:
    """The path parameters this instance was given ``CONTENT`` for and that
    have not been resolved yet. A path parameter is one its signature
    records as naming a field of the incoming item; with ``paths`` False,
    the other parameters holding that text instead, where it is plain text."""
    args, kwargs = getattr(component, "__dict__", {}).get("_init_params", ((), {}))
    if not any(_is_content(v) for v in (*args, *kwargs.values())):
        return []
    given = effective_params(type(component), args, kwargs)
    declared = {
        r.param for r in component.describe_io().requires if isinstance(r, Requires)
    }
    return [
        name
        for name, value in given.items()
        if _is_content(value) and (name in declared) is paths
    ]


def _fill_content(left: Any, right: Any) -> None:
    """Resolve ``CONTENT`` in the parameters of ``right`` for ``left | right``.

    The marker becomes the primary content field of what ``left`` emits, or
    the whole item. It is an instruction rather than a check, so one that
    cannot be resolved raises :class:`PipeTypeError` in every
    ``type_check`` mode. Nothing is constructed again: the segment is asked
    to re-point the parameter (``_bind_path``).
    """
    while isinstance(right, Pipeline) and right.operations:
        right = right.operations[0]
    if isinstance(right, AbstractSource):
        return
    label = _component_label(right)
    plain = _content_params(right, paths=False)
    if plain and not _type_checks_suspended.get() and type_check_mode() != "off":
        for param in plain:
            # stacklevel 3: _fill_content <- __or__ <- the line with ``a | b``
            warnings.warn(
                content_as_text(right.describe_io(), param, label),
                PipeTypeWarning,
                stacklevel=3,
            )
    marked = _content_params(right)
    if not marked:
        return
    try:
        upstream = substitute(left.describe_io().emits, UNKNOWN)
    except Exception as e:  # a faulty declaration is an undeclared one
        logger.debug(f"No upstream type for {label}: {e}")
        upstream = UNKNOWN
    signature = right.describe_io()
    kwargs = right.__dict__["_init_params"][1]
    for param in marked:
        try:
            path = content_path(upstream, signature, param, label)
        except ContentUnresolved as e:
            raise PipeTypeError(str(e)) from None
        if path is None or not right._bind_path(param, path):
            raise PipeTypeError(
                f'{label}: {param}="{CONTENT}" cannot be filled in here, because '
                "this segment does not let the parameter be changed once it is "
                "constructed (a function-based segment needs it passed by "
                "keyword; a class lists it in _path_params). Name the field "
                f'explicitly instead: {param}="{path}".'
            )
        # The instance now describes itself as if the path had been given
        # (a keyword outranks the same parameter given by position).
        kwargs[param] = path


class AbstractSegment(ABC, HasRuntimeComponent, Generic[T, U]):
    """Abstract base class for all segments in the TalkPipe framework.

    A segment is an operation that can be applied to an iterable input,
    producing an iterable output. Segments are the building blocks of
    data processing pipelines in TalkPipe.

    Key characteristics:
    - Input and output types can be different (T -> U)
    - Number of input items may differ from output items
    - Can be chained together using the | operator
    - Supports lazy evaluation through iterators
    - By default, metadata objects are passed through without processing

    Segments can be chained together to create pipelines:
        pipeline = segment1 | segment2 | segment3

    Attributes:
        upstream (List[AbstractSegment]): List of upstream segments
        downstream (List[AbstractSegment]): List of downstream segments
        process_metadata (bool): If True, metadata objects are passed to transform().
                                 If False (default), metadata is filtered out to preserve
                                 streaming without buffering. Segments that need metadata
                                 (e.g., for flush signals) must set process_metadata=True.
    """

    # Set by the @segment / @source / @field_segment decorators on the classes
    # they generate; the defaults describe a hand-written class.
    _data_param: ClassVar[str | None] = None
    _decorator_kwargs: ClassVar[dict[str, Any]] = {}
    _wrapper_defaults: ClassVar[dict[str, Any]] = {}
    # Parameters that name a path into the incoming item and are kept, as
    # given, in the instance attribute of the same name, which is only read
    # when items arrive. Listing one lets ``|`` fill it in for ``CONTENT``
    # (see _bind_path).
    _path_params: ClassVar[tuple[str, ...]] = ()

    def __init__(
        self,
        process_metadata: Annotated[
            bool,
            "If True, metadata objects will be passed to transform(). If False, metadata is automatically passed through.",
        ] = False,
        process_signals: Annotated[
            bool | None, "Another name for process_metadata; wins when given"
        ] = None,
    ):
        self.upstream: list[AbstractSegment[Any, Any] | AbstractSource[Any]] = []
        self.downstream: list[AbstractSegment[Any, Any]] = []
        self.process_metadata = (
            process_metadata if process_signals is None else bool(process_signals)
        )

    @property
    def process_signals(self) -> bool:
        """Whether signals are passed to this component rather than around
        it. Another name for ``process_metadata``."""
        return self.process_metadata

    @process_signals.setter
    def process_signals(self, value: bool) -> None:
        self.process_metadata = value

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        _capture_init_params(cls)

    @classmethod
    def io_signature(cls, params: Params) -> IO:
        """What this segment requires of its input and what it emits.

        ``params`` are the parameters the segment is, or would be,
        constructed with; nothing is constructed to answer. The default uses
        a ``@declare_io`` declaration when there is one, then the type
        annotations of a decorated function, and is otherwise unknown.
        Override it for a segment whose shape depends on its parameters in a
        way a declaration cannot express.
        """
        declared = _declared_io(cls, params)
        return declared if declared is not None else _stream_io(cls)

    def describe_io(self) -> IO:
        """The signature of this instance, from the arguments it was built with."""
        return _instance_io(self)

    def _bind_path(self, param: str, path: str) -> bool:
        """Make the parameter ``param`` name ``path`` on this constructed segment.

        Called by ``|`` to resolve ``CONTENT``; the constructor is not run
        again. Returns False when the parameter cannot be re-pointed, which
        ``|`` reports. Handles the parameters in ``_path_params`` and the
        keyword arguments of a decorated function.
        """
        if param in self._path_params:
            setattr(self, param, path)
            return True
        call_kwargs = self.__dict__.get("_call_kwargs")
        if call_kwargs is not None and param in call_kwargs:
            call_kwargs[param] = path
            return True
        return False

    @abstractmethod
    def transform(
        self,
        input_iter: Annotated[Iterable[T], "An iterable of input items to process"],
    ) -> Iterator[U]:
        """Transform input items into output items.

        This is the core method that must be implemented by all segment subclasses.
        It defines how the segment processes data flowing through the pipeline.

        Returns:
            Iterator[U]: An iterator yielding transformed output items

        Notes:
            - The number of output items need not equal the number of input items
            - The segment may consume only part of the input iterator
            - Implementation should use yield to produce output lazily
            - Input iterator may be consumed multiple times if needed

        Examples:
            # Simple 1:1 transformation
            def transform(self, input_iter):
                for item in input_iter:
                    yield item.upper()

            # Filtering (reducing items)
            def transform(self, input_iter):
                for item in input_iter:
                    if item > 0:
                        yield item

            # Expanding (increasing items)
            def transform(self, input_iter):
                for item in input_iter:
                    yield item
                    yield item * 2
        """

    def registerUpstream(
        self, upstream: "AbstractSegment[Any, Any] | AbstractSource[Any]"
    ) -> None:
        """Register an upstream segment.

        Used internally by the Pipe API to track dependencies when chaining segments.
        This allows the segment to know what segment is feeding it data.

        Args:
            upstream: The upstream segment that feeds data into this segment
        """
        self.upstream.append(upstream)

    def registerDownstream(self, downstream: "AbstractSegment[Any, Any]") -> None:
        """Register a downstream segment.

        Used internally by the Pipe API to track dependencies when chaining segments.
        This allows the segment to know what segments consume its output.

        Args:
            downstream: The downstream segment that consumes this segment's output
        """
        self.downstream.append(downstream)

    def __or__(self, other: "AbstractSegment[U, Any]") -> "Pipeline":
        """Allows chaining operations using the | (or) operator."""
        _reject_uncalled(other)
        _fill_content(self, other)
        _check_pipe(self, other)
        self.registerDownstream(other)
        other.registerUpstream(self)
        return Pipeline(self, other)

    def __call__(self, input_iter: Iterable[T] | None = None) -> Iterator[U]:
        logger.debug(f"Running segment {self.__class__.__name__}")
        unresolved = _content_params(self)
        if unresolved:
            raise PipeTypeError(
                f'{_component_label(self)}: {unresolved[0]}="{CONTENT}" has not '
                "been resolved. It stands for the content of what the previous "
                "step emits and is filled in by `previous | segment`; a segment "
                "used on its own must name the field explicitly "
                f'({unresolved[0]}="...").'
            )

        if input_iter is None:
            input_iter = iter([])

        # Handle metadata when process_metadata=False
        if not self.process_metadata:
            if len(self.downstream) > 0:
                ans = bypass(input_iter, lambda x: is_metadata(x), self.transform)
            else:
                ans = self.transform(filter_out_metadata(input_iter))
            return _conforming(self, ans)
        # process_metadata=True: pass everything to transform including metadata
        # Segments can handle metadata positioning themselves if needed
        ans = self.transform(input_iter)
        logger.debug(f"Finished segment {self.__class__.__name__}")
        return _conforming(self, ans)

    def as_function(
        self,
        single_in: Annotated[
            bool, "If True, the function will expect a single input argument."
        ] = False,
        single_out: Annotated[
            bool, "If True, the function will return a single output."
        ] = False,
    ) -> Callable[..., Any]:
        """Convert the segment to a callable function.

        By default, the function will expect and return an iterable.
        single_in and single_out can be set to True to expect a single input and return a single output.

        With single_in=False, a bare ``str`` or ``bytes`` argument is still iterated
        one element at a time, but a ``UserWarning`` is emitted because that is
        rarely what the caller intended.
        """

        def func(item: Any = None) -> Any:
            if not single_in and isinstance(item, str | bytes):
                warnings.warn(
                    "a string was passed as the input iterable and will be processed "
                    "one character at a time; pass single_in=True to treat it as one "
                    "item, or wrap it in a list.",
                    UserWarning,
                    stacklevel=2,
                )
            try:
                results = list(self([item] if single_in else item))
            except Exception as exc:
                # A pipeline has already named the segment; a lone segment
                # (a one-segment script) is named here.
                _record_raised_in(exc, self)
                raise
            if single_out:
                if len(results) != 1:
                    raise ValueError(
                        f"Expected 1 result, got {len(results)}: single_out=True "
                        "needs the pipeline to emit exactly one item; leave it "
                        "off to get a list"
                    )
                return results[0]
            return results

        return func


class AbstractSource(ABC, HasRuntimeComponent, Generic[U]):
    """Abstract base class for data sources that can start a pipeline.

    Sources are the entry points for data pipelines - they generate data without
    requiring input from upstream segments. Sources can read from files, databases,
    APIs, or generate synthetic data.

    Key characteristics:
    - No input required (unlike segments)
    - Can be chained with segments using the | operator
    - Must implement the generate() method
    - Supports lazy evaluation through iterators
    - Can emit metadata objects alongside regular data items

    Examples of sources:
    - File readers (CSV, JSON, text files)
    - Database queries
    - API endpoints
    - Random data generators
    - User input prompts

    Attributes:
        upstream (List): Always empty (sources have no upstream)
        downstream (List[AbstractSegment]): List of downstream segments
        process_metadata (bool): Not used for sources (they generate, not transform),
                                 but included for API consistency
    """

    # Set by the @segment / @source / @field_segment decorators on the classes
    # they generate; the defaults describe a hand-written class.
    _data_param: ClassVar[str | None] = None
    _decorator_kwargs: ClassVar[dict[str, Any]] = {}
    _wrapper_defaults: ClassVar[dict[str, Any]] = {}

    def __init__(
        self,
        process_metadata: Annotated[
            bool, "Not used for sources, but included for API consistency"
        ] = False,
        process_signals: Annotated[
            bool | None, "Another name for process_metadata; wins when given"
        ] = None,
    ):
        self.upstream: list[AbstractSegment[Any, Any] | AbstractSource[Any]] = []
        self.downstream: list[AbstractSegment[Any, Any]] = []
        self.process_metadata = (
            process_metadata if process_signals is None else bool(process_signals)
        )

    @property
    def process_signals(self) -> bool:
        """Whether signals are passed to this component rather than around
        it. Another name for ``process_metadata``."""
        return self.process_metadata

    @process_signals.setter
    def process_signals(self, value: bool) -> None:
        self.process_metadata = value

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        _capture_init_params(cls)

    @classmethod
    def io_signature(cls, params: Params) -> IO:
        """What this source emits.

        ``params`` are the parameters the source is, or would be,
        constructed with; nothing is constructed to answer. The default uses
        a ``@declare_io`` declaration when there is one, then the type
        annotations of a decorated function, and is otherwise unknown.
        Override it for a source whose shape depends on its parameters in a
        way a declaration cannot express.
        """
        declared = _declared_io(cls, params)
        return declared if declared is not None else _stream_io(cls)

    def describe_io(self) -> IO:
        """The signature of this instance, from the arguments it was built with."""
        return _instance_io(self)

    @abstractmethod
    def generate(self) -> Iterator[U]:
        """Generate data items for the pipeline.

        This is the core method that must be implemented by all source subclasses.
        It defines how the source produces data to feed into the pipeline.

        Returns:
            Iterator[U]: An iterator yielding data items

        Notes:
            - May generate finite or infinite sequences
            - Should use yield to produce items lazily
            - Implementation depends on the data source type
            - May involve I/O operations (files, network, databases)

        Examples:
            # File-based source
            def generate(self):
                with open(self.filename) as f:
                    for line in f:
                        yield line.strip()

            # Infinite sequence source
            def generate(self):
                counter = 0
                while True:
                    yield counter
                    counter += 1

            # API-based source
            def generate(self):
                response = requests.get(self.url)
                for item in response.json():
                    yield item
        """

    def registerUpstream(self, upstream: "AbstractSegment[Any, Any]") -> None:
        raise RuntimeError("Cannot register an upstream segment for a source.")

    def registerDownstream(self, downstream: "AbstractSegment[Any, Any]") -> None:
        """Register a downstream segment.

        Used internally by the Pipe API to track dependencies when chaining sources with segments.
        This allows the source to know what segments consume its output.

        Args:
            downstream: The downstream segment that consumes this source's output
        """
        self.downstream.append(downstream)

    def __or__(self, other: "AbstractSegment[U, Any]") -> "Pipeline":
        """Allows chaining operations using the | (or) operator."""
        _reject_uncalled(other)
        _fill_content(self, other)
        _check_pipe(self, other)
        self.registerDownstream(other)
        other.registerUpstream(self)
        return Pipeline(self, other)

    def __call__(self) -> Iterator[U]:
        """Allows calling the instance to generate an iterator."""
        logger.debug(f"Running source {self.__class__.__name__}")
        ans = self.generate()
        logger.debug(f"Finished source {self.__class__.__name__}")
        return _conforming(self, ans)


def _keep_declarations(func: Callable[..., Any], component: type) -> None:
    """Take over what was declared below ``@segment`` / ``@source``, on the
    function, so that the order of the decorators does not matter."""
    for name in ("__io__", "__category__", "__check__", "__interaction__"):
        if name in vars(func):
            setattr(component, name, vars(func)[name])


@overload
def source(func: Callable[[], Iterable[U]], /) -> type[AbstractSource[U]]: ...


@overload
def source(
    *decorator_args: Any, **decorator_kwargs: Any
) -> Callable[[Callable[P, Iterable[U]]], Callable[P, AbstractSource[U]]]: ...


def source(
    *decorator_args: Annotated[Any, "Positional arguments for the input generator"],
    **decorator_kwargs: Annotated[Any, "Keyword arguments for the input generator"],
) -> Any:
    """Decorator to convert a function into a source class with optional parameters.

    Sources are entry points for pipelines. They generate data without requiring input.
    This decorator converts a generator function into a reusable Source class.

    Can be used with or without arguments:

        # Without arguments - the same as @source(); parameters work too
        @source
        def myNumbers():
            for i in range(10):
                yield i

        # With arguments - function parameters become instance parameters
        @source()
        def myLines(filename: str):
            with open(filename) as f:
                for line in f:
                    yield line.strip()

    The decorated function should yield items to be consumed by segments downstream.

    Returns:
        A Source class that can be instantiated and chained into pipelines.
        The class preserves the original function's docstring for documentation.

    Examples:
        # Create and use sources
        numbers = myNumbers()
        lines = myLines("data.txt")

        # Chain with segments
        pipeline = myNumbers() | some_segment | output_segment
    """
    # Determine if used with or without arguments
    if len(decorator_args) == 1 and callable(decorator_args[0]):
        # Called without arguments, first arg is the function
        func = decorator_args[0]
        if _keyword_names(func, ()) != []:
            # the function has parameters of its own: they become the
            # source's parameters, exactly as with @source()
            return source()(func)

        class FunctionSource(AbstractSource[U]):
            def __init__(self, process_metadata: bool = False):
                super().__init__(process_metadata=process_metadata)
                # Store reference to original function for documentation access
                self._original_func = func

            def generate(self) -> Iterator[U]:
                # If the function returns an iterator, use it
                yield from func()

        # Set the name of the class to match the original function
        FunctionSource.__name__ = f"{func.__name__}Input"
        # Preserve original function's docstring and metadata
        FunctionSource.__doc__ = func.__doc__
        FunctionSource._original_func = func
        _keep_declarations(func, FunctionSource)
        FunctionSource._data_param = None
        FunctionSource._decorator_kwargs = {}
        return FunctionSource

    # Called with arguments, return a decorator
    _accept_process_signals(decorator_kwargs)

    def decorator(func: Callable[P, Iterable[U]]) -> type[AbstractSource[U]]:
        valid = _keyword_names(func, ("process_metadata",))

        class ParameterizedSource(AbstractSource[U]):
            _valid_params = valid

            def __init__(self, *init_args: Any, **init_kwargs: Any) -> None:
                """
                Initialize the input generator with constructor arguments.
                Combines decorator-level and constructor-level arguments.
                """
                # Merge decorator and constructor arguments
                # Constructor arguments take precedence
                process_metadata = init_kwargs.pop(
                    "process_metadata", decorator_kwargs.get("process_metadata", False)
                )
                super().__init__(process_metadata=process_metadata)
                # Create merged kwargs without process_metadata (it's already handled above)
                merged_kwargs = {
                    k: v
                    for k, v in {**decorator_kwargs, **init_kwargs}.items()
                    if k != "process_metadata"
                }

                # Bind arguments to the function
                self._func: Callable[[], Iterable[U]] = lambda: _call_function(
                    func, valid, init_args, merged_kwargs
                )
                # Store reference to original function for documentation access
                self._original_func = func

            def generate(self) -> Iterator[U]:
                # If the function returns an iterator, use it
                return iter(self._func())

        # Set the name of the class to match the original function
        ParameterizedSource.__name__ = f"{func.__name__}Input"
        # Preserve original function's docstring and metadata
        ParameterizedSource.__doc__ = func.__doc__
        ParameterizedSource._original_func = func
        _keep_declarations(func, ParameterizedSource)
        ParameterizedSource._data_param = None
        ParameterizedSource._decorator_kwargs = dict(decorator_kwargs)
        return ParameterizedSource

    return decorator


@overload
def segment(
    func: Callable[[Iterable[T]], Iterable[U]], /
) -> type[AbstractSegment[T, U]]: ...


@overload
def segment(
    *decorator_args: Any, **decorator_kwargs: Any
) -> Callable[
    [Callable[Concatenate[Iterable[T], P], Iterable[U]]],
    Callable[P, AbstractSegment[T, U]],
]: ...


def segment(
    *decorator_args: Annotated[Any, "Positional arguments for the operation"],
    **decorator_kwargs: Annotated[Any, "Keyword arguments for the operation"],
) -> Any:
    """Decorator to convert a function into a segment class with optional parameters.

    Segments are operations that transform data flowing through pipelines.
    This decorator converts a transformation function into a reusable Segment class.

    Can be used with or without arguments:

        # Without arguments - the same as @segment(); parameters work too
        @segment
        def uppercase(items):
            for item in items:
                yield item.upper()

        # With arguments - function receives items and additional parameters
        @segment()
        def filterByValue(items, field: str, target: str):
            for item in items:
                if item.get(field) == target:
                    yield item

    The decorated function receives an iterable of input items and should yield
    output items. This enables lazy evaluation - items flow through the pipeline
    on-demand rather than being fully buffered.

    Returns:
        A Segment class that can be instantiated and chained into pipelines.
        The class preserves the original function's docstring for documentation.

    Examples:
        # Create and use segments
        upper = uppercase()
        filtered = filterByValue(field="status", target="active")

        # Chain segments together
        pipeline = source | uppercase() | filterByValue(field="type", target="user")
    """
    # Determine if used with or without arguments
    if len(decorator_args) == 1 and callable(decorator_args[0]):
        # Called without arguments, first arg is the function
        func = decorator_args[0]
        if _keyword_names(func, (), skip_first=True) != []:
            # parameters after the items become the segment's parameters,
            # exactly as with @segment()
            return segment()(func)

        class FunctionSegment(AbstractSegment[T, U]):
            def __init__(self, process_metadata: bool = False):
                super().__init__(process_metadata=process_metadata)
                # Store reference to original function for documentation access
                self._original_func = func

            def transform(self, input_iter: Iterable[T]) -> Iterator[U]:
                result: Iterator[U] = func(input_iter)
                return result

        # Set the name of the class to match the original function
        FunctionSegment.__name__ = f"{func.__name__}Operation"
        # Preserve original function's docstring and metadata
        FunctionSegment.__doc__ = func.__doc__
        FunctionSegment._original_func = func
        _keep_declarations(func, FunctionSegment)
        FunctionSegment._data_param = _first_parameter(func)
        FunctionSegment._decorator_kwargs = {}
        return FunctionSegment

    # Called with arguments, return a decorator
    _accept_process_signals(decorator_kwargs)

    def decorator(
        func: Callable[Concatenate[Iterable[T], P], Iterable[U]],
    ) -> type[AbstractSegment[T, U]]:
        valid = _keyword_names(func, ("process_metadata",), skip_first=True)

        class ParameterizedSegment(AbstractSegment[T, U]):
            _valid_params = valid

            def __init__(self, *init_args: Any, **init_kwargs: Any) -> None:
                """
                Initialize the operation with constructor arguments.
                Combines decorator-level and constructor-level arguments.
                """
                # Merge decorator and constructor arguments
                # Constructor arguments take precedence
                process_metadata = init_kwargs.pop(
                    "process_metadata", decorator_kwargs.get("process_metadata", False)
                )
                super().__init__(process_metadata=process_metadata)
                # Create merged kwargs without process_metadata (it's already handled above)
                merged_kwargs = {
                    k: v
                    for k, v in {**decorator_kwargs, **init_kwargs}.items()
                    if k != "process_metadata"
                }

                # Bind arguments to the function
                self._call_kwargs = merged_kwargs  # see _bind_path
                self._func: Callable[[Iterable[T]], Iterable[U]] = lambda x: (
                    _call_function(func, valid, (x, *init_args), merged_kwargs)
                )
                # Store reference to original function for documentation access
                self._original_func = func

            def transform(self, input_iter: Iterable[T]) -> Iterator[U]:
                return iter(self._func(input_iter))

        # Set the name of the class to match the original function
        ParameterizedSegment.__name__ = f"{func.__name__}Operation"
        # Preserve original function's docstring and metadata
        ParameterizedSegment.__doc__ = func.__doc__
        ParameterizedSegment._original_func = func
        _keep_declarations(func, ParameterizedSegment)
        ParameterizedSegment._data_param = _first_parameter(func)
        ParameterizedSegment._decorator_kwargs = dict(decorator_kwargs)
        return ParameterizedSegment

    return decorator


class FieldSegmentFactory(Protocol):
    """What ``@field_segment`` produces: call it with the segment's own
    parameters plus ``field``/``set_as``/``multi_emit`` to get a segment."""

    def __call__(
        self, *args: Any, **kwargs: Any
    ) -> "AbstractFieldSegment[Any, Any]": ...


@overload
def field_segment(func: Callable[..., Any], /) -> FieldSegmentFactory: ...


@overload
def field_segment(
    *decorator_args: Any, **decorator_kwargs: Any
) -> Callable[[Callable[..., Any]], FieldSegmentFactory]: ...


def field_segment(
    *decorator_args: Annotated[Any, "Positional arguments for the operation"],
    **decorator_kwargs: Annotated[Any, "Keyword arguments for the operation"],
) -> Any:
    """Decorator that creates a segment for processing a single field per item.

    Field segments are specialized segments designed to extract a field from items,
    process it, and optionally set the result back on the item. This is a common
    pattern for transforming item properties in pipelines.

    When field_segment processes an item:
    1. Extracts the specified field from the item (or uses the entire item if no field)
    2. Passes the extracted value to the decorated function
    3. Either yields the result directly or sets it on the item and yields the item

    Keyword arguments can include:
        field: The name of the field to extract from each item
        set_as: The name of the field to set with the result on the item
        multi_emit: Whether the function returns multiple results per input (advanced)

    When used without parameters:
        @field_segment
        def extractDomain(email: str):
            return email.split('@')[1]

    When used with parameters:
        @field_segment()
        def extractDomain(email: str):
            return email.split('@')[1]

    Returns:
        A FieldSegment class that can be instantiated and chained into pipelines.
        The class preserves the original function's docstring.

    Examples:
        # Extract and return just the value
        pipeline = data_source | extractDomain(field="email") | output
        # Items: [{'email': 'user@example.com'}]
        # Output: ['example.com']

        # Extract, process, and set back on item
        pipeline = data_source | extractDomain(field="email", set_as="domain") | output
        # Items: [{'email': 'user@example.com'}]
        # Output: [{'email': 'user@example.com', 'domain': 'example.com'}]
    """

    _accept_process_signals(decorator_kwargs)

    def decorator(func: Callable[..., Any]) -> type[AbstractFieldSegment[Any, Any]]:
        valid = _keyword_names(
            func,
            ("field", "set_as", "multi_emit", "process_metadata"),
            skip_first=True,
        )

        class FieldSegment(AbstractFieldSegment[Any, Any]):
            _valid_params = valid

            def __init__(self, *init_args: Any, **init_kwargs: Any) -> None:
                merged_kwargs = {**decorator_kwargs, **init_kwargs}
                field = merged_kwargs.pop("field", None)
                set_as = merged_kwargs.pop("set_as", None)
                multi_emit = merged_kwargs.pop("multi_emit", False)
                process_metadata = merged_kwargs.pop("process_metadata", False)
                super().__init__(
                    field=field,
                    set_as=set_as,
                    multi_emit=multi_emit,
                    process_metadata=process_metadata,
                )
                self._call_kwargs = merged_kwargs  # see _bind_path
                self._func: Callable[[Any], Any] = lambda x: _call_function(
                    func, valid, (x, *init_args), merged_kwargs
                )
                # Store reference to original function for documentation access
                self._original_func = func

            def process_value(self, value: Any) -> Any:
                return self._func(value)

        FieldSegment.__name__ = f"{func.__name__}FieldSegment"
        # Preserve original function's docstring and metadata
        FieldSegment.__doc__ = func.__doc__
        FieldSegment._original_func = func
        _keep_declarations(func, FieldSegment)
        FieldSegment._data_param = _first_parameter(func)
        FieldSegment._decorator_kwargs = dict(decorator_kwargs)
        FieldSegment._wrapper_defaults = {
            "field": None,
            "set_as": None,
            "multi_emit": False,
        }
        return FieldSegment

    if len(decorator_args) == 1 and callable(decorator_args[0]):
        return decorator(decorator_args[0])
    return decorator


class AbstractFieldSegment(AbstractSegment[T, U]):
    """Abstract base class for segments that process a single field and optionally set results.

    This class handles the common pattern of extracting a field from items, processing
    the field value, and optionally setting the result back on the item. This makes it
    easy for descendant classes to focus on the processing logic while field extraction
    and result assignment are handled automatically.

    The class can work in two modes:
    1. Extract and return: Process a field value and yield just the result
    2. Extract, process, and set: Process a field value and set it as a field on the item

    Attributes:
        field: The field name to extract (if None, uses entire item)
        set_as: The field name to set with the result (if None, yields result directly)
        multi_emit: Whether process_value returns multiple results (advanced usage)

    ``field`` may be ``CONTENT`` (``talkpipe.pipe.signature``): ``|`` then
    replaces it with the primary content field of what the previous step emits.

    Example:
        class ExtractDomain(AbstractFieldSegment):
            def process_value(self, email_value: str) -> str:
                return email_value.split('@')[1]

        # Usage: Extract just the domain
        extractor = ExtractDomain(field="email")
        domains = extractor({'email': 'user@example.com'})

        # Usage: Extract and set as new field
        extractor = ExtractDomain(field="email", set_as="domain")
        result = extractor({'email': 'user@example.com'})
        # Yields: {'email': 'user@example.com', 'domain': 'example.com'}
    """

    _path_params = ("field",)

    def __init__(
        self,
        field: Annotated[
            str | None, "The field to extract.  If none, use full item."
        ] = None,
        set_as: Annotated[str | None, "The field to set/append the result as."] = None,
        multi_emit: Annotated[
            bool,
            "Whether this class potentially emits multiple results per item."
            "Should be set by the subclass constructor call or the field_segment decorator, not by the user.",
        ] = False,
        process_metadata: Annotated[
            bool,
            "If True, metadata objects will be passed to transform(). If False, metadata is automatically passed through.",
        ] = False,
    ):
        super().__init__(process_metadata=process_metadata)
        self.field = field
        self.set_as = set_as
        self.multi_emit = multi_emit

    @classmethod
    def io_signature(cls, params: Params) -> IO:
        declared = _declared_io(cls, params)
        return declared if declared is not None else _field_value_io(cls, params)

    @abstractmethod
    def process_value(self, value: Any) -> Any:
        """Process the extracted field value or the entire item.

        This method must be implemented by subclasses to define how to process
        the extracted field value. Subclasses should return either a single value
        or (for advanced usage with multi_emit=True) an iterable of values.

        Args:
            value: The field value extracted from the item, or the entire item
                  if no field was specified

        Returns:
            The processed result. For standard usage, return a single value.
            For advanced usage with multi_emit=True, return an iterable.

        Examples:
            # Standard: return single value
            def process_value(self, email: str):
                return email.split('@')[1]

            # Advanced: return multiple values
            def process_value(self, text: str):
                return text.split()  # Returns list of words
        """

    def transform(self, input_iter: Iterable[T]) -> Iterator[Any]:
        """Transform input items by processing field values.

        For each input item:
        1. If the item is metadata and process_metadata=False, passes it through
        2. Extracts the specified field value (or uses entire item if field is None)
        3. Passes the extracted value to process_value()
        4. Handles results based on multi_emit setting:
           - If multi_emit=False: wraps single result in list
           - If multi_emit=True: assumes result is already iterable
        5. For each result:
           - If set_as is specified: sets result on item and yields modified item
           - If set_as is None: yields result directly

        Args:
            input_iter: An iterable of input items to process

        Yields:
            Processed items or values based on the multi_emit and set_as settings
            Metadata objects are passed through if process_metadata=False
        """
        item: Any
        for item in input_iter:
            # Handle metadata: if process_metadata=False, it was already handled by __call__
            # but if process_metadata=True, we need to handle it here
            if is_metadata(item):
                yield item
                continue

            value = (
                data_manipulation.extract_property(item, self.field)
                if self.field
                else item
            )
            processed = self.process_value(value)
            if not self.multi_emit:  # If not multi-emitting, wrap the result in a list
                processed = [processed]
            for result in processed:
                if self.set_as:
                    # copy.copy works for dicts and pydantic models alike
                    # (BaseModel.copy is deprecated in pydantic v2).
                    ans = copy.copy(item) if self.multi_emit else item
                    data_manipulation.assign_property(ans, self.set_as, result)
                    yield ans
                else:
                    yield result


# --- Naming the segment a run-time error came from ----------------------------

_RAISED_IN = "_talkpipe_raised_in"


def _component_name(op: Any) -> str:
    return getattr(op, "chatterlang_name", None) or type(op).__name__


def _record_raised_in(exc: Exception, op: Any) -> None:
    """Mark ``exc`` as raised in ``op``, unless a segment upstream already did.

    An error passes through every segment downstream of the one that raised
    it, so only the first (innermost) mark is the right one. Pipelines,
    scripts and loops are containers, not segments: the operations inside
    them mark the error.
    """
    if isinstance(op, Pipeline | Script | Loop):
        return
    if getattr(exc, _RAISED_IN, None) is not None:
        return
    name = _component_name(op)
    try:
        setattr(exc, _RAISED_IN, name)
    except AttributeError:  # an exception type that refuses new attributes
        return
    exc.add_note(f"Raised in segment '{name}'.")


def _naming_errors(op: Any, items: Iterable[Any]) -> Iterator[Any]:
    """Iterate ``items`` and mark an error raised while doing so as ``op``'s."""
    try:
        yield from items
    except Exception as exc:
        _record_raised_in(exc, op)
        raise


def raised_in(exc: BaseException) -> str | None:
    """The segment a pipeline was running when it raised ``exc``, or ``None``.

    The ChatterLang name for a compiled script, the class name otherwise.
    The same name is also in a note on the exception, which tracebacks show.
    """
    return getattr(exc, _RAISED_IN, None)


def describe_error(exc: BaseException) -> str:
    """``str(exc)`` followed by the segment that raised it, when known.

    For a one-line error report, where a traceback (and so the exception's
    notes) is not printed: ``Stop argument for islice() must be None or an
    integer (in segment 'firstN')``.
    """
    name = raised_in(exc)
    return f"{exc} (in segment '{name}')" if name else str(exc)


class Pipeline(AbstractSegment[Any, Any]):
    """A pipeline is a sequence of operations chained together for data processing.

    Each operation in the pipeline draws from the output of the previous operation.
    Pipelines support both sources (entry points) and segments (transformation operations).

    Key characteristics:
    - Operations execute in sequence: source → segment1 → segment2 → ... → segmentN
    - Data flows lazily through the pipeline on-demand
    - Sources generate initial data; segments transform it
    - Can be created using the | (pipe) operator or the Pipeline constructor
    - Metadata flows through operations, with each operation handling it according to its process_metadata flag

    Attributes:
        operations: List of AbstractSource and AbstractSegment objects in execution order

    Examples:
        # Using the pipe operator (preferred)
        pipeline = source | segment1 | segment2 | segment3

        # Using the constructor
        pipeline = Pipeline(source, segment1, segment2)

        # Execute the pipeline
        results = list(pipeline())  # Note: pass None or no arguments
    """

    def __init__(
        self,
        *operations: AbstractSource[Any] | AbstractSegment[Any, Any],
        process_metadata: bool = True,
    ):
        # Pipeline defaults to process_metadata=True so metadata flows through to operations
        # Each operation will handle metadata according to its own process_metadata flag
        super().__init__(process_metadata=process_metadata)
        self.operations = list(operations)

    # Composites are checked through their parts in conformance mode.
    _check_emitted = False

    def transform(self, input_iter: Iterable[Any] | None = None) -> Iterator[Any]:
        """Execute pipeline for iterable processing.

        Works with both sources (which generate initial data) and segments
        (which transform data from upstream operations).

        Args:
            input_iter: Not used for pipelines containing sources. Can be ignored.

        Yields:
            Final output items from the last operation in the pipeline
        """
        current_iter = input_iter
        for op in self.operations:
            try:
                current_iter = (
                    op() if isinstance(op, AbstractSource) else op(current_iter)
                )
            except Exception as exc:
                _record_raised_in(exc, op)
                raise
            if current_iter is not None:
                current_iter = _naming_errors(op, current_iter)
        if current_iter is None:
            raise TypeError("Nothing to iterate: no input and no producing operation")
        yield from current_iter

    def __or__(
        self, other: AbstractSource[Any] | AbstractSegment[Any, Any]
    ) -> "Pipeline":
        """Chain another operation onto this pipeline using the | operator.

        Args:
            other: Another AbstractSource or AbstractSegment to append

        Returns:
            A new Pipeline with the additional operation appended
        """
        _reject_uncalled(other)
        _fill_content(self, other)
        _check_pipe(self, other)
        # As ``segment | other`` does: the last operation now has a step after
        # it, so signals it does not process are passed on rather than dropped.
        last = self.operations[-1] if self.operations else None
        if isinstance(last, AbstractSegment | AbstractSource) and isinstance(
            other, AbstractSegment
        ):
            last.registerDownstream(other)
            other.registerUpstream(last)
        return Pipeline(*self.operations, other)

    def describe_io(self) -> IO:
        """The pipeline as one component: what its first segment requires and
        what its last operation emits, in terms of the pipeline's input."""
        requires: tuple[Any, ...] = ()
        emits: Type = INPUT
        for index, op in enumerate(self.operations):
            described = op.describe_io()
            if isinstance(op, AbstractSource):
                requires, emits = (), described.emits
                continue
            if index == 0:
                requires = described.requires
            emits = substitute(described.emits, emits)
        return IO(requires=requires, emits=emits)


class Script(AbstractSegment[Any, Any]):
    """A script is a sequence of segments that execute fully before the next segment begins.

    The difference between a Script and a Pipeline is timing:
    - Pipeline: Lazy evaluation - items flow through operations on-demand
    - Script: Each segment fully completes before the next one starts

    This is useful when operations have side effects or when you need to ensure
    one stage is completely finished before moving to the next. Scripts are
    particularly common in ChatterLang scripts.

    Attributes:
        segments: List of AbstractSegment and AbstractSource objects to execute in order

    Examples:
        # Create and execute a script
        script = Script([
            source,
            segment1,
            segment2,
            segment3
        ])
        results = list(script())
    """

    def __init__(self, segments: list[AbstractSegment[Any, Any]]):
        super().__init__()
        self.segments = segments

    _check_emitted = False

    def transform(
        self,
        initial_input: Annotated[Iterable[Any] | None, "The initial input data"] = None,
    ) -> Iterator[Any]:
        """Run the script with each segment fully executing before the next.

        If the first segment is an AbstractSource, it will be called to generate
        the initial input. Otherwise, the initial_input will be used. All
        intermediate segments are fully consumed (buffered) to ensure they
        complete before the next segment begins.

        Args:
            initial_input: Initial data to pass to the first segment (ignored if
                          first segment is a Source)

        Yields:
            Final output items from the last segment
        """
        current_iter = initial_input
        for i, seg in enumerate(self.segments):
            try:
                if isinstance(seg, AbstractSource):
                    current_iter = seg()
                else:
                    current_iter = seg(current_iter)
            except Exception as exc:
                _record_raised_in(exc, seg)
                raise
            if current_iter is not None:
                current_iter = _naming_errors(seg, current_iter)
            if i < len(self.segments) - 1:
                list(
                    current_iter
                )  # consume the iterator unless it is the last one.  Ensures the previous segment is fully executed
                current_iter = None
        if current_iter is None:
            raise TypeError("Nothing to iterate: no input and no producing operation")
        yield from current_iter

    def describe_io(self) -> IO:
        """Only the last segment's output leaves a script, and only the first
        segment sees the script's input."""
        if not self.segments:
            return IO()
        first = self.segments[0].describe_io()
        if len(self.segments) == 1:
            return first
        last = self.segments[-1].describe_io()
        return IO(requires=first.requires, emits=substitute(last.emits, UNKNOWN))


class Loop(AbstractSegment[Any, Any]):
    """A loop segment that executes a script multiple times over input data.

    This segment is useful for iterative processing where the same series of
    operations needs to be applied multiple times. It's particularly useful
    in ChatterLang for implementing algorithmic loops. In Python, typically
    writing a loop directly is preferred, but this class provides pipeline-based
    loop semantics.

    The Loop passes the output of one iteration as the input to the next iteration,
    allowing data to accumulate or be refined across iterations.

    Attributes:
        times: Number of iterations to execute
        script: The Script to execute repeatedly

    Examples:
        # Apply the same transformations 3 times
        loop = Loop(times=3, script=Script([segment1, segment2]))
        result = list(loop(initial_data))
    """

    def __init__(self, times: int, script: Script):
        super().__init__()
        self.times = times
        self.script = script

    _check_emitted = False

    def transform(self, initial_input: Iterable[Any] | None = None) -> Iterator[Any]:
        """Execute the script multiple times, passing output to the next iteration.

        Args:
            initial_input: Initial data for the first iteration

        Yields:
            Final output items from the last iteration
        """
        current_iter = initial_input
        for i in range(self.times):
            current_iter = self.script.transform(current_iter)
            if i < self.times - 1:
                list(current_iter)
        if current_iter is None:
            raise TypeError("Nothing to iterate: no input and no producing operation")
        yield from current_iter

    def describe_io(self) -> IO:
        return self.script.describe_io()
