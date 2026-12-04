"""The plugin surface: loading plugins, the Composer API and extra panes."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel

from talkpipe.app.composer import plugins
from talkpipe.app.composer.api import Composer, WorkflowError
from talkpipe.app.composer.ui.main_window import MainWindow


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def enabled(monkeypatch):
    monkeypatch.delenv(plugins.DISABLE_VARIABLE, raising=False)
    monkeypatch.setattr(plugins, "entry_points", lambda group: [])
    yield
    plugins._registered.clear()


@pytest.fixture
def window(app):
    w = MainWindow()
    w.confirm_discard = False
    yield w
    w.close()
    w.deleteLater()


def problems(window):
    return [window.problems.item(i).text() for i in range(window.problems.count())]


# -- loading ---------------------------------------------------------------


def test_a_registered_plugin_gets_the_composer_and_is_closed(app, enabled):
    seen = []

    class Handle:
        closed = False

        def close(self):
            self.closed = True

    def plugin(composer):
        seen.append(composer)
        return Handle()

    plugins.register("mine", plugin)
    window = MainWindow()
    window.confirm_discard = False
    assert seen == [window.composer]
    assert isinstance(seen[0], Composer)
    [info] = window.plugins
    assert (info.name, info.origin, info.error) == ("mine", "registered", "")
    assert "mine (registered)" in window._plugin_summary()
    window.close()
    assert info.handle.closed
    window.deleteLater()


def test_a_failing_plugin_is_listed_and_the_others_still_start(app, enabled):
    started = []

    def broken(composer):
        raise RuntimeError("no licence")

    plugins.register("broken", broken)
    plugins.register("fine", started.append)
    window = MainWindow()
    window.confirm_discard = False
    assert len(started) == 1
    assert any(
        "Plugin broken failed to start: RuntimeError: no licence" in t
        for t in problems(window)
    )
    assert "broken (registered) [not running]" in window._plugin_summary()
    window.close()
    window.deleteLater()


def test_entry_points_are_loaded_and_a_bad_one_is_reported(monkeypatch):
    class Dist:
        name, version = "some-package", "1.2"

    class Entry:
        def __init__(self, name, target):
            self.name, self.value, self.dist, self._target = name, name, Dist(), target

        def load(self):
            if isinstance(self._target, Exception):
                raise self._target
            return self._target

    def good(composer):
        return None

    entries = [
        Entry("good", good),
        Entry("gone", ImportError("no module")),
        Entry("odd", 3),
    ]
    monkeypatch.setattr(plugins, "entry_points", lambda group: entries)
    found = {info.name: (info, plugin) for info, plugin in plugins.discover()}
    assert found["good"][1] is good
    assert found["good"][0].origin == "some-package 1.2"
    assert "could not be imported: ImportError: no module" in found["gone"][0].error
    assert "is not callable" in found["odd"][0].error


def test_plugins_can_be_switched_off(app, enabled, monkeypatch):
    started = []
    plugins.register("mine", started.append)
    monkeypatch.setenv(plugins.DISABLE_VARIABLE, "1")
    window = MainWindow()
    window.close()
    window.deleteLater()
    window = MainWindow(load_plugins=False)
    window.close()
    window.deleteLater()
    assert started == []


def test_a_plugin_registered_later_starts_on_reload_and_only_once(window, enabled):
    started = []
    plugins.register("late", started.append)
    window.reload_library()
    window.reload_library()
    assert len(started) == 1


# -- panes and actions -----------------------------------------------------


def test_a_pane_goes_in_its_own_column_on_the_right(window):
    composer = window.composer
    window.show()
    dock = composer.add_pane("Assistant", QLabel("hello"))
    assert window.dockWidgetArea(dock) == Qt.DockWidgetArea.RightDockWidgetArea
    assert dock.widget().text() == "hello"
    assert not dock.isHidden()
    # beside the Selected step panel, not tabbed with it
    assert dock not in window.tabifiedDockWidgets(window.docks["Selected step"])
    assert dock.toggleViewAction() in window.view_menu.actions()
    second = composer.add_pane("Notes", QLabel("more"))
    assert second in window.tabifiedDockWidgets(dock)
    assert composer.panes() == [dock, second]
    composer.remove_pane(second)
    assert composer.panes() == [dock]
    assert second.toggleViewAction() not in window.view_menu.actions()


def test_a_pane_can_join_the_left_or_bottom_panels(window):
    left = window.composer.add_pane("Library", QLabel("l"), area="left")
    bottom = window.composer.add_pane("Log", QLabel("b"), area="bottom")
    assert left in window.tabifiedDockWidgets(window.docks["Components"])
    assert bottom in window.tabifiedDockWidgets(window.docks["Workflow"])


def test_an_action_goes_in_a_plugins_menu(window):
    calls = []
    action = window.composer.add_action("Explain", lambda: calls.append(1), "Ctrl+E")
    titles = [a.text() for a in window.menuBar().actions()]
    assert titles.index("&Plugins") == titles.index("&Help") - 1
    action.trigger()
    assert calls == [1]
    window.composer.say("done")
    assert window.statusBar().currentMessage() == "done"


# -- reading and editing ---------------------------------------------------


def test_a_plugin_can_build_and_read_a_workflow(window):
    composer = window.composer
    changes, selections = [], []
    composer.changed.connect(lambda: changes.append(1))
    composer.selection_changed.connect(selections.append)

    source = composer.add_step("echo", "source", params={"data": "1,2"})
    cast = composer.add_step("cast", after=source, params={"cast_type": "int"})
    out = composer.add_step("print", after=cast)
    assert composer.script() == (
        'INPUT FROM echo[data="1,2"]\n| cast[cast_type="int"]\n| print'
    )
    assert changes
    assert selections[-1] == out
    assert composer.selected() == out

    steps = composer.steps()
    assert [s["id"] for s in steps] == [source, cast, out]
    assert steps[1]["inputs"] == [source]
    assert steps[1]["outputs"] == [out]
    assert steps[1]["params"] == {"cast_type": "int"}
    assert (steps[1]["receives"], steps[1]["emits"]) == ("str", "int")
    assert composer.step(cast)["name"] == "cast"
    assert composer.workflow()["nodes"][0]["name"] == "echo"
    assert composer.component("cast").param("cast_type") is not None
    assert composer.component("echo", "source").kind == "source"
    assert {c.kind for c in composer.components()} >= {"source", "segment", "fork"}
    assert composer.fits_after(cast)["scale"]["status"] in ("yes", "possible")
    assert composer.fits_after("nope") == {}


def test_parameters_are_read_as_typed_text_and_cleared_with_none(window):
    composer = window.composer
    source = composer.add_step("echo", "source", params={"data": "a"})
    first = composer.add_step("firstN", after=source)
    composer.set_param(first, "n", "3")  # text, as typed into the form
    assert window.workflow.nodes[first].params == {"n": 3}
    composer.set_params(first, {"n": 2})
    assert "| firstN[n=2]" in composer.script()
    assert window.inspector.editors["n"].text() == "2"  # the form follows
    composer.set_param(first, "n", None)
    assert composer.script().endswith("| firstN")
    composer.set_param(source, "data", "$inbox")
    assert "echo[data=$inbox]" in composer.script()


def test_edits_are_checked_and_can_be_undone(window):
    composer = window.composer
    source = composer.add_step("echo", "source", params={"data": "a"})
    middle = composer.add_step("firstN", after=source)
    last = composer.add_step("print", after=middle)
    with pytest.raises(WorkflowError, match="no segment called 'nope'"):
        composer.add_step("nope")
    with pytest.raises(WorkflowError, match="no step 'n99'"):
        composer.add_step("print", after="n99")
    with pytest.raises(WorkflowError, match="no step 'n99'"):
        composer.set_param("n99", "n", 1)
    with pytest.raises(WorkflowError, match="nothing can be piped into it"):
        composer.link(last, source)

    composer.remove_step(middle)  # the neighbours rejoin, as Delete does
    assert composer.script() == 'INPUT FROM echo[data="a"]\n| print'
    composer.undo()
    assert "| firstN" in composer.script()
    composer.redo()
    composer.unlink(source, last)
    assert composer.step(last)["inputs"] == []
    composer.link(source, last)
    assert composer.step(last)["inputs"] == [source]
    composer.select(None)
    assert composer.selected() is None


def test_a_script_can_be_imported_and_the_canvas_cleared(window):
    composer = window.composer
    composer.import_script('INPUT FROM echo[data="1"] | print', replace=True)
    composer.import_script("INPUT FROM @x | fork(firstN, toList) | print")
    assert [s["kind"] for s in composer.steps()].count("fork") == 1
    assert len(composer.script().split(";")) == 2
    with pytest.raises(WorkflowError):
        composer.import_script("INPUT FROM")
    loop = composer.add_step("Loop", "loop")
    composer.set_param(loop, "times", 4)
    assert "LOOP 4 TIMES" in composer.script()
    composer.remove_step(loop)
    assert "LOOP" not in composer.script()
    composer.tidy()
    composer.clear()
    assert composer.steps() == []
    assert composer.script() == ""
    composer.undo()
    assert len(composer.steps()) == 7


def test_a_run_is_reported_through_signals(window, app):
    composer = window.composer
    events, text = [], []
    composer.run_started.connect(lambda mode: events.append(("started", mode)))
    composer.run_finished.connect(lambda mode, code: events.append((mode, code)))
    composer.run_output.connect(text.append)
    composer.import_script('INPUT FROM echo[data="hello"] | print', replace=True)
    composer.run()
    assert composer.is_running()
    assert window.runner.process.waitForFinished(60000)
    app.processEvents()
    assert events == [("started", "run"), ("run", 0)]
    assert "hello" in "".join(text)
    assert "hello" in composer.output()
    assert not composer.is_running()
