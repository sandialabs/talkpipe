"""Release check: build, run and export an LLM pipeline in the ChatterLang Composer.

The scripted form of the manual Composer step in RELEASING.md, for a release
run without a display (or by an agent). It opens a real Composer window
offscreen, builds ``echo | llmPrompt | print`` through the Composer's own
API, presses Run and waits for the model's answer in the Output tab, exports
the workflow as a ChatterLang script, runs that export with
``chatterlang_script``, and saves a screenshot of the window.

    QT_QPA_PLATFORM=offscreen python scripts/composer_llm_check.py \\
        --model llama3.2 --source ollama --screenshot composer-check.png

Needs ``talkpipe[all,composer]`` (or ``[composer]`` plus the provider's extra) and a
reachable model; for Ollama on another machine set
``TALKPIPE_OLLAMA_SERVER_URL``. Exits 0 when the Composer's run and the
exported script both printed an answer, 1 otherwise.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

PROMPT = "Reply with one short sentence: what is a pipeline?"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--model", default="llama3.2")
    parser.add_argument("--source", default="ollama")
    parser.add_argument("--timeout", type=float, default=300.0)
    parser.add_argument("--screenshot", default="", help="save the window here")
    args = parser.parse_args()
    code = check(args)
    sys.stdout.flush()
    return code


def check(args: argparse.Namespace) -> int:

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from talkpipe.app.composer.ui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    window = MainWindow()
    try:
        return _check(args, app, window)
    finally:
        # close before Python tears the window down, or Qt reports late signals
        window.close()
        app.processEvents()


def _check(args: argparse.Namespace, app: Any, window: Any) -> int:
    from talkpipe.app.composer.api import Composer
    from talkpipe.app.composer.builtin import export

    window.confirm_discard = False
    window.resize(1500, 950)
    window.show()
    app.processEvents()
    composer = Composer(window)
    composer.clear()

    # what a user does by dragging: a source, a model step, print
    source = composer.add_step("echo", "source", params={"data": PROMPT})
    ask = composer.add_step(
        "llmPrompt", after=source, params={"model": args.model, "source": args.source}
    )
    composer.add_step("print", after=ask)
    app.processEvents()
    script = composer.script()
    print("Built in the Composer:\n" + script)
    if composer.problems():
        print("FAIL: the Composer lists problems:", *composer.problems(), sep="\n  ")
        return 1

    composer.run()
    deadline = time.monotonic() + args.timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if not composer.is_running() and composer.output().strip():
            break
        time.sleep(0.05)
    for _ in range(20):  # let the last output arrive
        app.processEvents()
        time.sleep(0.05)
    output = composer.output()
    print("Composer Run output:\n" + output)
    if args.screenshot:
        window.grab().save(args.screenshot)
        print(f"Screenshot: {args.screenshot}")
    if composer.is_running():
        composer.stop()
        print("FAIL: the run did not finish in time")
        return 1
    answer = [
        line
        for line in output.splitlines()
        if line.strip() and not line.startswith(("$", "Finished", "Running", "Exit"))
    ]
    if not answer or any("Error" in line for line in answer):
        print("FAIL: no answer from the model in the Composer's output")
        return 1

    exported = export.export(export.SCRIPT, window.workflow, "release-check")
    command = shutil.which("chatterlang_script") or str(
        Path(sys.executable).with_name("chatterlang_script")
    )
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder, "release-check.script")
        path.write_text(exported)
        result = subprocess.run(  # nosec B603 - our own command, a temp file
            [command, "--script", path.read_text()],
            capture_output=True,
            text=True,
            timeout=args.timeout,
            check=False,
        )
    print("Exported script run with chatterlang_script:\n" + result.stdout)
    if result.returncode != 0 or not result.stdout.strip():
        print("FAIL: the exported script did not answer:\n" + result.stderr)
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
