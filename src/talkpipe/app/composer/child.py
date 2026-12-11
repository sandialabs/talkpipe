"""The process behind testing a step (``check``).

The Run button starts ``chatterlang_script`` directly; what a run asks or
shows reaches the composer's window through ``talkpipe.pipe.interact``.
"""

from __future__ import annotations

import json
import sys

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
