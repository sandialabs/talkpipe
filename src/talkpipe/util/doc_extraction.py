"""Extract documentation from registered TalkPipe sources and segments.

Provides utilities for the ChatterLang reference generator and browser to
inspect registered components: docstrings, parameters (including Annotated
metadata), and type info. Handles both plain classes and decorated functions
(e.g. @source, @segment, @field_segment).
"""

import ast
import inspect
import logging
from collections.abc import Callable
from dataclasses import dataclass
from types import UnionType
from typing import Annotated, Any, Literal, Union, get_args, get_origin, get_type_hints

logger = logging.getLogger(__name__)

# Distinguishes "attribute absent" from "attribute present but falsy/None", so
# lookups keep the precedence the hasattr chain they replaced had.
_MISSING = object()


@dataclass
class ParamSpec:
    """Parameter metadata for a component: name, type, default, and description.

    Description is taken from Annotated[T, "description"] when present.
    ``required`` is True when the component cannot be used without the
    parameter: it has no default of its own and no decorator supplies one.
    (An empty ``default`` does not say that: it is also what a default of
    ``""`` and a decorator-supplied parameter look like.)
    """

    name: str
    annotation: str = ""
    default: str = ""
    description: str = ""
    required: bool = False
    #: The configuration key the parameter is read from when it is not set
    #: (``ConfiguredBy`` in its annotation); empty when there is none.
    configured_by: str = ""
    #: What applies when that key is not set either, as text; often empty.
    configured_default: str = ""
    #: What the text of a ``str`` parameter is: ``"path"`` or ``"url"``
    #: (``PathStr`` / ``UrlStr`` in its annotation); empty for any other.
    format: str = ""


@dataclass
class ComponentInfo:
    """Extracted documentation and metadata for a registered component."""

    name: str
    chatterlang_name: str
    component_type: str  # "Source", "Segment", or "Field Segment"
    module: str
    base_classes: list[str]
    docstring: str
    parameters: list[ParamSpec]
    original_function: Callable[..., Any] | None = None
    # True when the component takes keyword arguments beyond ``parameters``
    # (a ``**kwargs`` in its signature, which is not itself listed).
    accepts_extra: bool = False


def _format_annotation(annotation: Any) -> str:
    """Render a type annotation for display, e.g. ``bool``, ``Optional[int]``.

    String annotations (from ``from __future__ import annotations``) are
    already readable and are returned unchanged; everything else goes through
    ``inspect.formatannotation`` so a plain class renders as its name rather
    than as ``<class 'bool'>``.
    """
    if isinstance(annotation, str):
        return annotation
    if get_origin(annotation) is Literal:
        return " | ".join(map(repr, get_args(annotation)))
    return inspect.formatannotation(annotation)


def _union_text(union: Any) -> str:
    """``str | None`` for a union, also one of ``Annotated`` members such as
    ``PathStr | None`` (whose format is reported on its own)."""
    names = []
    for member in get_args(union):
        if get_origin(member) is Annotated:
            member = get_args(member)[0]
        names.append("None" if member is type(None) else _format_annotation(member))
    return " | ".join(names)


def _split_annotated_string(annotation: str) -> tuple[str, str] | None:
    """``("T", "desc")`` for the string ``'Annotated[T, "desc"]'``.

    Under ``from __future__ import annotations`` an annotation reaches us as
    source text. Returns None for anything that is not an ``Annotated[...]``
    subscript; the description is the first string in the metadata, or empty.
    """
    try:
        node = ast.parse(annotation.strip(), mode="eval").body
    except SyntaxError:
        return None
    if not isinstance(node, ast.Subscript) or not isinstance(node.slice, ast.Tuple):
        return None
    if ast.unparse(node.value).rsplit(".", 1)[-1] != "Annotated":
        return None
    inner, *metadata = node.slice.elts
    for item in metadata:
        if isinstance(item, ast.Constant) and isinstance(item.value, str):
            return ast.unparse(inner), item.value
    return ast.unparse(inner), ""


def _text_format(annotation: Any) -> str:
    """The name of a ``Format`` marker anywhere in an annotation (``PathStr``,
    ``UrlStr | None``); empty where there is none."""
    from talkpipe.pipe.signature import Format

    for extra in getattr(annotation, "__metadata__", ()):
        if isinstance(extra, Format):
            return extra.name
    for inner in get_args(annotation):
        found = _text_format(inner)
        if found:
            return found
    return ""


def _configured_by(annotation: Any) -> tuple[str, str]:
    """The key and built-in default of a ``ConfiguredBy`` marker in an
    ``Annotated`` annotation; empty strings where there is none."""
    from talkpipe.pipe.signature import ConfiguredBy

    while get_origin(annotation) is Annotated:
        base, *extras = get_args(annotation)
        for extra in extras:
            if isinstance(extra, ConfiguredBy):
                default = "" if extra.default is None else str(extra.default)
                return extra.key, default
        annotation = base
    return "", ""


def _is_variadic(param: inspect.Parameter) -> bool:
    """``*args`` and ``**kwargs`` are not parameters anyone can name."""
    return param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD)


def _annotation_and_description(param: inspect.Parameter) -> tuple[str, str]:
    """Return the display type and description for one parameter.

    For ``Annotated[T, "desc"]`` the type is ``T``'s name (or its ``str()``)
    and the description is the first string in the metadata, also when the
    annotation is a string. Any other annotation is rendered by
    ``_format_annotation`` and has no description; an unannotated parameter
    yields two empty strings.
    """
    if isinstance(param.annotation, str):
        split = _split_annotated_string(param.annotation)
        if split is not None:
            return split
    if param.annotation != param.empty:
        # Check if it's an Annotated type
        if get_origin(param.annotation) is not None:
            # This could be Annotated[Type, metadata]
            origin = get_origin(param.annotation)
            args = get_args(param.annotation)

            # Handle Annotated types from typing_extensions or typing
            if hasattr(origin, "__name__") and "Annotated" in str(origin):
                if args:
                    # First argument is the actual type, formatted nicely
                    type_arg = args[0]
                    # a union has a __name__ ("Union") from Python 3.14 on
                    is_union = get_origin(type_arg) in (Union, UnionType)
                    annotation_str = (
                        _format_annotation(type_arg)
                        if get_origin(type_arg) is Literal
                        else type_arg.__name__
                        if hasattr(type_arg, "__name__") and not is_union
                        else _union_text(type_arg)
                        if is_union
                        else str(type_arg)
                    )
                    # Additional arguments are metadata (descriptions): look
                    # for the first string among them.
                    for metadata in args[1:]:
                        if isinstance(metadata, str):
                            return annotation_str, metadata
                    return annotation_str, ""
            else:
                return _format_annotation(param.annotation), ""
        else:
            return _format_annotation(param.annotation), ""
    return "", ""


def extract_function_info(
    func: Callable[..., Any], data_param: str | None = None
) -> dict[str, Any]:
    """Extract docstring and parameters from a callable via inspect.

    Skips ``self``, ``items``, and ``item``, and ``data_param`` when given:
    the parameter of a decorated function that receives the stream or the
    item, whatever it is called. For Annotated[T, "desc"] types, uses the
    first metadata string as the parameter description. ``*args`` and
    ``**kwargs`` are not listed; ``accepts_extra`` says whether there was a
    ``**kwargs``. Returns empty docstring and parameters list on failure.
    """
    try:
        sig = inspect.signature(func)
        try:
            # evaluated, so markers are found in string annotations too
            hints = get_type_hints(func, include_extras=True)
        except Exception:
            hints = {}
        params = []
        accepts_extra = False
        for param_name, param in sig.parameters.items():
            if param_name in ["self", "items", "item", data_param]:
                continue  # Skip common parameter names
            if _is_variadic(param):
                accepts_extra = accepts_extra or param.kind is param.VAR_KEYWORD
                continue

            annotation_str, description = _annotation_and_description(param)
            configured_by, configured_default = _configured_by(
                hints.get(param_name, param.annotation)
            )

            param_info = ParamSpec(
                name=param_name,
                annotation=annotation_str,
                default=str(param.default) if param.default != param.empty else "",
                description=description,
                required=param.default is param.empty,
                configured_by=configured_by,
                configured_default=configured_default,
                format=_text_format(hints.get(param_name, param.annotation)),
            )
            params.append(param_info)

        return {
            "docstring": inspect.getdoc(func) or "",
            "parameters": params,
            "accepts_extra": accepts_extra,
        }
    except Exception as e:
        logger.warning(f"Failed to extract function info: {e}")
        return {"docstring": "", "parameters": []}


def clean_class_name(class_name: str, component_type: str) -> str:
    """Strip decorator-added suffixes for display (e.g. FooInput → Foo, BarOperation → Bar)."""
    if component_type == "Source" and class_name.endswith("Input"):
        return class_name[:-5]  # Remove 'Input'
    if component_type in ["Segment", "Field Segment"]:
        if class_name.endswith("Operation"):
            return class_name[:-9]  # Remove 'Operation'
        if class_name.endswith("FieldSegment"):
            return class_name[:-12]  # Remove 'FieldSegment'
    return class_name


def extract_component_info(
    chatterlang_name: str, cls: type, component_type: str
) -> ComponentInfo | None:
    """Extract docstring, parameters, and metadata from a registered component.

    For decorated functions (e.g. @source, @segment), uses the original
    function's signature and docstring. For field segments, injects synthetic
    ``field`` and ``set_as`` parameters when missing.

    Args:
        chatterlang_name: Name used in ChatterLang (e.g. in scripts).
        cls: The registered class or decorated callable.
        component_type: One of "Source", "Segment", "Field Segment".

    Returns:
        ComponentInfo, or None if extraction fails.
    """
    try:
        # Get basic class info
        raw_name = cls.__name__
        name = clean_class_name(raw_name, component_type)
        docstring = inspect.getdoc(cls) or ""
        base_classes = [
            base.__name__ for base in cls.__bases__ if base.__name__ != "object"
        ]

        # Determine if it's a decorated function or regular class
        is_decorated_function = False
        original_function = None

        # Check for field segment with preserved original function
        if hasattr(cls, "_original_func"):
            is_decorated_function = True
            original_function = cls._original_func
        # Check for other wrapped functions (segment decorators)
        elif hasattr(cls, "_func") or hasattr(cls, "__wrapped__"):
            is_decorated_function = True
            original_function = getattr(cls, "_func", None) or getattr(
                cls, "__wrapped__", None
            )

        # Get module - prefer original function's module for decorated functions
        if (
            is_decorated_function
            and original_function
            and hasattr(original_function, "__module__")
        ):
            module = original_function.__module__
        else:
            module = cls.__module__ if hasattr(cls, "__module__") else "unknown"

        # Extract parameters
        parameters = []
        accepts_extra = False
        if is_decorated_function and original_function:
            # For decorated functions, use the original function signature
            func_info = extract_function_info(
                original_function, getattr(cls, "_data_param", None)
            )
            parameters = func_info["parameters"]
            accepts_extra = func_info.get("accepts_extra", False)
            # A value given to the decorator (``@source(n=1)``) stands in
            # for a default the function itself does not have.
            decorator_kwargs = getattr(cls, "_decorator_kwargs", {})
            for spec in parameters:
                if spec.name in decorator_kwargs:
                    spec.required = False
                    if not spec.default:
                        spec.default = str(decorator_kwargs[spec.name])
            # Use function docstring if class docstring is generic
            if not docstring or "Abstract base class" in docstring:
                func_docstring = func_info["docstring"]
                if func_docstring:
                    docstring = func_docstring
        else:
            # For regular classes, use __init__ method
            init_method = getattr(cls, "__init__", None)
            if init_method is not None:
                init_info = extract_function_info(init_method)
                parameters = init_info["parameters"]
                accepts_extra = (
                    init_info.get("accepts_extra", False)
                    and init_method is not object.__init__
                )

        # For field segments, try additional docstring extraction
        if component_type == "Field Segment":
            if hasattr(cls, "_original_func"):
                original_docstring = inspect.getdoc(cls._original_func)
                if original_docstring:
                    docstring = original_docstring
            elif (
                hasattr(cls, "__doc__")
                and cls.__doc__
                and "Abstract base class" not in cls.__doc__
            ):
                docstring = cls.__doc__
            elif "Abstract base class" in docstring:
                docstring = f"Field segment '{chatterlang_name}' - processes individual fields from input items.\n\nNote: Original function documentation is not available."

            # Ensure synthetic parameters 'field' and 'set_as' are documented
            existing_param_names = {p.name for p in parameters}
            if "field" not in existing_param_names:
                parameters.insert(
                    0,
                    ParamSpec(
                        name="field",
                        annotation="str | None",
                        default="None",
                        description="The field to extract. If none, use full item.",
                    ),
                )
            if "set_as" not in existing_param_names:
                parameters.append(
                    ParamSpec(
                        name="set_as",
                        annotation="str | None",
                        default="None",
                        description="The field to set/append the result as.",
                    )
                )

        return ComponentInfo(
            name=name,
            chatterlang_name=chatterlang_name,
            component_type=component_type,
            module=module,
            base_classes=base_classes,
            docstring=docstring,
            parameters=parameters,
            original_function=original_function,
            accepts_extra=accepts_extra,
        )

    except Exception as e:
        logger.warning(f"Failed to extract info for component {chatterlang_name}: {e}")
        return None


def detect_component_type(cls: type, registry_type: str) -> str:
    """Refine registry type to "Source", "Segment", or "Field Segment".

    Field segments are detected by class name or module containing
    ``field_segment``.
    """
    if registry_type == "Source":
        return "Source"
    if registry_type == "Segment":
        # Check if it's a field segment
        if "FieldSegment" in cls.__name__ or "field_segment" in str(cls.__module__):
            return "Field Segment"
        return "Segment"
    return registry_type


def extract_parameters_dict(cls: type) -> dict[str, str]:
    """Extract parameters as name → formatted string for display.

    Each value is ``"name: type = default  # description"`` (or subsets).
    Used by the ChatterLang reference browser. Adds synthetic ``field`` and
    ``set_as`` for field segments.
    """
    parameters = {}

    # a value given to the decorator (``@segment(n=2)``) is the default of a
    # parameter the function itself gives none
    decorator_kwargs = getattr(cls, "_decorator_kwargs", {})

    def _process_parameter(param_name: str, param: inspect.Parameter) -> str:
        """Format a single parameter as 'name: type = default  # description'."""
        param_str = param_name
        annotation_str, description = _annotation_and_description(param)

        if annotation_str:
            param_str += f": {annotation_str}"
        if param.default != param.empty:
            param_str += f" = {param.default}"
        elif param_name in decorator_kwargs:
            param_str += f" = {decorator_kwargs[param_name]}"
        if description:
            param_str += f"  # {description}"

        return param_str

    try:
        # A field segment or decorated function keeps its original callable under
        # one of these names; the first present wins.
        original_func: Any = _MISSING
        for attr_name in ("_original_func", "_func", "__wrapped__"):
            if hasattr(cls, attr_name):
                original_func = getattr(cls, attr_name)
                break

        if original_func is not _MISSING:
            data_param = getattr(cls, "_data_param", None)
            sig = inspect.signature(original_func)
            for param_name, param in sig.parameters.items():
                if param_name in ["self", "items", "item", data_param]:
                    continue
                if _is_variadic(param):
                    continue
                parameters[param_name] = _process_parameter(param_name, param)
        else:
            # For regular classes, use __init__ method
            init_method = getattr(cls, "__init__", None)
            if init_method is not None:
                sig = inspect.signature(init_method)
                for param_name, param in sig.parameters.items():
                    if param_name == "self" or _is_variadic(param):
                        continue
                    parameters[param_name] = _process_parameter(param_name, param)

        # If this appears to be a FieldSegment, add synthetic 'field' and 'set_as' parameters
        try:
            from talkpipe.pipe.core import AbstractFieldSegment

            is_field_seg = issubclass(cls, AbstractFieldSegment)
        except Exception:
            # Fallback detection by class name
            is_field_seg = "FieldSegment" in getattr(cls, "__name__", "")

        if is_field_seg:
            if "field" not in parameters:
                parameters["field"] = (
                    "field: str  # The field to extract. If none, use full item."
                )
            if "set_as" not in parameters:
                parameters["set_as"] = (
                    "set_as: str  # The field to set/append the result as."
                )
    except Exception as e:
        logger.warning(f"Failed to extract parameters for class {cls.__name__}: {e}")
        # If parameter extraction fails, just return empty dict

    return parameters
