import io
import logging
from unittest.mock import patch

import pytest

from talkpipe.app.chatterlang_script import main


def _mock_namespace(script, verbose=False):
    ns = type("MockNamespace", (), {})()
    ns.script = script
    ns.load_module = []
    ns.logger_levels = None
    ns.logger_files = None
    ns.verbose = verbose
    return ns


extra_module = """
import logging
import re
from talkpipe.pipe import core
from talkpipe.chatterlang import registry

@registry.register_segment("howdy")
@core.field_segment()
def howdy(item):
    return "Howdy, " + item + "!"

@registry.register_segment("countHowdy")
@core.field_segment()
def countHowdy(item):
    return len(re.findall(r'Howdy', item))

@registry.register_segment("logHowdy")
@core.field_segment()
def logHowdy(item):
    logging.getLogger("sillylog").debug("Howdy, " + item + "!")
    return item
"""


def test_main_with_extra_module(capsys, tmp_path):
    # Create a temporary config file
    config_file = tmp_path / "test_config.py"
    config_file.write_text(extra_module)

    test_script = """INPUT FROM echo[data="4,5,6"] | howdy | print"""
    with patch("argparse.ArgumentParser.parse_known_args") as mock_args:
        mock_namespace = type("MockNamespace", (), {})()
        mock_namespace.script = test_script
        mock_namespace.load_module = [str(config_file)]
        mock_namespace.logger_levels = None
        mock_namespace.logger_files = None

        # Return the parsed args and no unknown args
        mock_args.return_value = (mock_namespace, [])

        main()

        captured = capsys.readouterr()
        assert captured.out == "Howdy, 4!\nHowdy, 5!\nHowdy, 6!\n"


def test_main_with_constant_injection(capsys):
    test_script = """INPUT FROM echo[data=$TEST] | print"""

    with patch("argparse.ArgumentParser.parse_known_args") as mock_args:
        # Mock the return value of parse_known_args to simulate --script "INPUT FROM echo[data=TEST] | print" --TEST "hello"
        mock_namespace = type("MockNamespace", (), {})()
        mock_namespace.script = test_script
        mock_namespace.load_module = []
        mock_namespace.logger_levels = None
        mock_namespace.logger_files = None

        # Return the parsed args and unknown args (the constant)
        mock_args.return_value = (mock_namespace, ["--TEST", "hello"])

        main()

        captured = capsys.readouterr()
        assert captured.out == "hello\n"


def test_warning_messages_should_not_include_full_script_content(caplog):
    """
    Test that warning messages use elegant formatting and do not include
    the full script content, which could clutter logs and expose sensitive information.
    """
    test_script = 'INPUT FROM echo[data="test1,test2,test3"] ' + "".join(
        ["| print " for _ in range(100)]
    )  # Long script

    with (
        caplog.at_level(logging.WARNING),
        patch("argparse.ArgumentParser.parse_known_args") as mock_args,
    ):
        mock_namespace = type("MockNamespace", (), {})()
        mock_namespace.script = test_script
        mock_namespace.load_module = []
        mock_namespace.logger_levels = None
        mock_namespace.logger_files = None

        # Return the parsed args and no unknown args
        mock_args.return_value = (mock_namespace, [])

        main()

    # Verify that NO warning messages contain the full script content
    warning_messages = [
        record.message for record in caplog.records if record.levelname == "WARNING"
    ]

    for warning_msg in warning_messages:
        assert test_script not in warning_msg, (
            f"Warning message should not include full script content. "
            f"Found script in warning: {warning_msg}"
        )


def test_runtime_error_prints_concise_message(capsys):
    """A runtime pipeline failure prints 'Error: <message>' and exits 1, no traceback.

    Regression test: chatterlang_script summarized compile errors but let
    runtime errors (e.g. an unreachable LLM or a missing input file) escape as
    full multi-frame tracebacks.
    """
    test_script = (
        'INPUT FROM "this_file_does_not_exist_12345.jsonl" | readJsonl | print'
    )

    with patch("argparse.ArgumentParser.parse_known_args") as mock_args:
        mock_args.return_value = (_mock_namespace(test_script), [])

        with pytest.raises(SystemExit) as excinfo:
            main()

    assert excinfo.value.code == 1
    captured = capsys.readouterr()
    assert captured.err.startswith("Error: ")
    assert "Traceback" not in captured.err


def test_runtime_error_verbose_raises(capsys):
    """With --verbose, runtime errors propagate for full-traceback debugging."""
    test_script = (
        'INPUT FROM "this_file_does_not_exist_12345.jsonl" | readJsonl | print'
    )

    with patch("argparse.ArgumentParser.parse_known_args") as mock_args:
        mock_args.return_value = (_mock_namespace(test_script, verbose=True), [])

        with pytest.raises(FileNotFoundError):
            main()


def _stdin_namespace(script, stdin):
    ns = _mock_namespace(script)
    ns.stdin = stdin
    return ns


def test_stdin_feeds_lines_to_sourceless_script(capsys, monkeypatch):
    """--stdin feeds each stdin line, newline stripped, to a script starting with '|'."""
    monkeypatch.setattr("sys.stdin", io.StringIO("3\n1\n2\n"))
    with patch("argparse.ArgumentParser.parse_known_args") as mock_args:
        mock_args.return_value = (
            _stdin_namespace(
                '| cast[cast_type="int"] | scale[multiplier=10] | print', True
            ),
            [],
        )
        main()

    assert capsys.readouterr().out == "30\n10\n20\n"


def test_without_stdin_flag_stdin_is_not_read(capsys, monkeypatch):
    """Without --stdin, behaviour is unchanged: stdin is left unread, nothing printed."""
    fake_stdin = io.StringIO("hello\n")
    monkeypatch.setattr("sys.stdin", fake_stdin)
    with patch("argparse.ArgumentParser.parse_known_args") as mock_args:
        mock_args.return_value = (_stdin_namespace("| print", False), [])
        main()

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""
    assert fake_stdin.tell() == 0


def test_stdin_with_script_source_exits_with_message(capsys, monkeypatch):
    """--stdin with a script that declares its own source is an error (exit 1)."""
    fake_stdin = io.StringIO("hello\n")
    monkeypatch.setattr("sys.stdin", fake_stdin)
    with patch("argparse.ArgumentParser.parse_known_args") as mock_args:
        mock_args.return_value = (
            _stdin_namespace('INPUT FROM echo[data="a,b"] | print', True),
            [],
        )
        with pytest.raises(SystemExit) as excinfo:
            main()

    assert excinfo.value.code == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "--stdin" in captured.err
    assert "INPUT FROM" in captured.err
    assert fake_stdin.tell() == 0


def test_missing_script_file_error_says_it_was_read_inline(capsys):
    """A mistyped script path is not left as a bare syntax error in its name."""
    with patch("argparse.ArgumentParser.parse_known_args") as mock_args:
        mock_args.return_value = (_mock_namespace("no_such_file_12345.script"), [])
        with pytest.raises(SystemExit) as excinfo:
            main()

    assert excinfo.value.code == 1
    err = capsys.readouterr().err
    assert err.startswith("Error: Syntax error")
    assert "'no_such_file_12345.script' is not an existing file" in err


def test_main_exits_when_a_load_module_file_is_missing(capsys, tmp_path):
    missing = tmp_path / "nosuch.py"
    with patch("argparse.ArgumentParser.parse_known_args") as mock_args:
        mock_namespace = type("MockNamespace", (), {})()
        mock_namespace.script = 'INPUT FROM echo[data="x"] | print'
        mock_namespace.load_module = [str(missing)]
        mock_namespace.logger_levels = None
        mock_namespace.logger_files = None
        mock_args.return_value = (mock_namespace, [])
        with pytest.raises(SystemExit) as exc:
            main()
    assert exc.value.code == 1
    err = capsys.readouterr().err
    assert "Custom module file not found" in err
    assert str(missing) in err


def test_runtime_error_names_the_step_it_came_from(capsys, tmp_path):
    """A failure while items flow says which step raised it, not only the
    exception text, for a decorated function and for a component class."""
    module = tmp_path / "steps.py"
    module.write_text(
        "from talkpipe import register_segment, segment\n"
        "@register_segment('toIntForTest')\n"
        "@segment()\n"
        "def to_int(items):\n"
        "    for item in items:\n"
        "        yield int(item)\n"
    )
    script = 'INPUT FROM echo[data="a,2"] | toIntForTest | scale[multiplier=2] | print'
    from talkpipe.chatterlang import registry

    try:
        with patch("argparse.ArgumentParser.parse_known_args") as mock_args:
            ns = _mock_namespace(script)
            ns.load_module = [str(module)]
            mock_args.return_value = (ns, [])
            with pytest.raises(SystemExit) as excinfo:
                main()
    finally:  # the test's segment stays out of the shared registry
        registry.segment_registry._registry.pop("toIntForTest", None)
    assert excinfo.value.code == 1
    first = capsys.readouterr().err.splitlines()[0]
    assert first == (
        "Error: invalid literal for int() with base 10: 'a' (in segment 'toIntForTest')"
    )

    script = 'INPUT FROM "this_file_does_not_exist_12345.jsonl" | readJsonl | print'
    with patch("argparse.ArgumentParser.parse_known_args") as mock_args:
        mock_args.return_value = (_mock_namespace(script), [])
        with pytest.raises(SystemExit):
            main()
    assert "(in segment 'readJsonl')" in capsys.readouterr().err


def test_reading_an_unset_variable_says_so_and_names_it(capsys):
    """INPUT FROM @name before anything was stored there names the variable
    and the fix, and is not blamed on the segment after it."""
    from talkpipe.chatterlang.compiler import UnsetVariableError

    with patch("argparse.ArgumentParser.parse_known_args") as mock_args:
        mock_args.return_value = (_mock_namespace("INPUT FROM @nothing | print"), [])
        with pytest.raises(SystemExit) as excinfo:
            main()
    assert excinfo.value.code == 1
    first = capsys.readouterr().err.splitlines()[0]
    assert first.startswith("Error: Nothing has been stored in @nothing")
    assert "'| @nothing'" in first
    assert first.endswith("(in segment '@nothing')")
    assert issubclass(UnsetVariableError, KeyError)  # what it raised before


def test_key_equals_value_on_the_command_line_sets_the_value(capsys, monkeypatch):
    # --name=value used to become a flag called "name=value"
    from talkpipe.util.config import reset_config

    reset_config()
    monkeypatch.setattr(
        "sys.argv",
        [
            "chatterlang_script",
            "--script",
            "INPUT FROM $greeting | print",
            "--greeting=hi there",
        ],
    )
    main()
    assert capsys.readouterr().out == "hi there\n"


def test_help_says_how_to_pass_a_configuration_value(capsys, monkeypatch):
    monkeypatch.setattr("sys.argv", ["chatterlang_script", "--help"])
    with pytest.raises(SystemExit):
        main()
    assert "$name" in capsys.readouterr().out


def _main(*args):
    with patch("sys.argv", ["chatterlang_script", *args]):
        main()


def test_an_empty_script_is_one_line_of_error(capsys):
    with pytest.raises(SystemExit) as ended:
        _main("--script", "")
    assert ended.value.code == 1
    assert capsys.readouterr().err == "Error: the script is empty\n"


def test_a_misspelled_option_and_a_stray_word_are_pointed_out(capsys):
    script = 'INPUT FROM echo[data="1"] | print'
    _main("--script", script, "--load_module", "x.py", "--greeting", "hi")
    said = capsys.readouterr().err
    assert "Did you mean --load-module?" in said
    assert "greeting" not in said
    _main("stray", "--script", script)
    assert "'stray' belongs to no option" in capsys.readouterr().err
