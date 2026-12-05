from typing import Annotated, Optional, Union

from talkpipe.util.doc_extraction import (
    ParamSpec,
    detect_component_type,
    extract_component_info,
    extract_function_info,
    extract_parameters_dict,
)


class TestParamSpec:
    """Test the ParamSpec dataclass."""

    def test_init_default_values(self):
        """Test ParamSpec with default values."""
        param = ParamSpec(name="test_param")
        assert param.name == "test_param"
        assert param.annotation == ""
        assert param.default == ""

    def test_init_with_values(self):
        """Test ParamSpec with all values provided."""
        param = ParamSpec(
            name="test_param", annotation="str", default='"default_value"'
        )
        assert param.name == "test_param"
        assert param.annotation == "str"
        assert param.default == '"default_value"'


class TestExtractFunctionInfo:
    """Test function information extraction."""

    def test_simple_function(self):
        """Test extracting info from a simple function."""

        def sample_func(param1: str, param2: int = 42):
            """Sample function docstring."""

        result = extract_function_info(sample_func)

        assert result["docstring"] == "Sample function docstring."
        assert len(result["parameters"]) == 2
        assert result["parameters"][0].name == "param1"
        assert result["parameters"][1].name == "param2"
        assert result["parameters"][1].default == "42"
        # Only the parameter with no default is required.
        assert [p.required for p in result["parameters"]] == [True, False]

    def test_annotations_render_by_name(self):
        """Plain classes, Optional and unions are rendered by name, never as
        a raw ``<class '...'>`` repr."""

        def sample_func(
            flag: bool,
            text: str,
            number: int,
            maybe: Optional[int],  # noqa: UP045 - typing.Optional on purpose
            either: Union[int, str],  # noqa: UP007 - typing.Union on purpose
            pipe_union: str | None,
            described: Annotated[bool, "A flag"],
            untyped=1,
        ):
            pass

        params = {p.name: p for p in extract_function_info(sample_func)["parameters"]}

        assert params["flag"].annotation == "bool"
        assert params["text"].annotation == "str"
        assert params["number"].annotation == "int"
        # Python 3.14 renders typing.Optional and typing.Union in the
        # ``X | Y`` form; both spellings are by name.
        assert params["maybe"].annotation in ("Optional[int]", "int | None")
        assert params["either"].annotation in ("Union[int, str]", "int | str")
        assert params["pipe_union"].annotation == "str | None"
        assert params["described"].annotation == "bool"
        assert params["described"].description == "A flag"
        assert params["untyped"].annotation == ""

    def test_string_annotations_pass_through(self):
        """Postponed (string) annotations are already readable and are kept
        as written, unquoted."""

        def sample_func(flag: "bool", maybe: "int | None" = None):
            pass

        params = extract_function_info(sample_func)["parameters"]

        assert [p.annotation for p in params] == ["bool", "int | None"]

    def test_string_annotated_is_split(self):
        """A postponed ``Annotated[T, "desc"]`` gives the type and the
        description, like an evaluated one."""

        def sample_func(name, size=1, bare=False):
            pass

        # What ``from __future__ import annotations`` leaves behind.
        sample_func.__annotations__ = {
            "name": "Annotated[str | None, 'The name']",
            "size": "typing.Annotated[int, Meta(), 'How big']",
            "bare": "Annotated[bool, Meta()]",
        }

        params = extract_function_info(sample_func)["parameters"]

        assert [(p.annotation, p.description) for p in params] == [
            ("str | None", "The name"),
            ("int", "How big"),
            ("bool", ""),
        ]

    def test_variadic_parameters_are_not_listed(self):
        """``*args`` and ``**kwargs`` cannot be named, so they are not
        parameters; ``**kwargs`` is reported as ``accepts_extra``."""

        def open_ended(first: str, *args, **options):
            pass

        def positional_only(first: str, *args):
            pass

        result = extract_function_info(open_ended)
        assert [p.name for p in result["parameters"]] == ["first"]
        assert result["accepts_extra"] is True
        assert extract_function_info(positional_only)["accepts_extra"] is False

    def test_function_with_excluded_params(self):
        """Test that self, items, item parameters are excluded."""

        def sample_func(self, items, param1: str):
            """Sample function docstring."""

        result = extract_function_info(sample_func)

        assert len(result["parameters"]) == 1
        assert result["parameters"][0].name == "param1"


class TestDetectComponentType:
    """Test component type detection."""

    def test_source_type(self):
        """Test source type detection."""
        mock_class = type("MockSource", (), {})
        result = detect_component_type(mock_class, "Source")
        assert result == "Source"

    def test_regular_segment_type(self):
        """Test regular segment type detection."""
        mock_class = type("MockSegment", (), {})
        result = detect_component_type(mock_class, "Segment")
        assert result == "Segment"

    def test_field_segment_type_by_name(self):
        """Test field segment type detection by class name."""
        mock_class = type("MockFieldSegment", (), {})
        result = detect_component_type(mock_class, "Segment")
        assert result == "Field Segment"


class TestExtractComponentInfo:
    """Test comprehensive component information extraction."""

    def test_regular_class(self):
        """Test extracting info from a regular class."""

        class TestClass:
            """Test class docstring."""

            __module__ = "test.module"
            __bases__ = (object,)

            def __init__(self, param1: str = "default"):
                pass

        result = extract_component_info("testClass", TestClass, "Source")

        assert result is not None
        assert result.name == "TestClass"
        assert result.chatterlang_name == "testClass"
        assert result.component_type == "Source"
        assert result.module == "test.module"
        assert result.docstring == "Test class docstring."
        assert len(result.parameters) == 1
        assert result.parameters[0].name == "param1"
        assert result.accepts_extra is False

    def test_class_without_init_lists_no_parameters(self):
        """``object.__init__``'s ``*args, **kwargs`` are not the class's."""

        class Bare:
            pass

        result = extract_component_info("bare", Bare, "Source")

        assert result is not None
        assert result.parameters == []
        assert result.accepts_extra is False

    def test_field_segment_with_original_func(self):
        """Test extracting info from a field segment with preserved original function."""

        def original_func(file_path: str):
            """Original function docstring."""

        class MockFieldSegment:
            """Generic field segment docstring."""

            __module__ = "test.module"
            __bases__ = (object,)
            _original_func = original_func

            def __init__(self):
                pass

        result = extract_component_info("testField", MockFieldSegment, "Field Segment")

        assert result is not None
        assert result.name == "Mock"  # FieldSegment suffix is cleaned off
        assert result.chatterlang_name == "testField"
        assert result.component_type == "Field Segment"
        assert result.docstring == "Original function docstring."
        # Field segments should include synthetic 'field' and 'set_as' parameters
        assert len(result.parameters) == 3
        assert [p.name for p in result.parameters] == ["field", "file_path", "set_as"]
        # The wrapper supplies field and set_as; only the function's own
        # parameter without a default is required.
        assert [p.required for p in result.parameters] == [False, True, False]

    def test_decorator_supplied_value_is_not_required(self):
        """A value given to the decorator stands in for a missing default."""

        def original_func(count: int, label: str):
            pass

        class MockSource:
            __bases__ = (object,)
            _original_func = original_func
            _decorator_kwargs = {"count": 3}  # noqa: RUF012 - mimics the decorator

        result = extract_component_info("mock", MockSource, "Source")

        assert result is not None
        assert {p.name: p.required for p in result.parameters} == {
            "count": False,
            "label": True,
        }
        # ... and is shown as the default, as the reference browser lists it
        assert {p.name: p.default for p in result.parameters} == {
            "count": "3",
            "label": "",
        }
        assert extract_parameters_dict(MockSource)["count"] == "count: int = 3"


class TestExtractParametersDict:
    """Test parameter extraction as dictionary."""

    def test_regular_class_parameters(self):
        """Test parameter extraction from regular class."""

        class TestClass:
            def __init__(self, param1: str, param2: int = 42):
                pass

        result = extract_parameters_dict(TestClass)

        assert "param1" in result
        assert "param2" in result
        assert result["param1"] == "param1: str"
        assert result["param2"] == "param2: int = 42"

    def test_field_segment_parameters(self):
        """Test parameter extraction from field segment with original function."""

        def original_func(file_path: str, recursive: bool = True):
            pass

        class MockFieldSegment:
            _original_func = original_func

        result = extract_parameters_dict(MockFieldSegment)

        assert "file_path" in result
        assert "recursive" in result
        assert result["file_path"] == "file_path: str"
        assert result["recursive"] == "recursive: bool = True"
