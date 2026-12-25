import inspect
import logging
import re
import textwrap
from collections.abc import Callable, Iterable
from types import MappingProxyType
from typing import Any

import numpy as np

from talkpipe.util.config import parse_key_value_str

# Type aliases
VectorLike = list[float] | np.ndarray
Document = dict[str, str]
DocID = str

logger = logging.getLogger(__name__)

# Built-ins a compiled lambda expression may use. Module level so the table is
# built once at import rather than on every compileLambda call.
_SAFE_BUILTINS = MappingProxyType(
    {
        "abs": abs,
        "all": all,
        "any": any,
        "bool": bool,
        "dict": dict,
        "enumerate": enumerate,
        "filter": filter,
        "float": float,
        "frozenset": frozenset,
        "int": int,
        "isinstance": isinstance,
        "issubclass": issubclass,
        "len": len,
        "list": list,
        "map": map,
        "max": max,
        "min": min,
        "ord": ord,
        "pow": pow,
        "range": range,
        "repr": repr,
        "reversed": reversed,
        "round": round,
        "set": set,
        "slice": slice,
        "sorted": sorted,
        "str": str,
        "sum": sum,
        "tuple": tuple,
        "zip": zip,
    }
)


# Substrings compileLambda refuses anywhere in an expression's lower-cased
# text, and the two more it refuses as attribute access. Module level so the
# documentation below is generated from the lists the check uses.
_PROHIBITED_PATTERNS = (
    "__import__",
    "import",
    "exec",
    "eval",
    "compile",
    "open",
    "file",
    "input",
    "raw_input",
    "reload",
    "vars",
    "locals",
    "globals",
    "dir",
    "hasattr",
    "getattr",
    "setattr",
    "delattr",
    "classmethod",
    "staticmethod",
    "super",
    "property",
    "__",
    ".mro",
    ".subclasses",
)
_PROHIBITED_ATTRIBUTE_PATTERNS = ("getitem", "setitem")


def _wrapped_list(names: Iterable[str]) -> str:
    return textwrap.fill(
        ", ".join(names), width=76, initial_indent="    ", subsequent_indent="    "
    )


#: What a compiled expression can and cannot use, as plain text. Appended to
#: the docstrings of the segments that take an expression (lambda,
#: lambdaFilter), and generated from the tables above so it cannot drift from
#: what compileLambda does.
LAMBDA_EXPRESSION_HELP = f"""\
What an expression can use:

- item, the value being evaluated. When it is a dictionary, its keys are
  variables too (except a key that starts with "_" or is one of the refused
  words below).
- These built-in functions, and no others:
{_wrapped_list(_SAFE_BUILTINS)}
- Whatever the values themselves offer: methods, attributes and indexing,
  such as item.lower(), item.size or item["name"].
- Literals, operators, conditional expressions (a if c else b),
  comprehensions and generator expressions.

What it cannot use:

- Modules. Nothing can be imported, and os, re, pathlib, math, json and the
  rest are not defined. An expression therefore cannot touch the file
  system: a path is only a string to it. Use a segment instead, e.g.
  fileInfo for a file's size and modification time, readFile for its text.
- Any other built-in (print, type, chr, format, next, iter, ...).
- Statements: it is one expression, so no assignment, no def, no for or if
  blocks.
- Any of these pieces of text. An expression that contains one is refused
  when the script is compiled, in any letter case and wherever it appears,
  even inside a longer name or a quoted string:
{_wrapped_list(_PROHIBITED_PATTERNS + _PROHIBITED_ATTRIBUTE_PATTERNS)}
  So "filename", "profile", "directory", "reopened" and "input_tokens" are
  all refused, as a variable and as a dictionary key alike. To work on such
  a field, name it in the field parameter and use item:
  field="filename", expression="item.upper()".

To test a string against several endings (or beginnings), give endswith (or
startswith) a tuple:
    item.endswith((".txt", ".md", ".rst"))"""


def get_all_attributes(
    obj: Any,
    skip_packages: tuple[str, ...] = ("pydantic",),
    visited: set[int] | None = None,
    depth: int = 0,
    max_depth: int = 10,
) -> list[Any] | str:
    """
    Recursively get all non-hidden attributes of an object, including dictionary keys
    and list lengths.

    Args:
        obj: The object to inspect
        skip_packages: Tuple of package names whose attributes should be skipped
        visited: Set of already visited objects to prevent infinite recursion
        depth: Current recursion depth
        max_depth: Maximum recursion depth to prevent stack overflow

    Returns:
        List of attribute names and their nested attributes
    """
    # Handle dictionary type specially to show keys and inspect values
    if isinstance(obj, dict):
        result: list[Any] = []
        for key, value in obj.items():
            if isinstance(value, dict):
                nested = get_all_attributes(
                    value, skip_packages, visited, depth + 1, max_depth
                )
                result.append({key: nested})
            elif isinstance(value, list):
                result.append({key: f"list of {len(value)}"})
            elif isinstance(
                value, (str, int, float, bool, type(None), set, tuple, bytes, bytearray)
            ):
                result.append(key)
            else:
                nested = get_all_attributes(
                    value, skip_packages, visited, depth + 1, max_depth
                )
                if nested:
                    result.append({key: nested})
                else:
                    result.append(key)
        return result

    # Handle list type specially to show length
    if isinstance(obj, list):
        return f"list of {len(obj)}"

    # Skip introspection for other basic types
    if isinstance(
        obj, (str, int, float, bool, type(None), set, tuple, bytes, bytearray)
    ):
        return []

    if visited is None:
        visited = set()

    # Skip if we've seen this object before or reached max depth
    if depth > max_depth or id(obj) in visited:
        return []

    # Add current object to visited set
    visited.add(id(obj))

    # Get all attributes that don't start with '_'
    attributes: list[Any] = []

    for attr_name in dir(obj):
        if not attr_name.startswith("_"):
            try:
                attr_value = getattr(obj, attr_name)

                # Check if attribute comes from a skipped package
                should_skip = False

                # Get the module of the attribute if it's a method or property
                if inspect.ismethod(attr_value) or isinstance(attr_value, property):
                    if hasattr(attr_value, "__qualname__"):
                        module = inspect.getmodule(attr_value)
                        if module:
                            module_name = module.__name__.split(".")[0]
                            should_skip = module_name in skip_packages

                # For class attributes, check the class's module
                elif hasattr(obj, "__class__"):
                    class_attr = getattr(obj.__class__, attr_name, None)
                    if class_attr is not None:
                        module = inspect.getmodule(class_attr)
                        if module:
                            module_name = module.__name__.split(".")[0]
                            should_skip = module_name in skip_packages

                if not should_skip:
                    # If it's a dictionary, include its keys and inspect values
                    if isinstance(attr_value, dict):
                        nested = get_all_attributes(
                            attr_value, skip_packages, visited, depth + 1, max_depth
                        )
                        attributes.append({attr_name: nested})
                    # If it's a list, include its length
                    elif isinstance(attr_value, list):
                        attributes.append({attr_name: f"list of {len(attr_value)}"})
                    # For other basic types, just add the attribute name
                    elif isinstance(
                        attr_value,
                        (
                            str,
                            int,
                            float,
                            bool,
                            type(None),
                            set,
                            tuple,
                            bytes,
                            bytearray,
                        ),
                    ):
                        attributes.append(attr_name)
                    # For complex types, recurse
                    else:
                        nested_attrs = get_all_attributes(
                            attr_value, skip_packages, visited, depth + 1, max_depth
                        )
                        if nested_attrs:
                            attributes.append({attr_name: nested_attrs})
                        else:
                            attributes.append(attr_name)

            except Exception as e:
                # Log error when skipping attributes that can't be accessed
                logger.warning(
                    f"Failed to access attribute '{attr_name}' on object {type(obj).__name__}: {e}"
                )
                continue

    return attributes


def extract_property(
    data: Any, prop_list: str, fail_on_missing: bool = False, default: Any = None
) -> Any:
    """Extract a property from a nested data structure using dot notation.

    Args:
        data (Any): The data structure to extract the property from
        prop_list (str): The property to extract, using dot notation for nested properties.
            The special character '_' can be used as a passthrough in dotted paths.
            For example, "X._" is equivalent to "X", and "X._.1" is equivalent to "X.1".
        fail_on_missing (bool): If True, raise an exception if the property is not found
            If False, return None if the property is not found
    """
    if prop_list == "_":
        return data
    of_interest = data
    for prop_name in prop_list.split("."):
        # Treat '_' as a passthrough/no-op in dotted paths
        if prop_name == "_":
            continue
        # A dictionary's own key comes first: a field named like a dict method
        # (items, keys, values, clear, ...) is the field, not the method.
        if isinstance(of_interest, dict) and prop_name in of_interest:
            of_interest = of_interest[prop_name]
        elif hasattr(of_interest, prop_name):
            prop_actual = getattr(of_interest, prop_name)
            of_interest = prop_actual() if callable(prop_actual) else prop_actual
        elif (
            isinstance(of_interest, (list, tuple))
            and prop_name.isdigit()
            and 0 <= int(prop_name) < len(of_interest)
        ):
            of_interest = of_interest[int(prop_name)]
        else:
            if fail_on_missing:
                raise AttributeError(
                    _property_not_found(prop_list, prop_name, of_interest)
                )
            return default
    return of_interest


#: How many available keys or fields a "not found" message lists.
_MAX_NAMES_SHOWN = 20


def _property_not_found(prop_list: str, prop_name: str, container: Any) -> str:
    """The message for a property that ``container`` does not have.

    Names the container's type and, where it can, what is there instead: a
    dictionary's keys, a model's fields, or a list's index range.
    """
    where = f" (from '{prop_list}')" if prop_list != prop_name else ""
    message = (
        f"Property '{prop_name}'{where} not found in the input data "
        f"of type '{type(container).__name__}'"
    )
    if isinstance(container, dict):
        names = [str(key) for key in container]
    elif isinstance(getattr(type(container), "model_fields", None), dict):
        names = list(type(container).model_fields)
    elif isinstance(container, (list, tuple)):
        if not container:
            return message + "; it is empty"
        return message + f"; use an index from 0 to {len(container) - 1}"
    else:
        return message
    if not names:
        return message + "; it is empty"
    shown = ", ".join(f"'{name}'" for name in names[:_MAX_NAMES_SHOWN])
    more = len(names) - _MAX_NAMES_SHOWN
    if more > 0:
        shown += f" and {more} more"
    return message + f"; available: {shown}"


def assign_property(data: Any, prop_name: str, value: Any) -> None:
    """Assign a value to a property on a data structure.

    This function provides a unified interface for assigning values to different types
    of objects, similar to how extract_property provides a unified interface for reading.

    Supports:
    - Dictionaries: Uses bracket notation (data[prop_name] = value)
    - Objects (including pydantic models): Uses setattr (setattr(data, prop_name, value))

    Args:
        data (Any): The data structure to assign the property to
        prop_name (str): The property name to assign
        value (Any): The value to assign

    Raises:
        AttributeError: If ``data`` cannot take the property (a ``str``, ``int``
            or other immutable value). The message explains that ``set_as``
            needs a dictionary or object item and how to wrap the value.

    Examples:
        >>> # With a dictionary
        >>> d = {"a": 1}
        >>> assign_property(d, "b", 2)
        >>> d
        {"a": 1, "b": 2}

        >>> # With a pydantic model
        >>> class MyModel(BaseModel):
        ...     a: int
        >>> model = MyModel(a=1)
        >>> assign_property(model, "b", 2)
        >>> model.b
        2
    """
    if isinstance(data, dict):
        # Use bracket notation for dictionaries
        data[prop_name] = value
    else:
        # Use setattr for pydantic models and other objects
        try:
            setattr(data, prop_name, value)
        except AttributeError as e:
            # Keep the exception type so existing handlers still match; only
            # explain why a bare value (e.g. a str from echo) cannot take a field.
            type_name = type(data).__name__
            raise AttributeError(
                f'Cannot store the result under set_as="{prop_name}" on an item '
                f"of type '{type_name}' ({e}). set_as needs a dictionary or "
                "object item. Wrap the value first, e.g. "
                f'| toDict[field_list="_:text"] | <segment>[field="text", '
                f'set_as="{prop_name}"], or remove set_as to emit the result '
                "itself."
            ) from e


def get_type_safely(type_name: str, module: str | None = None) -> Any:
    """Get a type by name, handling module imports."""
    if "." in type_name:
        module, type_name = type_name.rsplit(".", 1)
    try:
        if module:
            imported_module = __import__(module)
            return getattr(imported_module, type_name)
        return getattr(__import__("builtins"), type_name)
    except (ImportError, AttributeError):
        return None


def toDict(
    data: Any, field_list: str = "_", fail_on_missing: bool = True
) -> dict[str, Any]:
    """Convert each item in the input string into a dictionary based on the provided parameter list.

    Args:
        field_list (str): A list of properties to extract from the input data.  The properties are separated by commas.
            Each property can be a path to a nested property.  If the property is "_", the entire data object is used.
        fail_on_missing (bool): If True, the segment will raise an exception if a property is missing from the input data.
            If False, the segment will skip missing properties.
    """
    ans = {}
    parsed_field_list = parse_key_value_str(field_list)
    for source, target in parsed_field_list.items():
        # extract_property already returns `data` unchanged for the "_" path.
        ans[target] = extract_property(data, source, fail_on_missing)
    return ans


def dict_to_text(
    data: dict[str, Any],
    wrap_width: int = 80,
    field_name_separator: str = ": ",
    field_separator: str = "\n",
    item_suffix: str = "",
) -> str:
    """
    Convert a dictionary to a formatted string. Each field is separated by the specified field_separator, and
    each property and value is separated by the specified separator.
    Args:
        data (dict): The input dictionary to format
        wrap_width (int): Width for text wrapping.  No wrapping if wrap_width is less than 1 (default: 80).
        separator (str): Separator between property and value (default: ": ")
        field_separator (str): Separator between different fields (default: "\n")
    Returns:
        str: Formatted string containing all fields
    """
    if not isinstance(data, dict):
        raise TypeError("Input data must be a dictionary")
    output_lines = []
    for key, value in data.items():
        cleaned_value = str(value).strip()
        if wrap_width > 0:
            cleaned_value = textwrap.fill(cleaned_value, width=wrap_width)
        output_lines.append(f"{key}{field_name_separator}{cleaned_value}")
    return field_separator.join(output_lines) + item_suffix


def extract_template_field_names(template: str) -> list[str]:
    """
    Extract field names from a template string.

    The function looks for patterns like "{name}" in the template and returns
    a list of all unique field names found. Handles literal curly braces
    (escaped as "{{" and "}}").

    Args:
        template: A string containing fields in the format "{field_name}"

    Returns:
        A list of field names (without the curly braces)

    Example:
        >>> extract_field_names("Hello, {name}! Today is {day}.")
        ['name', 'day']
        >>> extract_field_names("{{ This has literal braces and {field} }}")
        ['field']
    """
    # Replace escaped braces temporarily
    temp_open = "___OPEN_BRACE___"
    temp_close = "___CLOSE_BRACE___"

    # Replace escaped braces with temporary markers
    temp_template = template.replace("{{", temp_open).replace("}}", temp_close)

    # Use regular expression to find all matches of {field_name}
    pattern = r"\{([^{}]+)\}"
    matches = re.findall(pattern, temp_template)

    # Return unique field names
    return list(set(matches))


def fill_template(template: str, values: dict[str, Any]) -> str:
    """
    Fill a template string with values from a dictionary.

    Replaces each instance of "{field_name}" with the corresponding value
    from the values dictionary. Handles literal curly braces (escaped as
    "{{" and "}}").

    Args:
        template: A string containing fields in the format "{field_name}"
        values: A dictionary mapping field names to their replacement values

    Returns:
        The template string with all fields replaced by their values

    Example:
        >>> fill_template(
        ...     "Hello, {name}! Today is {day}.", {"name": "Alice", "day": "Monday"}
        ... )
        'Hello, Alice! Today is Monday.'
        >>> fill_template(
        ...     "{{ This has literal braces and {field} }}", {"field": "value"}
        ... )
        '{ This has literal braces and value }'
    """
    # First, handle escaped braces by replacing them temporarily
    temp_open = "___OPEN_BRACE___"
    temp_close = "___CLOSE_BRACE___"

    # Replace escaped braces with temporary markers
    result = template.replace("{{", temp_open).replace("}}", temp_close)

    # Replace each field with its value from the dictionary
    for field, value in values.items():
        placeholder = "{" + field + "}"
        result = result.replace(placeholder, str(value))

    # Restore literal braces
    return result.replace(temp_open, "{").replace(temp_close, "}")


def compileLambda(expression: str) -> Callable[[Any], Any]:
    """Compile a Python expression into a callable that takes a single ``item`` parameter.

    The expression is evaluated with ``eval`` against a small allow-list of
    builtins after a substring denylist check that rejects the well-known
    escape patterns (``__``, ``import``, ``getattr``, ``open``, ...). This is a
    guard against accidents in trusted scripts, not a sandbox: attribute access
    on ``item`` is unrestricted, and because the check is a substring match it
    also rejects harmless expressions that merely mention a field such as
    ``filename`` or ``user_id``. See docs/architecture/security.md.

    Args:
        expression: Python expression to compile

    Returns:
        A callable function that takes a single 'item' parameter and returns the evaluated expression result
    """
    # Security check: block dangerous patterns in expressions
    dangerous_patterns = _PROHIBITED_PATTERNS

    expression_lower = expression.lower()
    for pattern in dangerous_patterns:
        if pattern in expression_lower:
            raise ValueError(
                f"Security violation: Expression contains prohibited pattern '{pattern}'. "
                "The text is refused wherever it appears, even inside a longer "
                "name or a quoted string. To work on a field whose name "
                "contains it, lambda and lambdaFilter take the field's name in "
                'their field parameter: field="filename", expression="item.upper()".'
            )

    # Additional security: check for attribute access to dangerous methods
    if ".__" in expression or any(
        pattern in expression_lower for pattern in _PROHIBITED_ATTRIBUTE_PATTERNS
    ):
        raise ValueError(
            "Security violation: Expression contains prohibited attribute access patterns"
        )

    # Pre-compile the expression for efficiency
    try:
        compiled_code = compile(expression, "<string>", "eval")
        logger.debug(f"Successfully pre-compiled expression: {expression}")
    except SyntaxError as e:
        error_msg = f"Invalid expression syntax: {e}"
        logger.error(error_msg)
        raise ValueError(error_msg) from e

    def lambda_function(item: Any) -> Any:
        """Evaluate the pre-compiled expression on a single item."""
        # Create a completely restricted environment with no access to dangerous
        # globals. ``item`` and the dictionary keys go into the globals, not the
        # locals: a comprehension, generator expression or nested lambda has its
        # own scope and sees only globals. They are added after the safe
        # builtins, so a key named e.g. ``len`` still shadows the builtin.
        restricted_globals: dict[str, Any] = {
            "__builtins__": {},
            **_SAFE_BUILTINS,
            "item": item,
        }

        # If item is a dictionary, add its keys as variables for convenience
        if isinstance(item, dict):
            # Filter dictionary keys to prevent injection of dangerous names
            safe_keys = {
                k: v
                for k, v in item.items()
                if isinstance(k, str)
                and not k.startswith("_")
                and k not in dangerous_patterns
            }
            restricted_globals.update(safe_keys)

        # Evaluate the expression in a heavily restricted environment
        # Note: eval() is used intentionally here with extensive security controls:
        # - Restricted globals (no dangerous builtins)
        # - Input validation (blocks dangerous patterns)
        # - Compiled code with syntax checking
        # - Exception handling for safety
        # ast.literal_eval() cannot be used as this evaluates dynamic expressions, not just literals
        try:
            return eval(compiled_code, restricted_globals)  # nosec B307
        except Exception as e:
            error_msg = (
                f"Error evaluating expression '{expression}' on item {item}: {e}"
            )
            if isinstance(e, (NameError, KeyError)) and isinstance(item, dict):
                name = e.name if isinstance(e, NameError) else (e.args or ("",))[0]
                # a KeyError may be about a dictionary inside the item
                if isinstance(e, NameError) or name not in item:
                    fields = ", ".join(map(str, item))
                    error_msg = (
                        f"There is no field '{name}', which the expression "
                        f"'{expression}' uses. The fields are: {fields}."
                    )
            raise RuntimeError(error_msg) from e

    return lambda_function
