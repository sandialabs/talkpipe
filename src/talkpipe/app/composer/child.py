"""What the composer's child processes start: a run (``run``) and a test of
a step (``check``).

What a run asks or shows reaches the composer's window through
``talkpipe.pipe.interact``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

#: What starts a line of ``check``'s output that carries a result, to tell
#: it from anything a module or a provider's library prints.
RESULT_MARK = "talkpipe-check:"


def run() -> None:
    """What Run starts: ``chatterlang_script``, with the segments that keep
    each step's items for the composer known to it."""
    from talkpipe.app import chatterlang_script
    from talkpipe.app.composer import watch

    watch.register()
    chatterlang_script.main()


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
    from talkpipe.pipe.core import describe_error

    code, name, data, out = sys.argv[1:5]
    sys.path.insert(0, str(Path(code).parent))
    function = getattr(importlib.import_module(Path(code).stem), name)
    try:
        rows = function(data) if data else function()
    except Exception as e:  # the last line is what the window shows
        sys.exit(" ".join(describe_error(e).split()))
    with open(out, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(shown_row(row)) + "\n")
