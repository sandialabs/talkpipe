"""Running a workflow, or serving it, in a process of its own.

A run uses talkpipe's ``chatterlang_script`` (through ``composer.child``,
which adds what keeps each step's items); serving uses
``chatterlang_serve``, which puts the workflow behind a web form and a JSON
endpoint. Either way the script goes to a child Python process, so a slow or
crashing pipeline never takes the editor with it and can be stopped.

A run can ask the user something and show them something
(``talkpipe.pipe.interact``): its process connects back to the ``Runner``
over a local socket named in its environment, and what it asks and shows
arrives as the ``asked`` and ``shown`` signals. Only data crosses; nothing
the process sends is executed.
"""

from __future__ import annotations

import json
import os
import secrets
import sys
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal
from PySide6.QtNetwork import QHostAddress, QTcpServer, QTcpSocket

from talkpipe.app.composer import watch
from talkpipe.app.composer.child import PROBE_VARIABLE, RESULT_MARK
from talkpipe.pipe.interact import BUILTIN_ASKS, BUILTIN_SHOWS, CHANNEL_VARIABLE

_RUN = "from talkpipe.app.composer.child import run; run()"
#: The questions and displays the composer draws itself (all of talkpipe's
#: own). A run sends any other widget in its text form.
WIDGETS = tuple(dict.fromkeys((*BUILTIN_ASKS, *BUILTIN_SHOWS)))


def _environment() -> QProcessEnvironment:
    """This process's environment, for a child's output to arrive at once."""
    environment = QProcessEnvironment.systemEnvironment()
    environment.insert("PYTHONUNBUFFERED", "1")
    # The pipes carry UTF-8 both ways; Windows would use its code page.
    environment.insert("PYTHONIOENCODING", "utf-8")
    return environment


_SERVE = "from talkpipe.app.chatterlang_serve import go; go()"


def _module_arguments(modules: Sequence[str]) -> list[str]:
    return [argument for module in modules for argument in ("--load-module", module)]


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
    arguments = ["-c", _SERVE, "--script", script_path]
    arguments += ["--host", host, "--port", str(port)]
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
    #: The run asks the user something: an id to answer with (``reply`` or
    #: ``cancel``), the widget's name and its properties (a dictionary).
    asked = Signal(str, str, object)
    #: The run shows something, or updates it: the display's key, the
    #: widget's name and its properties (a dictionary).
    shown = Signal(str, str, object)
    #: What has passed a step so far: its id and a dictionary (``watch``):
    #: ``count``, why it ``failed``, why its items are ``not_kept``.
    watched = Signal(str, object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._folder: tempfile.TemporaryDirectory[str] | None = None
        self.mode = ""
        #: The last process was ended by ``stop`` rather than on its own.
        self.stopped = False
        #: The widgets a run is told the window draws; plugins add theirs.
        self.widgets: list[str] = list(WIDGETS)
        self._temp_files: list[str] = []
        self._server = QTcpServer(self)
        self._server.newConnection.connect(self._connected)
        self._token = ""  # nosec B105 - no run yet; start() sets a random token
        #: What each connection has sent of a line not yet complete; a
        #: connection is listed once it has given the token.
        self._partial: dict[QTcpSocket, bytes] = {}
        self._greeted: set[QTcpSocket] = set()
        #: The questions not yet answered: our id, to the connection that
        #: asked and the id it gave.
        self._questions: dict[str, tuple[QTcpSocket, str]] = {}
        self._asked = 0
        #: The id of the line a ``prompt`` source is waiting for, if any.
        self._line: str | None = None
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self._read)
        self.process.finished.connect(self._done)
        self.process.errorOccurred.connect(self._failed)

    def is_running(self) -> bool:
        return self.process.state() != QProcess.ProcessState.NotRunning

    @property
    def folder(self) -> Path:
        """Where runs leave each step's items: one folder for as long as the
        workflow is open, so a run can start from an earlier one's."""
        if self._folder is None:
            self._folder = tempfile.TemporaryDirectory(prefix="talkpipe-composer-")
        return Path(self._folder.name)

    def discard_items(self) -> None:
        if self._folder is not None:
            self._folder.cleanup()
            self._folder = None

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
            Path(path).unlink(missing_ok=True)
        self._temp_files = []

    @property
    def interactive(self) -> bool:
        """The running process is waiting for a typed line."""
        return self._line is not None

    def _start(
        self,
        mode: str,
        arguments: list[str],
        extra_environment: Mapping[str, str] | None = None,
    ) -> None:
        environment = _environment()
        for name, value in (extra_environment or {}).items():
            environment.insert(name, value)
        environment.remove(CHANNEL_VARIABLE)
        # a run may ask and show; a served workflow answers to its web form
        if mode == "run" and self._server.listen(QHostAddress.SpecialAddress.LocalHost):
            self._token = secrets.token_hex(16)
            environment.insert(
                CHANNEL_VARIABLE,
                f"127.0.0.1:{self._server.serverPort()}:{self._token}",
            )
        self.process.setProcessEnvironment(environment)
        self.mode = mode
        self.stopped = False
        self.process.start(sys.executable, arguments)
        self.started.emit(mode)

    def run(
        self,
        script: str,
        stdin_text: str | None = None,
        modules: Sequence[str] = (),
        environment: Mapping[str, str] | None = None,
        probe: str = "",
    ) -> None:
        """Run ``script`` to completion.

        ``probe`` is a script to try first: see ``composer.script``.

        ``stdin_text`` feeds a workflow that starts with a segment, one input
        item per line. ``environment`` is added to the process's own. What
        the run asks arrives through ``asked``; a ``prompt`` source's line is
        answered with ``send_line`` and its input ended with ``end_input``.
        """
        if self.is_running():
            return
        path = self._write_script(script)
        environment = {
            **(environment or {}),
            watch.FOLDER_VARIABLE: str(self.folder),
        }
        if probe:
            environment[PROBE_VARIABLE] = self._write_temp(probe, ".script")
        self._start(
            "run", run_command(path, stdin_text is not None, modules), environment
        )
        if stdin_text is not None:
            self.process.write(stdin_text.encode("utf-8"))
        self.process.closeWriteChannel()

    # -- what the run asks and shows ---------------------------------------

    def _connected(self) -> None:
        while (connection := self._server.nextPendingConnection()) is not None:
            self._partial[connection] = b""
            connection.readyRead.connect(lambda c=connection: self._receive(c))
            connection.disconnected.connect(lambda c=connection: self._drop(c))

    def _drop(self, connection: QTcpSocket) -> None:
        if self._partial.pop(connection, None) is None:
            return
        self._greeted.discard(connection)
        for asked, (asker, _) in list(self._questions.items()):
            if asker is connection:
                del self._questions[asked]
                if asked == self._line:
                    self._line = None
        connection.abort()
        connection.deleteLater()

    def _tell(self, connection: QTcpSocket, message: dict[str, Any]) -> None:
        connection.write(json.dumps(message, default=str).encode("utf-8") + b"\n")
        connection.flush()

    def _receive(self, connection: QTcpSocket) -> None:
        if connection not in self._partial:
            return
        data = self._partial[connection] + bytes(connection.readAll().data())
        *lines, self._partial[connection] = data.split(b"\n")
        for line in lines:
            try:
                message = json.loads(line)
                op = message["op"]
            except (ValueError, TypeError, KeyError):
                self._drop(connection)  # not a run of ours
                return
            if connection not in self._greeted:
                if op != "hello" or message.get("token") != self._token:
                    self._drop(connection)
                    return
                self._greeted.add(connection)
                drawn = [*self.widgets, watch.WIDGET]
                self._tell(connection, {"op": "welcome", "widgets": drawn})
                continue
            widget, props = str(message.get("widget", "")), message.get("props")
            props = props if isinstance(props, dict) else {}
            if op == "ask":
                if not self.is_running():
                    continue  # read after the process ended: nobody to tell
                self._asked += 1
                asked = str(self._asked)
                self._questions[asked] = (connection, str(message.get("id", "")))
                if widget == "line":
                    self._line = asked
                self.asked.emit(asked, widget, props)
            elif op == "show" and widget == watch.WIDGET:
                self.watched.emit(str(message.get("key", "")), props)
            elif op == "show":
                self.shown.emit(str(message.get("key", "")), widget, props)

    def _answer(self, asked: str, answer: dict[str, Any]) -> None:
        if asked == self._line:
            self._line = None
        connection, their_id = self._questions.pop(asked, (None, ""))
        if connection is not None:
            self._tell(connection, {"op": "reply", "id": their_id, **answer})

    def reply(self, asked: str, value: Any) -> None:
        """Answer a question the run asked."""
        self._answer(asked, {"value": value})

    def cancel(self, asked: str) -> None:
        """Decline to answer a question the run asked."""
        self._answer(asked, {"cancelled": True})

    def send_line(self, text: str) -> None:
        """Give a waiting ``prompt`` source one line of input."""
        if self._line is not None:
            self.reply(self._line, text)

    def end_input(self) -> None:
        """Tell a waiting ``prompt`` source there is no more input."""
        if self._line is not None:
            self.cancel(self._line)

    def _hang_up(self) -> None:
        self._server.close()
        for connection in list(self._partial):
            # the process has ended: what it showed last may still be on
            # its way
            while connection.waitForReadyRead(20):
                pass
            self._receive(connection)
            self._drop(connection)
        self._questions.clear()
        self._line = None

    def serve(
        self,
        script: str,
        port: int,
        modules: Sequence[str] = (),
        form_config: dict[str, Any] | None = None,
        title: str = "",
        display_property: str = "",
        environment: Mapping[str, str] | None = None,
    ) -> None:
        """Serve ``script`` with talkpipe's web form and endpoint.

        ``form_config`` describes the form (talkpipe's form configuration);
        without one talkpipe shows a single ``prompt`` field. ``environment``
        is added to the process's own.
        """
        if self.is_running():
            return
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
            environment,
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
        self._hang_up()
        self.finished.emit(self.mode, code)

    def _failed(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self.output.emit("Could not start Python to run the workflow.\n")
            self._done(-1, QProcess.ExitStatus.CrashExit)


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
        self.process.setProcessEnvironment(_environment())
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
