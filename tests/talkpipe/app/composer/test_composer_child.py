"""The process behind the Run button, fed lines the way the composer does."""

import io
import subprocess
import sys

import pytest

from talkpipe.app.composer import child
from talkpipe.app.composer.runner import run_command


def test_prompt_reads_the_lines_the_composer_sends(tmp_path):
    script = tmp_path / "workflow.script"
    script.write_text("INPUT FROM prompt | print", encoding="utf-8")
    result = subprocess.run(
        [sys.executable, *run_command(str(script), stdin=False)],
        input="first\nsecond\n",
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == ["first", "second"]


def test_piped_session_never_touches_a_terminal(monkeypatch):
    # Windows line ends, a last line with no line end, then the closed pipe.
    monkeypatch.setattr(sys, "stdin", io.StringIO("one\r\n\ntwo"))
    session = child._PipedSession(history=None)
    assert [session.prompt("> ") for _ in range(3)] == ["one", "", "two"]
    with pytest.raises(EOFError):
        session.prompt("> ")
