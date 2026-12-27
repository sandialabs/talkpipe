"""The plugin surface: loading plugins, the Composer API and extra panes."""

import time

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


def plugins_menu(window):
    [menu] = [a.menu() for a in window.menuBar().actions() if a.text() == "&Plugins"]
    return menu


def test_a_pane_is_a_tab_beside_the_selected_step(window, app):
    composer = window.composer
    window.show()
    dock = composer.add_pane("Assistant", QLabel("hello"))
    second = composer.add_pane("Notes", QLabel("more"))
    app.processEvents()
    assert window.dockWidgetArea(dock) == Qt.DockWidgetArea.RightDockWidgetArea
    assert dock.widget().text() == "hello"
    step = window.docks["Selected step"]
    assert window.tabifiedDockWidgets(step) == [dock, second]
    # the step's form stays the tab in front
    assert not step.visibleRegion().isEmpty()
    assert dock.visibleRegion().isEmpty()
    assert composer.panes() == [dock, second]
    composer.remove_pane(second)
    assert composer.panes() == [dock]
    assert second.toggleViewAction() not in window.view_menu.actions()
    assert second.toggleViewAction() not in plugins_menu(window).actions()


def test_clicking_a_step_brings_its_form_to_the_front(window, app):
    from PySide6.QtCore import QPointF
    from PySide6.QtTest import QTest

    window.show()
    composer = window.composer
    first = composer.add_step("echo", kind="source")
    second = composer.add_step("print", after=first)
    dock = composer.add_pane("Assistant", QLabel("hello"))
    step = window.docks["Selected step"]

    def in_front(panel):
        app.processEvents()
        return not panel.visibleRegion().isEmpty()

    dock.raise_()
    assert in_front(dock)
    # selecting from a plugin (or the keyboard) leaves the plugin's tab alone
    composer.select(second)
    assert in_front(dock)

    item = window.scene.items_by_id[first]
    centre = window.view.mapFromScene(item.sceneBoundingRect().center())
    QTest.mouseClick(window.view.viewport(), Qt.MouseButton.LeftButton, pos=centre)
    assert composer.selected() == first
    assert in_front(step)

    # empty canvas is not a step
    dock.raise_()
    empty = window.view.mapFromScene(QPointF(900, 700))
    QTest.mouseClick(window.view.viewport(), Qt.MouseButton.LeftButton, pos=empty)
    assert in_front(dock)

    # a panel the user closed is not reopened by a click
    step.close()
    QTest.mouseClick(window.view.viewport(), Qt.MouseButton.LeftButton, pos=centre)
    app.processEvents()
    assert step.isHidden()


def test_a_closed_pane_is_shown_again_from_either_menu(window, app):
    window.show()
    dock = window.composer.add_pane("Assistant", QLabel("hello"))
    toggle = dock.toggleViewAction()
    assert toggle in window.view_menu.actions()
    window.composer.add_action("Explain", lambda: None)
    entries = plugins_menu(window).actions()
    # panes first, then the plugins' own entries
    assert [a.text() for a in entries if not a.isSeparator()] == [
        "Assistant",
        "Explain",
    ]
    assert entries[1].isSeparator()
    dock.close()
    app.processEvents()
    assert dock.isHidden()
    assert not toggle.isChecked()
    toggle.trigger()
    app.processEvents()
    assert not dock.isHidden()
    assert dock in window.tabifiedDockWidgets(window.docks["Selected step"])


def test_a_pane_can_have_a_column_of_its_own(window):
    composer = window.composer
    window.show()
    dock = composer.add_pane("Assistant", QLabel("hello"), area="column")
    assert window.dockWidgetArea(dock) == Qt.DockWidgetArea.RightDockWidgetArea
    assert not dock.isHidden()
    # beside the Selected step panel, not tabbed with it
    assert dock not in window.tabifiedDockWidgets(window.docks["Selected step"])
    second = composer.add_pane("Notes", QLabel("more"), area="column")
    assert second in window.tabifiedDockWidgets(dock)


def test_the_window_is_light_whatever_the_desktop_theme(app, window):
    from PySide6.QtGui import QColor, QPalette

    from talkpipe.app.composer.ui import theme

    def lightness(widget, role):
        return widget.palette().color(role).lightness()

    for widget in (window, window.script_view, window.inspector, window.problems):
        assert lightness(widget, QPalette.ColorRole.Text) < 80
        assert lightness(widget, QPalette.ColorRole.WindowText) < 80
        assert lightness(widget, QPalette.ColorRole.Base) > 200

    before = app.palette()
    dark = QPalette(QColor("#202020"))
    app.setPalette(dark)
    try:
        assert app.palette().color(QPalette.ColorRole.WindowText).lightness() > 200
        theme.use_light_colours()
        assert app.palette().color(QPalette.ColorRole.WindowText).lightness() < 80
        assert app.palette().color(QPalette.ColorRole.Base).lightness() > 200
    finally:
        app.setPalette(before)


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
    # asks for this kind of item, or merely takes anything, as the list shades it
    after_text = composer.fits_after(source)
    assert after_text["splitText"]["specific"] is True
    assert after_text["toDict"]["specific"] is False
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
    # the run and the window talk to each other: the window must be free to
    deadline = time.monotonic() + 60
    while composer.is_running() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()
    assert events == [("started", "run"), ("run", 0)]
    assert "hello" in "".join(text)
    assert "hello" in composer.output()
    assert not composer.is_running()
