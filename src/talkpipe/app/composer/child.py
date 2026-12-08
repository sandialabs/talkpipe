"""What the Run button starts: ``chatterlang_script`` without a terminal.

talkpipe's ``prompt`` source asks for input with prompt_toolkit, which wants
a terminal: it draws its prompt with terminal control codes, and on Windows
it reads the console's keyboard whatever standard input is. The composer has
no terminal: it sends each line the user types down a pipe and shows the
output as text. So the script runs with ``prompt`` reading plain lines from
that pipe and drawing nothing.
"""

from __future__ import annotations

import sys
from typing import Any


class _PipedSession:
    """Stands in for prompt_toolkit's session: one line of the pipe a prompt."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        pass

    def prompt(self, *args: Any, **kwargs: Any) -> str:
        line = sys.stdin.readline()
        if not line:
            raise EOFError
        return line.rstrip("\r\n")


def main() -> None:
    from talkpipe.app.chatterlang_script import main as run_script

    if sys.stdin is not None and not sys.stdin.isatty():
        from talkpipe.pipe import io as pipe_io

        setattr(pipe_io, "PromptSession", _PipedSession)  # noqa: B010 (typed name)
    run_script()


if __name__ == "__main__":
    main()
