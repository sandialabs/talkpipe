"""Asking the user something, and showing them something, from a pipeline.

A source or segment that wants a file chosen, an address typed or a gauge
drawn does not open a dialog itself: it calls :func:`ask` or :func:`show`,
and the *host* of the process decides how that looks. Run from a command
line the host is the terminal (a typed answer, a line of text); run from the
ChatterLang Composer it is the Composer's window (a file dialog, a gauge on
its Dashboard). The component is the same in both, and in any host written
later.

What is asked or shown is a *widget*: a name (``"open_file"``, ``"gauge"``)
and a dictionary of properties. Every widget has a text form, so it works in
every host; a host that knows better draws something better.

::

    path = ask("open_file", label="The report to read")
    show("Queue depth", "gauge", value=0.7, low=0, high=1)
"""

from __future__ import annotations

import atexit
import contextlib
import json
import logging
import os
import shutil
import socket
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, TextIO, TypeVar
from urllib.parse import urlparse

from talkpipe.util.config import get_config
from talkpipe.util.constants import INTERACT

__all__ = [
    "Ask",
    "InteractionCancelled",
    "InteractionHost",
    "NoOneToAsk",
    "Show",
    "SocketHost",
    "TerminalHost",
    "Widget",
    "ask",
    "declare_interaction",
    "get_host",
    "interaction_of",
    "register_widget",
    "set_host",
    "show",
    "widget_of",
]

logger = logging.getLogger(__name__)

#: The environment variable through which a program that starts a pipeline
#: in a child process (the Composer) says where it listens:
#: ``host:port:token``.
CHANNEL_VARIABLE = "TALKPIPE_" + INTERACT.upper()
#: The version of the messages a :class:`SocketHost` exchanges.
PROTOCOL = 1

WidgetKind = Literal["ask", "show"]


class InteractionCancelled(Exception):
    """The user declined to answer: Cancel in a dialog, Ctrl+D at a prompt."""


def _cancelled(widget: str, props: dict[str, Any]) -> InteractionCancelled:
    """The exception for a question nobody answered, saying which one."""
    return InteractionCancelled(
        f"The question {props.get('label') or widget!r} was not answered (cancelled)."
    )


class NoOneToAsk(RuntimeError):
    """A question came up where nobody can answer it and it has no default."""


@dataclass(frozen=True)
class Ask:
    """A question for the user: a widget and its properties."""

    widget: str
    props: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Show:
    """Something to display, or an update of it. ``key`` names the display:
    showing the same key again updates it in place."""

    key: str
    widget: str
    props: dict[str, Any] = field(default_factory=dict)


# --------------------------------------------------------------------------
# Widgets
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Widget:
    """A kind of question or display, in the form every host understands.

    ``to_text`` turns the properties into the prompt to type an answer at
    (an ``"ask"`` widget) or the text to print (a ``"show"`` widget).
    ``parse`` turns a typed answer into the value and raises ``ValueError``,
    saying what is wrong, for one that will not do. ``live`` marks a display
    that changes all the time (a gauge): a terminal redraws it on one line.
    ``read`` is what the built-in questions use in place of ``parse``: it
    checks a typed answer against the question's properties too.
    """

    name: str
    kind: WidgetKind
    to_text: Callable[[dict[str, Any]], str]
    parse: Callable[[str], Any] | None = None
    live: bool = False
    read: Callable[[str, dict[str, Any]], Any] | None = None


_widgets: dict[tuple[str, str], Widget] = {}


def register_widget(
    name: str,
    kind: WidgetKind,
    to_text: Callable[[dict[str, Any]], str],
    parse: Callable[[str], Any] | None = None,
    live: bool = False,
) -> Widget:
    """Declare a new kind of question or display.

    Call it in the module of the component that uses it, so the widget is
    known wherever the component is. The text form given here is what a
    terminal uses and what any other host falls back on::

        register_widget(
            "date",
            kind="ask",
            to_text=lambda props: f"{props['label']} (YYYY-MM-DD): ",
            parse=date.fromisoformat,
        )
    """
    widget = Widget(name, kind, to_text, parse, live)
    _widgets[kind, name] = widget
    return widget


def widget_of(name: str, kind: WidgetKind = "ask") -> Widget:
    """The question (or, with ``kind="show"``, the display) registered as
    ``name``. One nobody registered is asked as a line of text, or shown as
    its properties."""
    fallback = _question if kind == "ask" else _props_text
    return _widgets.get((kind, name)) or Widget(name, kind, fallback)


def _props_text(props: dict[str, Any]) -> str:
    title = props.get("title", "")
    rest = ", ".join(f"{k}={v}" for k, v in props.items() if k != "title")
    return f"{title}: {rest}" if title else rest


def read_answer(widget: str, text: str, props: dict[str, Any]) -> Any:
    """The value a typed answer stands for; ``ValueError`` when it will not do."""
    found = widget_of(widget)
    if found.read is not None:
        return found.read(text, props)
    return found.parse(text) if found.parse is not None else text


def _question(props: dict[str, Any], hint: str = "") -> str:
    label = str(props.get("label") or "Answer")
    default = props.get("default")
    if hint:
        label += f" ({hint})"
    if default not in (None, ""):
        label += f" [{default}]"
    return label + ": "


def _read_existing(kind: str) -> Callable[[str, dict[str, Any]], str]:
    def read(text: str, _props: dict[str, Any]) -> str:
        path = os.path.expanduser(text.strip())
        found = os.path.isdir(path) if kind == "directory" else os.path.isfile(path)
        if not found:
            raise ValueError(f"There is no {kind} {path}")
        return path

    return read


def _read_new_path(text: str, _props: dict[str, Any]) -> str:
    if not text.strip():
        raise ValueError("A file name is needed")
    return os.path.expanduser(text.strip())


def _read_text(text: str, props: dict[str, Any]) -> str:
    if props.get("format") == "url":
        parts = urlparse(text.strip())
        if not (parts.scheme and parts.netloc):
            raise ValueError(f"{text.strip()!r} is not a web address (https://…)")
        return text.strip()
    return text


def _choice_text(props: dict[str, Any]) -> str:
    options = [str(o) for o in props.get("options", ())]
    listed = "".join(f"  {n}. {o}\n" for n, o in enumerate(options, 1))
    return listed + _question(props, "a number")


def _read_choice(text: str, props: dict[str, Any]) -> str:
    options = [str(o) for o in props.get("options", ())]
    typed = text.strip()
    if typed in options:
        return typed
    if typed.isdigit() and 1 <= int(typed) <= len(options):
        return options[int(typed) - 1]
    raise ValueError(
        f"{typed!r} is not a choice: type one of {', '.join(options)}, or its "
        f"number from 1 to {len(options)}"
    )


def _read_confirm(text: str, _props: dict[str, Any]) -> bool:
    typed = text.strip().lower()
    if typed in ("y", "yes", "true", "1"):
        return True
    if typed in ("n", "no", "false", "0"):
        return False
    raise ValueError("Type y or n")


def _gauge_text(props: dict[str, Any]) -> str:
    low, high = float(props.get("low", 0)), float(props.get("high", 1))
    value = props.get("value")
    title = props.get("title", "")
    try:
        share = (float(value) - low) / (high - low)  # type: ignore[arg-type]  # caught below
    except (TypeError, ValueError, ZeroDivisionError):
        return f"{title}: {value}"
    filled = round(20 * min(1.0, max(0.0, share)))
    return f"{title} [{'#' * filled}{'.' * (20 - filled)}] {value}"


def _progress_text(props: dict[str, Any]) -> str:
    done, total = props.get("done", 0), props.get("total")
    return f"{props.get('title', '')}: {done}" + (f" of {total}" if total else "")


def _table_text(props: dict[str, Any]) -> str:
    lines = []
    if props.get("columns"):
        lines.append(" | ".join(str(c) for c in props["columns"]))
    lines += [" | ".join(str(c) for c in row) for row in props.get("add", ())]
    return "\n".join(lines)


def _image_text(props: dict[str, Any]) -> str:
    what = props.get("path") or f"{len(props.get('data', '')) * 3 // 4} bytes"
    return f"{props.get('title', '')}: image, {what}"


def _builtin(
    name: str,
    kind: WidgetKind,
    to_text: Callable[[dict[str, Any]], str],
    reader: Callable[[str, dict[str, Any]], Any] | None = None,
    live: bool = False,
) -> None:
    _widgets[kind, name] = Widget(name, kind, to_text, live=live, read=reader)


_builtin("open_file", "ask", _question, _read_existing("file"))
_builtin("directory", "ask", _question, _read_existing("directory"))
_builtin("save_file", "ask", _question, _read_new_path)
_builtin("text", "ask", _question, _read_text)
_builtin("line", "ask", lambda props: str(props.get("prompt", "> ")))
_builtin("choice", "ask", _choice_text, _read_choice)
_builtin("confirm", "ask", lambda props: _question(props, "y/n"), _read_confirm)
_builtin("gauge", "show", _gauge_text, live=True)
_builtin("progress", "show", _progress_text, live=True)
_builtin("value", "show", lambda p: f"{p.get('title', '')}: {p.get('value')}")
_builtin("text", "show", lambda p: str(p.get("text", "")))
_builtin("table", "show", _table_text)
_builtin("image", "show", _image_text)

#: The widgets that come with talkpipe, which every host is expected to know.
BUILTIN_ASKS = tuple(name for kind, name in _widgets if kind == "ask")
BUILTIN_SHOWS = tuple(name for kind, name in _widgets if kind == "show")


# --------------------------------------------------------------------------
# Hosts
# --------------------------------------------------------------------------


class InteractionHost:
    """Where questions are put and displays are drawn.

    Subclass it for a new place to interact (a notebook, a web page) and
    install it with :func:`set_host` in the program that runs the pipeline.
    """

    #: False when nobody is there to answer: :func:`ask` then uses the
    #: question's default, or fails, without calling :meth:`ask`.
    can_ask = True

    def ask(self, request: Ask) -> Any:
        """Put the question, wait, and return the answer. Raise
        :class:`InteractionCancelled` when the user declines."""
        raise NotImplementedError(
            f"{type(self).__name__} cannot put the question "
            f"{request.props.get('label') or request.widget!r}: give it an ask "
            "method, or set can_ask = False so a question is answered by its "
            "key or its default."
        )

    def show(self, update: Show) -> None:
        """Create or update a display. Must not wait for anything."""
        raise NotImplementedError

    def close(self) -> None:
        """Let go of whatever the host holds."""


class TerminalHost(InteractionHost):
    """Questions as typed lines, displays as text, all on standard error so
    standard output stays the pipeline's own."""

    def __init__(self, stdin: TextIO | None = None, stderr: TextIO | None = None):
        self._stdin = stdin
        self._stderr = stderr
        #: A live display's line is on screen, not yet ended with a newline.
        self._live = False
        self._ended_at_exit = False
        self._last: dict[str, str] = {}
        #: The latest text of each live display, drawn together on one line.
        self._lines: dict[str, str] = {}

    @property
    def stdin(self) -> TextIO | None:
        return self._stdin if self._stdin is not None else sys.stdin

    @property
    def stderr(self) -> TextIO:
        return self._stderr if self._stderr is not None else sys.stderr

    @staticmethod
    def _is_terminal(stream: TextIO | None) -> bool:
        try:
            return stream is not None and stream.isatty()
        except ValueError:  # a closed stream
            return False

    @property
    def can_ask(self) -> bool:  # type: ignore[override]  # decided as the run goes
        return self._is_terminal(self.stdin)

    def _write(self, text: str) -> None:
        if self._live:
            self._live = False
            text = "\n" + text
        self.stderr.write(text)
        self.stderr.flush()

    def _read(self, message: str, paths: bool) -> str:
        if paths and self._stdin is None and self._is_terminal(sys.stderr):
            # a path is easier typed with Tab completing it
            from prompt_toolkit import PromptSession
            from prompt_toolkit.completion import PathCompleter
            from prompt_toolkit.output import create_output

            self._write("")
            session: PromptSession[str] = PromptSession(
                output=create_output(stdout=sys.stderr)
            )
            return session.prompt(message, completer=PathCompleter(expanduser=True))
        self._write(message)
        stdin = self.stdin
        line = stdin.readline() if stdin is not None else ""
        if not line:
            raise EOFError
        return line.rstrip("\r\n")

    def ask(self, request: Ask) -> Any:
        widget, props = widget_of(request.widget), request.props
        paths = request.widget in ("open_file", "save_file", "directory")
        while True:
            try:
                text = self._read(widget.to_text(props), paths)
            except (EOFError, KeyboardInterrupt):
                raise _cancelled(request.widget, props) from None
            if not text.strip() and props.get("default") not in (None, ""):
                return props["default"]
            try:
                value = read_answer(request.widget, text, props)
            except ValueError as e:
                self._write(f"{e}\n")
                continue
            if request.widget == "save_file" and os.path.exists(value):
                again = Ask("confirm", {"label": f"{value} exists. Overwrite it?"})
                if not self.ask(again):
                    continue
            return value

    def show(self, update: Show) -> None:
        widget = widget_of(update.widget, "show")
        text = widget.to_text(update.props)
        if widget.live:
            # redrawn in place on a terminal; noise anywhere else
            if self._is_terminal(self.stderr):
                # every live display shares the line, side by side
                self._lines[update.key] = text
                self._draw()
                if not self._ended_at_exit:
                    # the line is ended before the shell's prompt follows it
                    self._ended_at_exit = True
                    atexit.register(self.close)
                    if self._is_terminal(sys.stdout) and not isinstance(
                        sys.stdout, _OutputAboveLiveLine
                    ):
                        # an item printed would land on the end of the line
                        sys.stdout = _OutputAboveLiveLine(self, sys.stdout)
            return
        if not text or (
            "add" not in update.props and self._last.get(update.key) == text
        ):
            return
        self._last[update.key] = text
        self._write(text + "\n")

    def _draw(self) -> None:
        """Draw the live displays' line, in place of what it showed."""
        width = shutil.get_terminal_size().columns - 1
        line = "   ".join(self._lines.values())[:width]
        self.stderr.write(f"\r{line}\x1b[K")
        self.stderr.flush()
        self._live = True

    def close(self) -> None:
        self._write("")
        if isinstance(sys.stdout, _OutputAboveLiveLine) and sys.stdout.host is self:
            sys.stdout = sys.stdout.stream


class _OutputAboveLiveLine:
    """Standard output while a live display's line is on the same terminal.

    The line is erased before the output is written and drawn again below it
    once the output ends a line, so a printed item does not land on the end
    of the line.
    """

    def __init__(self, host: TerminalHost, stream: TextIO) -> None:
        self.host = host
        self.stream = stream
        self._erased = False

    def write(self, text: str) -> int:
        host = self.host
        if text and host._live:
            host.stderr.write("\r\x1b[K")
            host.stderr.flush()
            host._live = False
            self._erased = True
        written = self.stream.write(text)
        if self._erased and text.endswith("\n"):
            self.stream.flush()
            self._erased = False
            host._draw()
        return written

    def __getattr__(self, name: str) -> Any:
        return getattr(self.stream, name)


class SocketHost(InteractionHost):
    """The host of a pipeline that another program started and listens to.

    The program (the Composer) names a local address and a one-time token in
    the environment. Questions and displays go to it as JSON, one message a
    line, and its answers come back the same way. Only data crosses: neither
    side runs anything the other sends.
    """

    def __init__(self, address: str) -> None:
        host, port, token = address.rsplit(":", 2)
        #: One question at a time, held until it is answered; and one message
        #: at a time, so what is shown does not wait for an answer.
        self._lock = threading.Lock()
        self._writing = threading.Lock()
        self._asked = 0
        self._socket = socket.create_connection((host, int(port)), timeout=10)
        self._socket.settimeout(None)
        self._file = self._socket.makefile("rwb")
        self._send({"op": "hello", "v": PROTOCOL, "token": token})
        welcome = self._receive()
        #: The widgets the other side draws itself; the rest go as text.
        self.widgets = set(welcome.get("widgets", ()))

    def _send(self, message: dict[str, Any]) -> None:
        line = json.dumps(message, default=str).encode("utf-8") + b"\n"
        with self._writing:
            self._file.write(line)
            self._file.flush()

    def _receive(self) -> dict[str, Any]:
        line = self._file.readline()
        if not line:
            raise EOFError
        answer = json.loads(line)
        return answer if isinstance(answer, dict) else {}

    def _exchange(self, widget: str, props: dict[str, Any]) -> Any:
        self._asked += 1
        asked = str(self._asked)
        try:
            self._send({"op": "ask", "id": asked, "widget": widget, "props": props})
            while True:
                answer = self._receive()
                if answer.get("op") == "reply" and answer.get("id") == asked:
                    break
        except (OSError, EOFError, ValueError):
            # whoever was listening has gone
            raise _cancelled(widget, props) from None
        if answer.get("cancelled"):
            raise _cancelled(widget, props)
        return answer.get("value")

    def ask(self, request: Ask) -> Any:
        with self._lock:
            if request.widget in self.widgets:
                return self._exchange(request.widget, request.props)
            # not a widget the other side draws: its text form, typed
            label = widget_of(request.widget).to_text(request.props)
            while True:
                text = self._exchange("text", {"label": label.rstrip(": \n")})
                try:
                    return read_answer(request.widget, str(text), request.props)
                except ValueError as e:
                    label = f"{e}\n{widget_of(request.widget).to_text(request.props)}"

    def show(self, update: Show) -> None:
        widget, props = update.widget, update.props
        if widget not in self.widgets:
            text = widget_of(widget, "show").to_text(props)
            widget, props = "text", {"title": props.get("title", ""), "text": text}
        message = {"op": "show", "key": update.key, "widget": widget, "props": props}
        # when nobody is looking any more, the pipeline carries on
        with contextlib.suppress(OSError, ValueError):
            self._send(message)

    def close(self) -> None:
        with contextlib.suppress(OSError):
            self._file.close()
            self._socket.close()


_host: InteractionHost | None = None
_host_lock = threading.Lock()


def get_host() -> InteractionHost:
    """The host in use: the one installed with :func:`set_host`, else the
    program listening at ``TALKPIPE_INTERACT``, else the terminal."""
    global _host
    with _host_lock:
        if _host is None:
            if address := os.environ.get(CHANNEL_VARIABLE, ""):
                try:
                    _host = SocketHost(address)
                except (OSError, EOFError, ValueError) as e:
                    logger.warning(
                        f"Nothing answers at {CHANNEL_VARIABLE}; using the "
                        f"terminal instead: {e}"
                    )
            if _host is None:
                _host = TerminalHost()
        return _host


def set_host(host: InteractionHost | None) -> None:
    """Install ``host`` for this process; ``None`` goes back to choosing one
    the next time it is needed."""
    global _host
    with _host_lock:
        _host = host


# --------------------------------------------------------------------------
# What components call
# --------------------------------------------------------------------------


def ask(
    widget: str, *, key: str | None = None, default: Any = None, **props: Any
) -> Any:
    """Ask the user something and return the answer.

    ``widget`` is the kind of question (``"open_file"``, ``"save_file"``,
    ``"directory"``, ``"text"``, ``"choice"``, ``"confirm"``, or one from
    :func:`register_widget`), ``props`` its properties (``label`` for all of
    them; ``options`` for a choice, a list or a comma-separated string;
    ``format="url"`` for text that must be a web address; ``patterns`` such
    as ``"*.txt *.md"`` for a file).

    The answer is, in this order: the value of the configuration key ``key``
    (``TALKPIPE_<key>`` or ``~/.talkpipe.toml``) when that is set, so a run
    nobody attends can be given its answers; what the user answers; or
    ``default`` when nobody is there to ask. With none of the three it raises
    :class:`NoOneToAsk`. A user who declines raises
    :class:`InteractionCancelled`.
    """
    if widget == "choice" and isinstance(props.get("options"), str):
        # as askChoice takes them
        props["options"] = [o.strip() for o in props["options"].split(",") if o.strip()]
    if key and (preset := get_config().get(key)) not in (None, ""):
        try:
            return read_answer(widget, str(preset), props)
        except ValueError as e:
            raise ValueError(f"The configuration key {key}: {e}") from None
    if default is not None:
        props["default"] = default
    host = get_host()
    if host.can_ask:
        return host.ask(Ask(widget, props))
    if default is not None:
        return default
    how = (
        f"set the configuration key {key} (TALKPIPE_{key} in the environment)"
        if key
        else "give the step a key and set it in the configuration"
    )
    raise NoOneToAsk(
        f"Nobody is here to answer {props.get('label') or widget!r}: this run "
        f"has no terminal. To run it unattended, {how}, or give the step a "
        "default."
    )


def show(key: str, widget: str, **props: Any) -> None:
    """Show the user something, or update what ``key`` already shows.

    ``widget`` is the kind of display: ``"gauge"`` (``value``, ``low``,
    ``high``), ``"progress"`` (``done``, ``total``), ``"value"``, ``"text"``,
    ``"table"`` (``columns`` once, then ``add``: a list of rows to append),
    ``"image"`` (``path`` or base64 ``data``), or one from
    :func:`register_widget`. ``key`` is also its title unless ``title`` says
    otherwise. It never waits and never fails the pipeline.
    """
    props.setdefault("title", key)
    get_host().show(Show(key, widget, props))


_C = TypeVar("_C")


def declare_interaction(kind: Literal["asks", "shows"]) -> Callable[[_C], _C]:
    """Declare that a source or segment asks the user something or shows
    them something, so a tool knows before running it. One that does both
    declares ``"asks"``: that is what a tool needs to know before a run.

    Stack it above ``@segment`` / ``@source``, or put it on a class, as with
    ``declare_io``.
    """

    if kind not in ("asks", "shows"):
        raise ValueError(
            f'declare_interaction takes "asks" or "shows", not {kind!r}. A '
            'component that does both declares "asks".'
        )

    def apply(component: _C) -> _C:
        component.__interaction__ = kind  # type: ignore[attr-defined]  # set on any class
        return component

    return apply


def interaction_of(component: Any) -> str:
    """``"asks"``, ``"shows"``, or ``""`` for a component that does neither."""
    declared = getattr(component, "__interaction__", "")
    return declared if declared in ("asks", "shows") else ""
