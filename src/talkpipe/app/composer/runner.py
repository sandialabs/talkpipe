"""Running a workflow, or serving it, in a process of its own.

A run uses talkpipe's ``chatterlang_script``; serving uses
``chatterlang_serve``, which puts the workflow behind a web form and a JSON
endpoint. Either way the script goes to a child Python process, so a slow or
crashing pipeline never takes the editor with it and can be stopped.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from collections.abc import Sequence
from typing import Any

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal

from talkpipe.app.composer.child import RESULT_MARK

_RUN = "from talkpipe.app.composer.child import main; main()"
_SERVE = "from talkpipe.app.chatterlang_serve import go; go()"


def _module_arguments(modules: Sequence[str]) -> list[str]:
    arguments: list[str] = []
    for module in modules:
        arguments += ["--load-module", module]
    return arguments


def run_command(
    script_path: str, stdin: bool, modules: Sequence[str] = ()
) -> list[str]:
    """Arguments (after the interpreter) that run a script file."""
    arguments = ["-c", _RUN, "--script", script_path]
    if stdin:
        arguments.append("--stdin")
    return arguments + _module_arguments(modules)


def serve_command(
    script_path: str,
    port: int,
    host: str = "localhost",
    modules: Sequence[str] = (),
    form_config_path: str | None = None,
    title: str = "",
    display_property: str = "",
) -> list[str]:
    """Arguments (after the interpreter) that serve a script file."""
    arguments = [
        "-c",
        _SERVE,
        "--script",
        script_path,
        "--host",
        host,
        "--port",
        str(port),
    ]
    if form_config_path:
        arguments += ["--form-config", form_config_path]
    if title:
        arguments += ["--title", title]
    if display_property:
        arguments += ["--display-property", display_property]
    return arguments + _module_arguments(modules)


class Runner(QObject):
    """One child process at a time: a run or a server."""

    output = Signal(str)
    started = Signal(str)  # "run" or "serve"
    finished = Signal(str, int)  # mode, exit code

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.mode = ""
        #: The running process is waiting for typed lines.
        self.interactive = False
        #: The last process was ended by ``stop`` rather than on its own.
        self.stopped = False
        self._temp_files: list[str] = []
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self._read)
        self.process.finished.connect(self._done)
        self.process.errorOccurred.connect(self._failed)

    def is_running(self) -> bool:
        return self.process.state() != QProcess.ProcessState.NotRunning

    def _write_temp(self, text: str, suffix: str) -> str:
        handle, path = tempfile.mkstemp(prefix="talkpipe-composer-", suffix=suffix)
        with os.fdopen(handle, "w", encoding="utf-8") as f:
            f.write(text + "\n")
        self._temp_files.append(path)
        return path

    def _write_script(self, script: str) -> str:
        self._discard_script()
        return self._write_temp(script, ".script")

    def _discard_script(self) -> None:
        for path in self._temp_files:
            if os.path.exists(path):
                os.unlink(path)
        self._temp_files = []

    def _start(self, mode: str, arguments: list[str]) -> None:
        environment = QProcessEnvironment.systemEnvironment()
        environment.insert("PYTHONUNBUFFERED", "1")
        # The pipes carry UTF-8 both ways; Windows would use its code page.
        environment.insert("PYTHONIOENCODING", "utf-8")
        self.process.setProcessEnvironment(environment)
        self.mode = mode
        self.stopped = False
        self.process.start(sys.executable, arguments)
        self.started.emit(mode)

    def run(
        self,
        script: str,
        stdin_text: str | None = None,
        interactive: bool = False,
        modules: Sequence[str] = (),
    ) -> None:
        """Run ``script`` to completion.

        ``stdin_text`` feeds a workflow that starts with a segment, one input
        item per line. ``interactive`` keeps the input open for a workflow
        with a ``prompt`` source: send it lines with ``send_line`` and finish
        with ``end_input``.
        """
        if self.is_running():
            return
        path = self._write_script(script)
        self._start("run", run_command(path, stdin_text is not None, modules))
        if stdin_text is not None:
            self.process.write(stdin_text.encode("utf-8"))
        self.interactive = interactive and stdin_text is None
        if not self.interactive:
            self.process.closeWriteChannel()

    def send_line(self, text: str) -> None:
        """Give an interactive run one line of input."""
        if self.is_running() and self.interactive:
            self.process.write((text + "\n").encode("utf-8"))

    def end_input(self) -> None:
        """Tell an interactive run there is no more input."""
        if self.is_running() and self.interactive:
            self.interactive = False
            self.process.closeWriteChannel()

    def serve(
        self,
        script: str,
        port: int,
        modules: Sequence[str] = (),
        form_config: dict[str, Any] | None = None,
        title: str = "",
        display_property: str = "",
    ) -> None:
        """Serve ``script`` with talkpipe's web form and endpoint.

        ``form_config`` describes the form (talkpipe's form configuration);
        without one talkpipe shows a single ``prompt`` field.
        """
        if self.is_running():
            return
        self.interactive = False
        script_path = self._write_script(script)
        form_path = (
            self._write_temp(json.dumps(form_config, indent=2), ".json")
            if form_config
            else None
        )
        self._start(
            "serve",
            serve_command(
                script_path,
                port,
                modules=modules,
                form_config_path=form_path,
                title=title,
                display_property=display_property,
            ),
        )

    def stop(self) -> None:
        if not self.is_running():
            return
        self.stopped = True
        self.process.terminate()
        if not self.process.waitForFinished(3000):
            self.process.kill()
            self.process.waitForFinished(2000)

    def _read(self) -> None:
        data = bytes(self.process.readAllStandardOutput().data())
        if data:
            self.output.emit(data.decode("utf-8", "replace"))

    def _done(self, code: int, _status: QProcess.ExitStatus) -> None:
        self._read()
        self._discard_script()
        self.interactive = False
        self.finished.emit(self.mode, code)

    def _failed(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self.output.emit("Could not start Python to run the workflow.\n")
            self._discard_script()
            self.finished.emit(self.mode, -1)


_CHECK = "from talkpipe.app.composer.child import check; check()"
#: Seconds a test may take before it is given up: a model that has to be
#: loaded first can take most of a minute to answer.
CHECK_TIMEOUT = 90


class Checker(QObject):
    """Tests steps against the outside services they rely on, in a child
    process: a test can wait on a network for a long time, and a provider's
    library is not loaded into the composer for it.

    Tests asked for while others run wait their turn.
    """

    #: A test ended: its id, whether the service answered, what was found.
    result = Signal(str, bool, str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.timeout = CHECK_TIMEOUT
        self._queue: list[tuple[dict[str, str], tuple[str, ...]]] = []
        self._pending: list[str] = []
        self._buffer = ""
        self.process = QProcess(self)
        self.process.readyReadStandardOutput.connect(self._read)
        self.process.finished.connect(self._done)
        self.process.errorOccurred.connect(self._failed)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._timed_out)

    def is_running(self) -> bool:
        return self.process.state() != QProcess.ProcessState.NotRunning

    def test(
        self, check_id: str, step: str, kind: str, modules: Sequence[str] = ()
    ) -> None:
        """Test ``step`` (one step as ChatterLang); ``result`` carries
        ``check_id`` when it is known."""
        asked = {"id": check_id, "step": step, "kind": kind}
        self._queue.append((asked, tuple(modules)))
        if not self.is_running():
            self._launch()

    def _launch(self) -> None:
        # one process for the tests at the head of the queue that load the
        # same modules
        modules = self._queue[0][1]
        batch = []
        while self._queue and self._queue[0][1] == modules:
            batch.append(self._queue.pop(0)[0])
        self._pending = [asked["id"] for asked in batch]
        self._buffer = ""
        environment = QProcessEnvironment.systemEnvironment()
        environment.insert("PYTHONUNBUFFERED", "1")
        environment.insert("PYTHONIOENCODING", "utf-8")
        self.process.setProcessEnvironment(environment)
        self.process.start(sys.executable, ["-c", _CHECK, *modules])
        lines = "".join(json.dumps(asked) + "\n" for asked in batch)
        self.process.write(lines.encode("utf-8"))
        self.process.closeWriteChannel()
        self._timer.start(int(self.timeout * 1000))

    def stop(self) -> None:
        """Give up every test, running or waiting, without a result."""
        self._queue = []
        self._pending = []
        self._timer.stop()
        if self.is_running():
            self.process.kill()
            self.process.waitForFinished(2000)

    def _read(self) -> None:
        data = bytes(self.process.readAllStandardOutput().data())
        self._buffer += data.decode("utf-8", "replace")
        *lines, self._buffer = self._buffer.split("\n")
        for line in lines:
            if not line.startswith(RESULT_MARK):
                continue
            answer = json.loads(line[len(RESULT_MARK) :])
            if answer["id"] in self._pending:
                self._pending.remove(answer["id"])
                self._timer.start(int(self.timeout * 1000))  # for the next one
                self.result.emit(answer["id"], answer["ok"], answer["message"])

    def _give_up(self, why: str) -> None:
        pending, self._pending = self._pending, []
        for check_id in pending:
            self.result.emit(check_id, False, why)

    def _timed_out(self) -> None:
        self._give_up(f"no answer within {self.timeout:g} seconds")
        self.process.kill()

    def _done(self, _code: int, _status: QProcess.ExitStatus) -> None:
        self._read()
        self._timer.stop()
        said = bytes(self.process.readAllStandardError().data()).decode(
            "utf-8", "replace"
        )
        last = said.strip().splitlines()[-1:] or ["no reason given"]
        self._give_up(f"the test could not be run: {last[0]}")
        if self._queue:
            self._launch()

    def _failed(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self._timer.stop()
            self._give_up("could not start Python to run the test")
