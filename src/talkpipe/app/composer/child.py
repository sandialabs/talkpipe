"""What the Run button starts: ``chatterlang_script`` without a terminal.

talkpipe's ``prompt`` source asks for input with prompt_toolkit, which wants
a terminal: it draws its prompt with terminal control codes, and on Windows
it reads the console's keyboard whatever standard input is. The composer has
no terminal: it sends each line the user types down a pipe and shows the
output as text. So the script runs with ``prompt`` reading plain lines from
that pipe and drawing nothing.
"""

from __future__ import annotations

import json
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


#: What starts a line of ``check``'s output that carries a result, to tell
#: it from anything a module or a provider's library prints.
RESULT_MARK = "talkpipe-check:"


def check() -> None:
    """What testing a step starts: run the checks asked for on standard
    input, one JSON object a line (``id``, ``step`` as ChatterLang, ``kind``),
    and print each result as it is known (``id``, ``ok``, ``message``).

    The arguments are the module files to load first, as Run loads them.
    """
    from talkpipe import catalog
    from talkpipe.util.config import load_module_file

    for path in sys.argv[1:]:
        load_module_file(fname=path, fail_on_missing=True)
    for line in sys.stdin:
        if not line.strip():
            continue
        asked = json.loads(line)
        try:
            result = catalog.check_step(asked["step"], asked["kind"])
            ok, message = result.ok, result.message
        except Exception as e:  # reported on the step, whatever it is
            ok, message = False, f"{type(e).__name__}: {e}"
        answer = {"id": asked["id"], "ok": ok, "message": message}
        print(RESULT_MARK + json.dumps(answer), flush=True)


if __name__ == "__main__":
    main()
