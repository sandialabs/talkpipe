"""Asking and showing: the terminal host, the socket host, and the sources
and segments built on them."""

import io
import json
import socket
import sys
import threading

import pytest

from talkpipe import catalog
from talkpipe.chatterlang import compiler
from talkpipe.pipe import interact, interactive
from talkpipe.pipe import io as pipe_io
from talkpipe.pipe.interact import Ask, InteractionCancelled, Show


class Terminal(io.StringIO):
    def isatty(self):
        return True


class FakeHost(interact.InteractionHost):
    """Answers from a list and records everything."""

    def __init__(self, answers=()):
        self.answers = list(answers)
        self.asked = []
        self.shown = []

    def ask(self, request):
        self.asked.append(request)
        if not self.answers:
            raise InteractionCancelled
        return self.answers.pop(0)

    def show(self, update):
        self.shown.append(update)


@pytest.fixture
def host():
    fake = FakeHost()
    interact.set_host(fake)
    yield fake
    interact.set_host(None)


def terminal(typed, stderr=None):
    return interact.TerminalHost(Terminal(typed), stderr or io.StringIO())


def test_terminal_asks_again_until_the_answer_will_do(tmp_path):
    existing = tmp_path / "in.txt"
    existing.write_text("x")
    said = io.StringIO()
    host = terminal(f"{tmp_path / 'missing'}\n{existing}\n", said)
    assert host.ask(Ask("open_file", {"label": "Report"})) == str(existing)
    assert "Report: " in said.getvalue()
    assert "There is no file" in said.getvalue()


def test_terminal_answers(tmp_path):
    assert terminal("\n").ask(Ask("text", {"default": "kept"})) == "kept"
    assert terminal("nope\nhttps://a.example/x\n").ask(
        Ask("text", {"format": "url"})
    ) == ("https://a.example/x")
    options = {"options": ["red", "green"]}
    assert terminal("7\n2\n").ask(Ask("choice", options)) == "green"
    assert terminal("red\n").ask(Ask("choice", options)) == "red"
    assert terminal("maybe\ny\n").ask(Ask("confirm", {})) is True
    assert terminal(f"{tmp_path}\n").ask(Ask("directory", {})) == str(tmp_path)
    with pytest.raises(InteractionCancelled):  # Ctrl+D
        terminal("").ask(Ask("text", {}))


def test_terminal_confirms_before_overwriting(tmp_path):
    taken, free = tmp_path / "taken.txt", tmp_path / "free.txt"
    taken.write_text("x")
    host = terminal(f"{taken}\nn\n{free}\n")
    assert host.ask(Ask("save_file", {})) == str(free)
    assert terminal(f"{taken}\ny\n").ask(Ask("save_file", {})) == str(taken)


def test_terminal_shows_text_and_redraws_a_gauge_only_on_a_terminal():
    piped = io.StringIO()
    host = interact.TerminalHost(io.StringIO(), piped)
    host.show(Show("Load", "gauge", {"title": "Load", "value": 0.5}))
    host.show(Show("Count", "value", {"title": "Count", "value": 3}))
    host.show(Show("Count", "value", {"title": "Count", "value": 3}))  # unchanged
    host.show(Show("T", "table", {"columns": ["a", "b"], "add": [[1, 2]]}))
    host.show(Show("T", "table", {"add": [[1, 2]]}))
    assert piped.getvalue() == "Count: 3\na | b\n1 | 2\n1 | 2\n"
    screen = Terminal()
    host = interact.TerminalHost(io.StringIO(), screen)
    host.show(Show("Load", "gauge", {"title": "Load", "value": 0.5}))
    host.show(Show("Done", "text", {"text": "finished"}))
    assert screen.getvalue() == "\rLoad [##########..........] 0.5\x1b[K\nfinished\n"


def test_live_displays_share_the_terminal_line(monkeypatch):
    monkeypatch.setenv("COLUMNS", "200")
    screen = Terminal()
    host = interact.TerminalHost(io.StringIO(), screen)
    host.show(Show("Done", "progress", {"title": "Done", "done": 1, "total": 4}))
    host.show(Show("Load", "gauge", {"title": "Load", "value": 0.5}))
    host.show(Show("Done", "progress", {"title": "Done", "done": 2, "total": 4}))
    # the progress count is not overwritten by the gauge
    assert screen.getvalue().rsplit("\r", 1)[-1] == (
        "Done: 2 of 4   Load [##########..........] 0.5\x1b[K"
    )


def test_output_goes_above_a_live_line_on_the_same_terminal(monkeypatch):
    monkeypatch.setenv("COLUMNS", "200")
    out, screen = Terminal(), Terminal()
    monkeypatch.setattr("sys.stdout", out)
    host = interact.TerminalHost(io.StringIO(), screen)
    host.show(Show("Done", "progress", {"title": "Done", "done": 1, "total": 5}))
    print("1")
    # the line is erased before the item is printed, and drawn again below it
    assert out.getvalue() == "1\n"
    assert screen.getvalue() == "\rDone: 1 of 5\x1b[K\r\x1b[K\rDone: 1 of 5\x1b[K"
    host.close()
    assert sys.stdout is out


def test_a_cancelled_question_names_itself():
    with pytest.raises(InteractionCancelled, match="'Name' was not answered"):
        terminal("").ask(Ask("text", {"label": "Name"}))


def test_choice_options_may_be_a_comma_separated_string(monkeypatch, host):
    host.answers = ["green"]
    assert interact.ask("choice", label="Pick", options="red, green") == "green"
    assert host.asked[0].props["options"] == ["red", "green"]
    monkeypatch.setattr(interact, "get_config", lambda: {"colour": "2"})
    assert interact.ask("choice", key="colour", options="red,green") == "green"


def test_declarations_and_hosts_say_what_is_wrong():
    with pytest.raises(ValueError, match='"asks" or "shows"'):
        interact.declare_interaction("ask")  # type: ignore[arg-type]

    class ShowsOnly(interact.InteractionHost):
        def show(self, update):
            pass

    with pytest.raises(NotImplementedError, match="ShowsOnly cannot put"):
        ShowsOnly().ask(Ask("text", {"label": "Name"}))


def test_an_answer_comes_from_the_key_then_the_user_then_the_default(monkeypatch, host):
    monkeypatch.setattr(interact, "get_config", lambda: {"colour": "2"})
    options = ["red", "green"]
    assert interact.ask("choice", key="colour", options=options) == "green"
    assert host.asked == []  # a preset answer asks nobody
    host.answers = ["red"]
    assert interact.ask("choice", key="other", default="green", options=options) == (
        "red"
    )
    assert host.asked[0].props["default"] == "green"
    host.can_ask = False
    assert interact.ask("text", default="fallback") == "fallback"
    with pytest.raises(interact.NoOneToAsk, match="TALKPIPE_other"):
        interact.ask("text", key="other", label="Name")
    monkeypatch.setattr(interact, "get_config", lambda: {"colour": "9"})
    with pytest.raises(
        ValueError,
        match="configuration key colour: '9' is not a choice: type one of red, green",
    ):
        interact.ask("choice", key="colour", options=options)


def test_nobody_answers_without_a_terminal():
    assert not interact.TerminalHost(io.StringIO(), io.StringIO()).can_ask


def test_a_new_widget_works_in_every_host(host):
    interact.register_widget(
        "year", "ask", lambda props: f"{props['label']} (YYYY): ", parse=int
    )
    said = io.StringIO()
    assert terminal("soon\n2031\n", said).ask(Ask("year", {"label": "When"})) == 2031
    assert "When (YYYY): " in said.getvalue()
    # one nobody registered is still shown, as its properties
    piped = io.StringIO()
    interact.TerminalHost(io.StringIO(), piped).show(
        Show("Dial", "dial", {"title": "Dial", "angle": 30})
    )
    assert piped.getvalue() == "Dial: angle=30\n"


def test_a_built_in_question_can_be_given_a_parser_of_ones_own(monkeypatch):
    monkeypatch.setitem(interact._widgets, ("ask", "text"), interact.widget_of("text"))
    assert interact.read_answer("text", "quiet", {}) == "quiet"
    interact.register_widget("text", "ask", lambda props: "> ", parse=str.upper)
    assert interact.read_answer("text", "quiet", {}) == "QUIET"


def test_the_built_in_widgets_are_listed_by_kind():
    assert interact.BUILTIN_ASKS == (
        "open_file",
        "directory",
        "save_file",
        "text",
        "line",
        "choice",
        "confirm",
    )
    assert interact.BUILTIN_SHOWS == (
        "gauge",
        "progress",
        "value",
        "text",
        "table",
        "image",
    )


class Listener:
    """The other end of a SocketHost: what the Composer is to a run."""

    def __init__(self, replies, widgets=("text", "gauge")):
        self.received = []
        self.server = socket.create_server(("127.0.0.1", 0))
        self.address = f"127.0.0.1:{self.server.getsockname()[1]}:secret"
        self.thread = threading.Thread(
            target=self._serve, args=(list(replies), widgets), daemon=True
        )
        self.thread.start()

    def _serve(self, replies, widgets):
        connection, _ = self.server.accept()
        with connection, connection.makefile("rwb") as f:
            for line in f:
                message = json.loads(line)
                self.received.append(message)
                answer = None
                if message["op"] == "hello":
                    answer = {"op": "welcome", "widgets": list(widgets)}
                elif message["op"] == "ask":
                    answer = {"op": "reply", "id": message["id"], **replies.pop(0)}
                if answer:
                    f.write(json.dumps(answer).encode() + b"\n")
                    f.flush()


def test_socket_host_asks_and_shows_over_the_channel(monkeypatch):
    listener = Listener([{"value": "typed"}, {"cancelled": True}])
    monkeypatch.setenv(interact.CHANNEL_VARIABLE, listener.address)
    interact.set_host(None)
    try:
        assert interact.ask("text", label="Name") == "typed"
        interact.show("Load", "gauge", value=0.25)
        with pytest.raises(InteractionCancelled):
            interact.ask("text")
    finally:
        interact.get_host().close()
        interact.set_host(None)
    listener.thread.join(5)
    hello, asked, shown, _ = listener.received
    assert hello == {"op": "hello", "v": 1, "token": "secret"}
    assert (asked["widget"], asked["props"]) == ("text", {"label": "Name"})
    assert shown == {
        "op": "show",
        "key": "Load",
        "widget": "gauge",
        "props": {"value": 0.25, "title": "Load"},
    }


def test_socket_host_sends_a_widget_the_other_side_lacks_as_text():
    interact.register_widget(
        "year", "ask", lambda props: f"{props['label']} (YYYY): ", parse=int
    )
    listener = Listener([{"value": "soon"}, {"value": "2031"}])
    host = interact.SocketHost(listener.address)
    assert host.ask(Ask("year", {"label": "When"})) == 2031
    host.show(Show("T", "table", {"title": "T", "columns": ["a"], "add": [[1]]}))
    host.close()
    listener.thread.join(5)
    _, first, again, shown = listener.received
    assert (first["widget"], first["props"]["label"]) == ("text", "When (YYYY)")
    assert again["props"]["label"].startswith("invalid literal")
    assert (shown["widget"], shown["props"]["text"]) == ("text", "a\n1")


def test_a_host_that_is_gone_falls_back_to_the_terminal(monkeypatch):
    monkeypatch.setenv(interact.CHANNEL_VARIABLE, "127.0.0.1:1:secret")
    interact.set_host(None)
    try:
        assert isinstance(interact.get_host(), interact.TerminalHost)
    finally:
        interact.set_host(None)


def test_asking_sources_emit_the_answer_or_nothing(host, tmp_path):
    host.answers = ["/tmp/a.txt", "https://a.example", "hello", "green"]
    assert list(interactive.askFile(label="Report", patterns="*.txt")()) == [
        "/tmp/a.txt"
    ]
    assert list(interactive.askUrl()()) == ["https://a.example"]
    assert list(interactive.askText()()) == ["hello"]
    assert list(interactive.askChoice(options="red, green")()) == ["green"]
    widgets = [(a.widget, a.props.get("label")) for a in host.asked]
    assert widgets == [
        ("open_file", "Report"),
        ("text", "Web address"),
        ("text", "Text"),
        ("choice", "Choose one"),
    ]
    assert host.asked[0].props["patterns"] == "*.txt"
    assert host.asked[1].props["format"] == "url"
    assert host.asked[3].props["options"] == ["red", "green"]
    assert list(interactive.askFile(directory=True)()) == []  # cancelled
    assert host.asked[-1].widget == "directory"


def test_showing_segments_pass_items_on(host, tmp_path):
    items = [{"name": "a", "score": 0.2}, {"name": "b", "score": 0.9}]
    assert list(interactive.showGauge(field="score", high=2, title="Score")(items)) == (
        items
    )
    assert [(s.key, s.widget, s.props["value"]) for s in host.shown] == [
        ("Score", "gauge", 0.2),
        ("Score", "gauge", 0.9),
    ]
    assert host.shown[0].props["high"] == 2
    host.shown.clear()
    assert list(interactive.showProgress(total=2)(items)) == items
    assert [s.props["done"] for s in host.shown] == [0, 1, 2]
    host.shown.clear()
    assert list(interactive.showTable(field_list="name")(items)) == items
    assert list(interactive.showTable()([3])) == [3]
    assert [s.props.get("columns") for s in host.shown] == [
        ["name"],
        None,
        None,
        ["item"],
        None,
    ]
    assert [s.props["add"] for s in host.shown] == [[], [["a"]], [["b"]], [], [[3]]]
    host.shown.clear()
    picture = tmp_path / "p.png"
    assert list(interactive.showImage()([str(picture), b"abc"])) == [
        str(picture),
        b"abc",
    ]
    assert host.shown[0].props["path"] == str(picture)
    assert host.shown[1].props["data"] == "YWJj"
    with pytest.raises(TypeError, match="showImage needs"):
        list(interactive.showImage()([3]))


def test_save_as_asks_when_the_first_item_arrives(host, tmp_path):
    target = tmp_path / "out.txt"
    assert list(interactive.saveAs()([])) == []
    assert host.asked == []  # nothing to save, nothing asked
    host.answers = [str(target)]
    assert list(interactive.saveAs(label="Where")(["a", 2])) == ["a", 2]
    assert target.read_text() == "a\n2\n"
    assert (host.asked[0].widget, host.asked[0].props["label"]) == (
        "save_file",
        "Where",
    )
    assert list(interactive.saveAs()(["a"])) == []  # cancelled: the run ends


def test_the_components_run_from_chatterlang(host):
    host.answers = ["0.5"]
    script = 'INPUT FROM askText | cast[cast_type="float"] | showProgress | showGauge[title="G"]'
    assert list(compiler.compile(script)()) == [0.5]
    assert [s.widget for s in host.shown] == ["progress", "progress", "gauge"]


def test_prompt_asks_its_lines_of_a_host_that_is_not_a_terminal(host):
    host.answers = ["first", "second"]
    prompt = pipe_io.Prompt()
    assert prompt.session is None
    assert list(prompt()) == ["first", "second"]  # then End input cancels
    assert {a.widget for a in host.asked} == {"line"}


def test_the_catalog_says_which_components_interact():
    assert catalog.signature_of("askFile", "source").interacts == "asks"
    assert catalog.signature_of("showGauge").to_dict()["interacts"] == "shows"
    assert catalog.signature_of("print").interacts == ""
    asking = {s.name for s in catalog.sources() if s.interacts == "asks"}
    assert {"prompt", "askFile", "askUrl", "askText", "askChoice"} <= asking
    formats = {p["name"]: p["format"] for p in catalog.parameters_of("saveAs")}
    assert formats["default"] == "path"
    assert formats["label"] == ""
    assert catalog.parameters_of("askUrl", "source")[-1]["format"] == "url"
    assert catalog.parameters_of("writeString")[0]["format"] == "path"
    # an optional path reads like any optional text; its format is apart
    default = catalog.parameters_of("askFile", "source")[-1]
    assert (default["annotation"], default["format"]) == ("str | None", "path")
