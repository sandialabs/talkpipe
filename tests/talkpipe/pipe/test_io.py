import csv
import json
import os
import pickle
from unittest.mock import Mock, patch

import pytest

from talkpipe.chatterlang import compiler
from talkpipe.pipe import io
from talkpipe.pipe.core import segment
from talkpipe.util import config


def test_echo_operation():
    f = compiler.compile('INPUT FROM echo[data="howdy|do", delimiter="|"]').as_function(
        single_in=True, single_out=False
    )
    ans = f(None)
    assert ans == ["howdy", "do"]

    f = compiler.compile('INPUT FROM echo[data="howdy,do"]').as_function(
        single_in=True, single_out=False
    )
    ans = f(None)
    assert ans == ["howdy", "do"]

    f = io.echo(data="howdy|do", delimiter="|")
    ans = list(f())
    assert ans == ["howdy", "do"]


def test_echo_with_n_parameter():
    """Test echo source with n parameter to repeat output."""
    # Test repeating multiple items with default delimiter
    f = compiler.compile('INPUT FROM echo[data="a,b", n=2]').as_function(
        single_in=True, single_out=False
    )
    ans = f(None)
    assert ans == ["a", "b", "a", "b"]

    # Test repeating multiple items with custom delimiter
    f = compiler.compile(
        'INPUT FROM echo[data="x|y|z", delimiter="|", n=2]'
    ).as_function(single_in=True, single_out=False)
    ans = f(None)
    assert ans == ["x", "y", "z", "x", "y", "z"]

    # Test default n=1 behavior (unchanged)
    f = io.echo(data="test")
    ans = list(f())
    assert ans == ["test"]

    # Test direct call with n parameter
    f = io.echo(data="a,b", n=3)
    ans = list(f())
    assert ans == ["a", "b", "a", "b", "a", "b"]

    # Test repeating single item (no delimiter) using direct call
    f = io.echo(data="hello", delimiter=None, n=3)
    ans = list(f())
    assert ans == ["hello", "hello", "hello"]


def test_readJSONL(tmpdir):
    data = [
        {"name": "Alice", "age": 30},
        {"name": "Bob", "age": 25},
        {"name": "Charlie", "age": 35},
    ]

    temp_file_path = tmpdir.join("test.jsonl")
    with open(temp_file_path, "w") as temp_file:
        for entry in data:
            temp_file.write(json.dumps(entry) + "\n")

    f = io.readJsonl()
    ans = list(f([temp_file_path]))
    assert ans == data

    f = io.readJsonl(field="person_info_file")
    ans = list(f([{"person_info_file": str(temp_file_path)}]))
    assert ans == data

    f = io.readJsonl(field="person_info_file", set_as="person_info")
    ans = list(f([{"person_info_file": str(temp_file_path)}]))
    assert all(
        ans[i]["person_info"] == data[i]
        and ans[i]["person_info_file"] == str(temp_file_path)
        for i in range(len(data))
    )


def test_dumpsJsonl():
    data = [
        {"name": "Alice", "age": 30},
        {"name": "Bob", "age": 25},
        {"name": "Charlie", "age": 35},
    ]

    f = io.dumpsJsonl()
    ans = list(f(data))
    assert ans == [json.dumps(entry) for entry in data]


def test_print(capsys):
    f = io.Print()
    ans = list(f(["howdy", "do"]))
    assert ans == ["howdy", "do"]
    captured = capsys.readouterr()
    assert captured.out == "howdy\ndo\n"

    f = io.Print(field_list="age")
    ans = list(f([{"name": "Alice", "age": 30}, {"name": "Bob", "age": 25}]))
    assert ans == [{"name": "Alice", "age": 30}, {"name": "Bob", "age": 25}]
    captured = capsys.readouterr()
    assert captured.out == "{'age': 30}\n{'age': 25}\n"


def test_log(capsys, tmpdir):

    config.configure_logger("test.log:INFO")
    f = io.Log(level="DEBUG", log_name="test.log")
    ans = list(f(["howdy", "do"]))
    assert ans == ["howdy", "do"]
    captured = capsys.readouterr()
    assert "howdy" not in captured.out
    assert "do" not in captured.out

    config.configure_logger("test.log:DEBUG")
    f = io.Log(level="DEBUG", log_name="test.log")
    ans = list(f(["howdy", "do"]))
    assert ans == ["howdy", "do"]
    captured = capsys.readouterr()
    assert "howdy" in captured.err
    assert "do" in captured.err

    config.configure_logger(
        "test.log:DEBUG",
        logger_files=f"test.log:{os.path.join(str(tmpdir), 'test.log')}",
    )
    f = io.Log(level="DEBUG", log_name="test.log")
    ans = list(f(["howdy", "do"]))
    assert ans == ["howdy", "do"]
    captured = capsys.readouterr()
    assert "howdy" in captured.err
    assert "do" in captured.err
    with open(os.path.join(str(tmpdir), "test.log")) as f:
        assert "howdy" in f.readline()
        assert "do" in f.readline()


def test_writePickle_basic_functionality(tmpdir):
    """Test basic writePickle functionality - writes all items and yields them."""
    data = [
        {"name": "Alice", "age": 30},
        {"name": "Bob", "age": 25},
        {"name": "Charlie", "age": 35},
    ]

    temp_file_path = tmpdir.join("test_basic.pickle")
    f = io.writePickle(fname=str(temp_file_path))

    # Test that all items are yielded
    result = list(f(data))
    assert result == data

    # Test that all items were written to pickle file
    with open(str(temp_file_path), "rb") as file:
        loaded_items = []
        try:
            while True:
                loaded_items.append(pickle.load(file))
        except EOFError:
            pass
    assert loaded_items == data


def test_writePickle_first_only_true(tmpdir):
    """Test writePickle with first_only=True - only writes first item but yields all."""
    data = [
        {"name": "Alice", "age": 30},
        {"name": "Bob", "age": 25},
        {"name": "Charlie", "age": 35},
    ]

    temp_file_path = tmpdir.join("test_first_only.pickle")
    f = io.writePickle(fname=str(temp_file_path), first_only=True)

    # Test that all items are still yielded
    result = list(f(data))
    assert result == data

    # Test that only first item was written to pickle file
    with open(str(temp_file_path), "rb") as file:
        first_item = pickle.load(file)
        assert first_item == data[0]

        # Verify no more items in file
        try:
            pickle.load(file)
            raise AssertionError("Expected only one item in pickle file")
        except EOFError:
            pass  # Expected behavior


def test_writePickle_empty_data(tmpdir):
    """Test writePickle with empty input data."""
    temp_file_path = tmpdir.join("test_empty.pickle")
    f = io.writePickle(fname=str(temp_file_path))

    result = list(f([]))
    assert result == []

    # File should exist but be empty
    assert os.path.exists(str(temp_file_path))
    with open(str(temp_file_path), "rb") as file:
        try:
            pickle.load(file)
            raise AssertionError("Expected empty pickle file")
        except EOFError:
            pass  # Expected behavior


def test_writePickle_compiler_integration(tmpdir):
    """Test writePickle integration with compiler system."""
    data = [{"name": "Alice", "age": 30}, {"name": "Bob", "age": 25}]

    temp_file_path = tmpdir.join("test_compiler.pickle")

    # Test compilation and execution
    pipeline = compiler.compile(f'| writePickle[fname="{temp_file_path!s}"]')
    f = pipeline.as_function(single_in=False, single_out=False)
    result = f(data)
    assert result == data

    # Verify pickle file contents
    with open(str(temp_file_path), "rb") as file:
        loaded_items = []
        try:
            while True:
                loaded_items.append(pickle.load(file))
        except EOFError:
            pass
    assert loaded_items == data


def test_writePickle_different_data_types(tmpdir):
    """Test writePickle with various data types."""
    data = [42, "string_data", [1, 2, 3], {"nested": {"dict": True}}, None]

    temp_file_path = tmpdir.join("test_types.pickle")
    f = io.writePickle(fname=str(temp_file_path))

    result = list(f(data))
    assert result == data

    # Verify all types were pickled correctly
    with open(str(temp_file_path), "rb") as file:
        loaded_items = []
        try:
            while True:
                loaded_items.append(pickle.load(file))
        except EOFError:
            pass
    assert loaded_items == data


def test_writeString_basic_functionality(tmpdir):
    """Test basic writeString functionality - writes all items and yields them."""
    data = ["Alice", "Bob", "Charlie"]

    temp_file_path = tmpdir.join("test_basic.txt")
    f = io.writeString(fname=str(temp_file_path))

    # Test that all items are yielded
    result = list(f(data))
    assert result == data

    # Test that all items were written to file with newlines
    with open(str(temp_file_path)) as file:
        content = file.read()
    assert content == "Alice\nBob\nCharlie\n"


def test_writeString_first_only_true(tmpdir):
    """Test writeString with first_only=True - only writes first item but yields all."""
    data = ["Alice", "Bob", "Charlie"]

    temp_file_path = tmpdir.join("test_first_only.txt")
    f = io.writeString(fname=str(temp_file_path), first_only=True)

    # Test that all items are still yielded
    result = list(f(data))
    assert result == data

    # Test that only first item was written to file
    with open(str(temp_file_path)) as file:
        content = file.read()
    assert content == "Alice\n"


def test_writeString_no_newline(tmpdir):
    """Test writeString with new_line=False."""
    data = ["Alice", "Bob", "Charlie"]

    temp_file_path = tmpdir.join("test_no_newline.txt")
    f = io.writeString(fname=str(temp_file_path), new_line=False)

    # Test that all items are yielded
    result = list(f(data))
    assert result == data

    # Test that items were written without newlines
    with open(str(temp_file_path)) as file:
        content = file.read()
    assert content == "AliceBobCharlie"


def test_writeString_first_only_no_newline(tmpdir):
    """Test writeString with first_only=True and new_line=False."""
    data = ["Alice", "Bob", "Charlie"]

    temp_file_path = tmpdir.join("test_first_no_newline.txt")
    f = io.writeString(fname=str(temp_file_path), first_only=True, new_line=False)

    # Test that all items are still yielded
    result = list(f(data))
    assert result == data

    # Test that only first item was written without newline
    with open(str(temp_file_path)) as file:
        content = file.read()
    assert content == "Alice"


def test_writeString_empty_data(tmpdir):
    """Test writeString with empty input data."""
    temp_file_path = tmpdir.join("test_empty.txt")
    f = io.writeString(fname=str(temp_file_path))

    result = list(f([]))
    assert result == []

    # File should exist but be empty
    assert os.path.exists(str(temp_file_path))
    with open(str(temp_file_path)) as file:
        content = file.read()
    assert content == ""


def test_writeString_different_data_types(tmpdir):
    """Test writeString with various data types."""
    data = [42, 3.14, True, None, [1, 2, 3], {"name": "Alice"}]

    temp_file_path = tmpdir.join("test_types.txt")
    f = io.writeString(fname=str(temp_file_path))

    result = list(f(data))
    assert result == data

    # Verify all types were converted to strings correctly
    with open(str(temp_file_path)) as file:
        content = file.read()
    expected = "42\n3.14\nTrue\nNone\n[1, 2, 3]\n{'name': 'Alice'}\n"
    assert content == expected


def test_writeString_compiler_integration(tmpdir):
    """Test writeString integration with compiler system."""
    data = ["Alice", "Bob"]

    temp_file_path = tmpdir.join("test_compiler.txt")

    # Test compilation and execution
    pipeline = compiler.compile(f'| writeString[fname="{temp_file_path!s}"]')
    f = pipeline.as_function(single_in=False, single_out=False)
    result = f(data)
    assert result == data

    # Verify file contents
    with open(str(temp_file_path)) as file:
        content = file.read()
    assert content == "Alice\nBob\n"


def test_writeString_single_item(tmpdir):
    """Test writeString with single item."""
    data = ["single_item"]

    temp_file_path = tmpdir.join("test_single.txt")
    f = io.writeString(fname=str(temp_file_path))

    result = list(f(data))
    assert result == data

    with open(str(temp_file_path)) as file:
        content = file.read()
    assert content == "single_item\n"


def test_writeString_upstream_failure_preserves_existing_file(tmpdir):
    """A failure upstream of writeString must not truncate a pre-existing file.

    Regression test: writeString used to open (and truncate) its output file
    before pulling the first item, so a pipeline that failed upstream (e.g. an
    unreachable LLM in Tutorial 1's Step 1) destroyed the existing file.
    """
    temp_file_path = tmpdir.join("precious.txt")
    temp_file_path.write("do not clobber\n")

    def failing_source():
        raise RuntimeError("upstream failure before the first item")
        yield  # makes this a generator

    f = io.writeString(fname=str(temp_file_path))
    try:
        list(f(failing_source()))
        raise AssertionError("Expected the upstream RuntimeError to propagate")
    except RuntimeError:
        pass

    assert temp_file_path.read() == "do not clobber\n"


def test_writePickle_upstream_failure_preserves_existing_file(tmpdir):
    """A failure upstream of writePickle must not truncate a pre-existing file."""
    temp_file_path = tmpdir.join("precious.pickle")
    with open(str(temp_file_path), "wb") as file:
        pickle.dump({"keep": "me"}, file)

    def failing_source():
        raise RuntimeError("upstream failure before the first item")
        yield  # makes this a generator

    f = io.writePickle(fname=str(temp_file_path))
    try:
        list(f(failing_source()))
        raise AssertionError("Expected the upstream RuntimeError to propagate")
    except RuntimeError:
        pass

    with open(str(temp_file_path), "rb") as file:
        assert pickle.load(file) == {"keep": "me"}


AWKWARD_ROWS = [
    {"path": "/data/a, b.txt", "note": 'say "hi"', "size": 10},
    {"path": "/data/c.txt", "note": "line one\nline two", "size": 20},
]


def test_writeCsv_quotes_commas_quotes_and_newlines(tmp_path):
    out = tmp_path / "out.csv"
    items = list(io.writeCsv(fname=str(out))(iter(AWKWARD_ROWS)))

    assert items == AWKWARD_ROWS  # passthrough, unchanged
    with open(out, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    assert rows == [
        ["path", "note", "size"],
        ["/data/a, b.txt", 'say "hi"', "10"],
        ["/data/c.txt", "line one\nline two", "20"],
    ]


def test_writeCsv_round_trip_through_readcsv(tmp_path):
    out = tmp_path / "out.csv"
    script = f'| writeCsv[fname="{out}", fields="path,note"]'
    written = compiler.compile(script).as_function(single_in=False, single_out=False)(
        AWKWARD_ROWS
    )
    assert written == AWKWARD_ROWS

    read = compiler.compile("| readcsv").as_function(single_in=True, single_out=False)(
        str(out)
    )
    assert [(r.path, r.note) for r in read] == [
        (row["path"], row["note"]) for row in AWKWARD_ROWS
    ]


def test_writeCsv_fields_list_order_and_dotted_paths(tmp_path):
    out = tmp_path / "out.csv"
    items = [{"name": "Ann", "address": {"city": "Paris"}, "extra": 1}]
    list(io.writeCsv(fname=str(out), fields=["address.city", "name"])(iter(items)))

    assert out.read_text(encoding="utf-8").splitlines() == [
        "address.city,name",
        "Paris,Ann",
    ]


def test_writeCsv_reads_objects_and_pydantic_models(tmp_path):
    class Plain:
        def __init__(self, name, size):
            self.name = name
            self.size = size

    out = tmp_path / "plain.csv"
    list(io.writeCsv(fname=str(out))(iter([Plain("a", 1), Plain("b", 2)])))
    assert out.read_text(encoding="utf-8").splitlines() == [
        "name,size",
        "a,1",
        "b,2",
    ]

    from talkpipe.data.extraction import ExtractionResult

    result = ExtractionResult(content="c", source="s", id="i", title="t", size=3)
    out = tmp_path / "model.csv"
    list(io.writeCsv(fname=str(out))(iter([result])))
    assert out.read_text(encoding="utf-8").splitlines() == [
        "content,source,id,title,size",
        "c,s,i,t,3",
    ]


def test_writeCsv_no_header_and_tsv(tmp_path):
    out = tmp_path / "out.tsv"
    script = (
        f'| writeCsv[fname="{out}", fields="path, size", header=False, delimiter="\\t"]'
    )
    compiler.compile(script).as_function(single_in=False, single_out=False)(
        AWKWARD_ROWS
    )
    with open(out, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f, delimiter="\t"))
    assert rows == [["/data/a, b.txt", "10"], ["/data/c.txt", "20"]]


def test_writeCsv_tsv_round_trip_through_readtsv(tmp_path):
    out = tmp_path / "out.tsv"
    list(io.writeCsv(fname=str(out), delimiter="\t")(iter(AWKWARD_ROWS)))
    read = compiler.compile("| readtsv").as_function(single_in=True, single_out=False)(
        str(out)
    )
    assert [(r.path, r.note, r.size) for r in read] == [
        (row["path"], row["note"], str(row["size"])) for row in AWKWARD_ROWS
    ]


def test_writeCsv_missing_field(tmp_path):
    out = tmp_path / "out.csv"
    items = [{"a": 1, "b": 2}, {"a": 3}]
    with pytest.raises(AttributeError, match="'b'"):
        list(io.writeCsv(fname=str(out))(iter(items)))

    list(io.writeCsv(fname=str(out), fail_on_missing=False)(iter(items)))
    assert out.read_text(encoding="utf-8").splitlines() == ["a,b", "1,2", "3,"]


def test_writeCsv_bare_values_need_fields(tmp_path):
    with pytest.raises(ValueError, match="pass fields"):
        list(io.writeCsv(fname=str(tmp_path / "out.csv"))(iter([42])))


def test_writeCsv_empty_input(tmp_path):
    out = tmp_path / "header_only.csv"
    assert list(io.writeCsv(fname=str(out), fields="a,b")(iter([]))) == []
    assert out.read_text(encoding="utf-8") == "a,b\n"

    out = tmp_path / "empty.csv"
    list(io.writeCsv(fname=str(out))(iter([])))
    assert out.read_text(encoding="utf-8") == ""


def test_writeCsv_upstream_failure_preserves_existing_file(tmp_path):
    out = tmp_path / "precious.csv"
    out.write_text("keep,me\n", encoding="utf-8")

    def failing_source():
        raise RuntimeError("upstream failure before the first item")
        yield  # makes this a generator

    with pytest.raises(RuntimeError):
        list(io.writeCsv(fname=str(out), fields="a")(failing_source()))
    assert out.read_text(encoding="utf-8") == "keep,me\n"


def test_prompt_error_handling_continues_after_exception(capsys, caplog):
    """Test that Prompt with error-resilient pipeline catches downstream exceptions and continues prompting."""
    # Mock the PromptSession to return specific values
    mock_session = Mock()
    mock_session.prompt.side_effect = [
        "1",  # Valid input
        "abc",  # Invalid input that will cause error
        "2",  # Valid input after error
        EOFError(),  # Simulate user exiting
    ]

    # Create a lambda segment that will fail on non-numeric input
    from talkpipe.pipe.basic import EvalExpression

    with patch("talkpipe.pipe.io.PromptSession", return_value=mock_session):
        prompt = io.Prompt()
        # Chain with a lambda that converts to int (will fail on "abc")
        pipeline = prompt | EvalExpression(expression="int(item)")

        # Convert to function and execute
        func = pipeline.as_function()
        with caplog.at_level("DEBUG", logger="talkpipe.pipe.io"):
            results = func()

        # The log has the message as one ERROR line; the traceback is a
        # DEBUG record, so it is not shown at the default level.
        records = [r for r in caplog.records if r.name == "talkpipe.pipe.io"]
        (error,) = [r for r in records if r.levelname == "ERROR"]
        assert "invalid literal for int()" in error.getMessage()
        assert error.exc_info is None
        (trace,) = [r for r in records if r.exc_info]
        assert trace.levelname == "DEBUG"

        # Should get results for valid inputs only
        assert 1 in results
        assert 2 in results
        # "abc" should have caused an error but not stopped the pipeline

        # Verify the one-line error went to stderr (the prompt's UI), and the
        # traceback to the log rather than stdout.
        captured = capsys.readouterr()
        assert "Error:" in captured.err
        assert "Traceback" not in captured.out


def _typed(script, *typed):
    """The script's results, and how often its prompt asked, for typed lines."""
    session = Mock()
    session.prompt.side_effect = [*typed, EOFError()]
    with patch("talkpipe.pipe.io.PromptSession", return_value=session):
        return list(compiler.compile(script)()), session.prompt.call_count


def test_prompt_lines_are_one_stream():
    """firstN counts across lines, and stops the script without asking again."""
    assert _typed("INPUT FROM prompt | firstN", "1", "2", "4") == (["1"], 1)
    assert _typed("INPUT FROM prompt | firstN[n=2]", "1", "2", "4") == (["1", "2"], 2)


def test_prompt_steps_that_need_all_input_answer_at_the_end():
    results, _ = _typed("INPUT FROM prompt | makeLists", "b", "a")
    assert results == [["b", "a"]]


def test_prompt_answers_each_line_before_asking_for_the_next():
    events = []
    lines = iter(["a", "b"])

    def ask(_):
        events.append("ask")
        try:
            return next(lines)
        except StopIteration:
            raise EOFError from None

    with patch("talkpipe.pipe.io.PromptSession", return_value=Mock(prompt=ask)):
        pipeline = compiler.compile('INPUT FROM prompt | lambda[expression="item*2"]')
        events.extend(pipeline())
    assert events == ["ask", "aa", "ask", "bb", "ask"]


def test_prompt_steps_start_again_after_an_error(capsys):
    results, asked = _typed(
        'INPUT FROM prompt | lambda[expression="int(item)"] | firstN[n=2]',
        "1",
        "x",
        "2",
        "3",
        "4",
    )
    assert results == [1, 2, 3]
    assert asked == 4
    assert capsys.readouterr().err.count("Error:") == 1


def test_prompt_error_at_the_end_of_the_input_is_reported_once(capsys):
    @segment()
    def fails_at_end(items):
        yield from items
        raise ValueError("no total")

    session = Mock()
    session.prompt.side_effect = ["a", EOFError()]
    with patch("talkpipe.pipe.io.PromptSession", return_value=session):
        assert list((io.Prompt() | fails_at_end())()) == ["a"]
    assert capsys.readouterr().err.count("no total") == 1


def test_prompt_does_not_retry_steps_that_fail_before_reading():
    @segment()
    def broken(items):
        raise ValueError("cannot start")
        yield

    with patch("talkpipe.pipe.io.PromptSession", return_value=Mock()):
        pipeline = io.Prompt() | broken()
        with pytest.raises(ValueError, match="cannot start"):
            list(pipeline())


def test_prompt_failure_of_the_prompt_itself_is_raised():
    session = Mock()
    session.prompt.side_effect = ["a", OSError("terminal gone")]
    with patch("talkpipe.pipe.io.PromptSession", return_value=session):
        pipeline = io.Prompt() | io.Print()
        with pytest.raises(OSError, match="terminal gone"):
            list(pipeline())


def test_prompt_keyboard_interrupt_continues(capsys):
    """Test that Prompt handles KeyboardInterrupt and continues prompting."""
    mock_session = Mock()
    mock_session.prompt.side_effect = [
        "first input",
        KeyboardInterrupt(),
        "second input",
        EOFError(),
    ]

    with patch("talkpipe.pipe.io.PromptSession", return_value=mock_session):
        prompt = io.Prompt()
        generator = prompt.generate()

        # First input should work normally
        assert next(generator) == "first input"

        # After KeyboardInterrupt, generator should continue
        assert next(generator) == "second input"

        # Verify message was printed
        captured = capsys.readouterr()
        assert "Interrupted" in captured.out


def test_prompt_eof_terminates():
    """Test that Prompt terminates on EOFError."""
    mock_session = Mock()
    mock_session.prompt.side_effect = ["first input", EOFError()]

    with patch("talkpipe.pipe.io.PromptSession", return_value=mock_session):
        prompt = io.Prompt()
        generator = prompt.generate()

        # First input should work
        assert next(generator) == "first input"

        # EOFError should cause generator to stop
        try:
            next(generator)
            raise AssertionError("Generator should have stopped on EOFError")
        except StopIteration:
            pass  # Expected behavior


def test_fileExistsFilter_basic(tmpdir):
    """Test fileExistsFilter with existing and non-existing files."""
    # Create some test files
    existing_file1 = tmpdir.join("exists1.txt")
    existing_file1.write("content1")
    existing_file2 = tmpdir.join("exists2.txt")
    existing_file2.write("content2")

    items = [
        {"path": str(existing_file1), "data": "first"},
        {"path": str(tmpdir.join("missing.txt")), "data": "second"},
        {"path": str(existing_file2), "data": "third"},
        {"path": str(tmpdir.join("also_missing.txt")), "data": "fourth"},
    ]

    f = io.FileExistsFilter()
    result = list(f(items))

    # Only items with existing files should pass through
    assert len(result) == 2
    assert result[0]["data"] == "first"
    assert result[1]["data"] == "third"


def test_fileExistsFilter_custom_path_field(tmpdir):
    """Test fileExistsFilter with a custom path field name."""
    # Create a test file
    existing_file = tmpdir.join("custom.txt")
    existing_file.write("content")

    items = [
        {"filepath": str(existing_file), "data": "exists"},
        {"filepath": str(tmpdir.join("missing.txt")), "data": "missing"},
    ]

    f = io.FileExistsFilter(path_field="filepath")
    result = list(f(items))

    # Only the item with existing file should pass through
    assert len(result) == 1
    assert result[0]["data"] == "exists"


def test_fileExistsFilter_no_path_field():
    """Test fileExistsFilter when items don't have the path field."""
    items = [
        {"data": "no path field"},
        {"other_field": "also no path"},
    ]

    f = io.FileExistsFilter()
    result = list(f(items))

    # Items without path field should be filtered out
    assert len(result) == 0


def test_fileExistsFilter_empty_path():
    """Test fileExistsFilter with empty or None path values."""
    items = [
        {"path": None, "data": "null path"},
        {"path": "", "data": "empty path"},
    ]

    f = io.FileExistsFilter()
    result = list(f(items))

    # Items with None or empty paths should be filtered out
    assert len(result) == 0


def test_fileExistsFilter_directories(tmpdir):
    """Test fileExistsFilter works with directories too."""
    # Create a directory
    test_dir = tmpdir.mkdir("testdir")

    items = [
        {"path": str(test_dir), "data": "directory"},
        {"path": str(tmpdir.join("nonexistent_dir")), "data": "missing dir"},
    ]

    f = io.FileExistsFilter()
    result = list(f(items))

    # Directory should pass through as it exists
    assert len(result) == 1
    assert result[0]["data"] == "directory"


def test_fileExistsFilter_reads_the_path_of_an_object(tmpdir):
    """An object such as readFile's ExtractionResult works as a dict does."""
    present = tmpdir.join("here.txt")
    present.write("x")
    items = [
        Mock(spec=["source"], source=str(present)),
        Mock(spec=["source"], source=str(tmpdir.join("gone.txt"))),
        Mock(spec=[]),
    ]

    result = list(io.FileExistsFilter(path_field="source")(items))

    assert result == [items[0]]


def test_deleteFile_basic(tmpdir):
    """Test deleteFile basic functionality - deletes file after yielding."""
    # Create test files
    file1 = tmpdir.join("delete1.txt")
    file1.write("content1")
    file2 = tmpdir.join("delete2.txt")
    file2.write("content2")

    items = [
        {"source": str(file1), "data": "first"},
        {"source": str(file2), "data": "second"},
    ]

    # Verify files exist before
    assert os.path.exists(str(file1))
    assert os.path.exists(str(file2))

    f = io.DeleteFile()
    result = list(f(items))

    # All items should be yielded unchanged
    assert len(result) == 2
    assert result[0]["data"] == "first"
    assert result[1]["data"] == "second"

    # Files should be deleted after yielding
    assert not os.path.exists(str(file1))
    assert not os.path.exists(str(file2))


def test_deleteFile_custom_path_field(tmpdir):
    """Test deleteFile with a custom path field name."""
    # Create a test file
    test_file = tmpdir.join("custom.txt")
    test_file.write("content")

    items = [
        {"filepath": str(test_file), "data": "test"},
    ]

    assert os.path.exists(str(test_file))

    f = io.DeleteFile(path_field="filepath")
    result = list(f(items))

    # Item should be yielded
    assert len(result) == 1
    assert result[0]["data"] == "test"

    # File should be deleted
    assert not os.path.exists(str(test_file))


def test_deleteFile_nonexistent_file():
    """Test deleteFile silently handles non-existent files."""
    items = [
        {"source": "/tmp/nonexistent_file_12345.txt", "data": "test"},
    ]

    f = io.DeleteFile()
    # Should not raise an exception
    result = list(f(items))

    # Item should still be yielded
    assert len(result) == 1
    assert result[0]["data"] == "test"


def test_deleteFile_nested_path_field(tmpdir):
    """Test deleteFile with nested path field using dot notation."""
    # Create a test file
    test_file = tmpdir.join("nested.txt")
    test_file.write("content")

    items = [
        {"file": {"path": str(test_file)}, "data": "test"},
    ]

    assert os.path.exists(str(test_file))

    f = io.DeleteFile(path_field="file.path")
    result = list(f(items))

    # Item should be yielded
    assert len(result) == 1
    assert result[0]["data"] == "test"

    # File should be deleted
    assert not os.path.exists(str(test_file))


def test_deleteFile_permission_error(tmpdir, caplog):
    """Test deleteFile handles permission errors gracefully."""
    import logging

    # Create a test file
    test_file = tmpdir.join("readonly.txt")
    test_file.write("content")

    items = [
        {"source": str(test_file), "data": "test"},
    ]

    # Mock os.remove to raise PermissionError
    with (
        patch("os.remove", side_effect=PermissionError("Permission denied")),
        caplog.at_level(logging.WARNING),
    ):
        f = io.DeleteFile()
        result = list(f(items))

        # Item should still be yielded
        assert len(result) == 1
        assert result[0]["data"] == "test"

        # Should have logged a warning
        assert any("Failed to delete" in record.message for record in caplog.records)


def test_deleteFile_os_error(tmpdir, caplog):
    """Test deleteFile handles OS errors gracefully."""
    import logging

    # Create a test file
    test_file = tmpdir.join("error.txt")
    test_file.write("content")

    items = [
        {"source": str(test_file), "data": "test"},
    ]

    # Mock os.remove to raise OSError
    with (
        patch("os.remove", side_effect=OSError("Disk error")),
        caplog.at_level(logging.WARNING),
    ):
        f = io.DeleteFile()
        result = list(f(items))

        # Item should still be yielded
        assert len(result) == 1
        assert result[0]["data"] == "test"

        # Should have logged a warning
        assert any("Failed to delete" in record.message for record in caplog.records)


def test_deleteFile_sequential_processing(tmpdir):
    """Test that deleteFile processes items sequentially and files exist during iteration."""
    # Create test files
    file1 = tmpdir.join("seq_test1.txt")
    file1.write("content1")
    file2 = tmpdir.join("seq_test2.txt")
    file2.write("content2")

    items = [
        {"source": str(file1), "data": "first"},
        {"source": str(file2), "data": "second"},
    ]

    # Files should exist before processing
    assert os.path.exists(str(file1))
    assert os.path.exists(str(file2))

    f = io.DeleteFile()

    # Process items sequentially
    results = list(f(items))

    # All items should be yielded
    assert len(results) == 2
    assert results[0]["data"] == "first"
    assert results[1]["data"] == "second"

    # Files should be deleted after full processing
    assert not os.path.exists(str(file1))
    assert not os.path.exists(str(file2))


def test_deleteFile_compiler_integration(tmpdir):
    """Test deleteFile integration with compiler system."""
    # Create test files
    file1 = tmpdir.join("compile1.txt")
    file1.write("content1")
    file2 = tmpdir.join("compile2.txt")
    file2.write("content2")

    items = [
        {"source": str(file1), "data": "first"},
        {"source": str(file2), "data": "second"},
    ]

    assert os.path.exists(str(file1))
    assert os.path.exists(str(file2))

    # Test compilation and execution
    pipeline = compiler.compile("| deleteFile")
    f = pipeline.as_function(single_in=False, single_out=False)
    result = f(items)

    # Items should be yielded
    assert len(result) == 2

    # Files should be deleted
    assert not os.path.exists(str(file1))
    assert not os.path.exists(str(file2))


def test_echo_with_an_empty_delimiter_emits_the_whole_string():
    """delimiter="" is how ChatterLang says "do not split" (None cannot be written)."""
    script = compiler.compile('INPUT FROM echo[data="a, b", delimiter=""]')
    assert list(script()) == ["a, b"]
    assert list(io.echo(data="a, b", delimiter=None)()) == ["a, b"]


def test_file_exists_filter_on_plain_paths(tmp_path):
    """A path has no field "path": an error, not an empty result."""
    here = str(tmp_path)
    assert list(io.FileExistsFilter(path_field="_")([here, "/no/such"])) == [here]
    with pytest.raises(AttributeError, match="path"):
        list(io.FileExistsFilter()([here]))
