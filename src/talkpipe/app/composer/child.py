"""What the composer's child processes start: a run (``run``) and a test of
a step (``check``).

What a run asks or shows reaches the composer's window through
``talkpipe.pipe.interact``.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

#: What starts a line of ``check``'s output that carries a result, to tell
#: it from anything a module or a provider's library prints.
RESULT_MARK = "talkpipe-check:"


#: The environment variable naming a script to try before the run: it stops
#: the run if a right answer reaches a model.
PROBE_VARIABLE = "TALKPIPE_COMPOSER_PROBE"


def run() -> None:
    """What Run starts: ``chatterlang_script``, with the segments that keep
    each step's items for the composer known to it."""
    from talkpipe.app import chatterlang_script
    from talkpipe.app.composer import watch

    watch.register()
    probe = os.environ.get(PROBE_VARIABLE)
    if probe:
        _try_probe(Path(probe).read_text(encoding="utf-8"))
    chatterlang_script.main()


def _try_probe(script: str) -> None:
    from talkpipe.app.composer.watch import AnswerReachesModel
    from talkpipe.chatterlang import compiler
    from talkpipe.util.config import load_module_files_or_exit

    paths = [
        value
        for flag, value in zip(sys.argv, sys.argv[1:], strict=False)
        if flag == "--load-module"
    ]
    load_module_files_or_exit(paths)
    try:
        for _ in compiler.compile(script)():
            pass
    except Exception as e:  # any other failure is the run's own to report
        error: BaseException | None = e
        while error is not None and not isinstance(error, AnswerReachesModel):
            error = error.__cause__ or error.__context__
        if error is not None:
            print(f"Error: {error}", file=sys.stderr)
            sys.exit(1)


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


def use() -> None:
    """What checking a copy taken out of the composer starts: call the
    function in a file as another program would, and write its rows for the
    composer to compare.

    The arguments are the Python file, the function's name, the file to work
    on ("" for a function that takes none) and where to write the rows.
    """
    import importlib

    from talkpipe.app.composer.watch import shown_row

    code, name, data, out = sys.argv[1:5]
    sys.path.insert(0, str(Path(code).parent))
    function = getattr(importlib.import_module(Path(code).stem), name)
    with open(out, "w", encoding="utf-8") as f:
        for row in function(data) if data else function():
            f.write(json.dumps(shown_row(row)) + "\n")
