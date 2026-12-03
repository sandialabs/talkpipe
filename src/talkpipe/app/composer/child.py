"""What the Run button starts: ``chatterlang_script`` without a terminal.

talkpipe's ``prompt`` source asks for input with prompt_toolkit, which draws
its prompt with terminal control codes. The composer has no terminal: it
sends each line the user types down a pipe and shows the output as text. So
the script runs with prompt_toolkit reading plain lines from that pipe and
drawing nothing.
"""

from __future__ import annotations

import contextlib
import io
import sys


def main() -> None:
    from talkpipe.app.chatterlang_script import main as run_script

    if sys.stdin is None or sys.stdin.isatty():
        run_script()
        return
    try:
        from prompt_toolkit.application import create_app_session
        from prompt_toolkit.input import create_input
        from prompt_toolkit.output import DummyOutput
    except ImportError:
        run_script()
        return
    # prompt_toolkit notes on stderr that the input is not a terminal: known
    with contextlib.redirect_stderr(io.StringIO()):
        piped = create_input(sys.stdin)
    with create_app_session(input=piped, output=DummyOutput()):
        run_script()


if __name__ == "__main__":
    main()
