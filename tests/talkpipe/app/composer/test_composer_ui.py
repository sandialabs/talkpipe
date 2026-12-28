"""The window, driven without a display."""

import json
import os
from pathlib import Path

import pytest
from PySide6.QtCore import (
    QEvent,
    QEventLoop,
    QMimeData,
    QPoint,
    QPointF,
    Qt,
    QTimer,
    QUrl,
)
from PySide6.QtGui import QColor, QDropEvent, QPainter, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QInputDialog,
    QLabel,
    QMessageBox,
)

from talkpipe.app.composer import components
from talkpipe.app.composer.app import main
from talkpipe.app.composer.model import Workflow, WorkflowError
from talkpipe.app.composer.purposes import title_of
from talkpipe.app.composer.script import Reference
from talkpipe.app.composer.ui.canvas import NODE_HEIGHT, NODE_WIDTH
from talkpipe.app.composer.ui.main_window import MainWindow
from talkpipe.app.composer.ui.palette import HELP_HINT


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app):
    w = MainWindow()
    w.confirm_discard = False
    yield w
    w.close()
    w.deleteLater()


def chain(window, *names):
    """A source followed by segments, each added after the previous one."""
    scene = window.scene
    previous = scene.add_component("source", names[0])
    nodes = [previous]
    for name in names[1:]:
        previous = scene.add_component("segment", name, None, previous.id)
        nodes.append(previous)
    return nodes


def wait_for_runner(window, timeout_ms=60000):
    loop = QEventLoop()
    window.runner.finished.connect(lambda *_: loop.quit())
    QTimer.singleShot(timeout_ms, loop.quit)
    if window.runner.is_running():
        loop.exec()


def wait_until(condition, timeout_ms=60000):
    """Let the window work until ``condition()`` holds."""
    loop = QEventLoop()
    poll = QTimer()
    poll.timeout.connect(lambda: condition() and loop.quit())
    poll.start(20)
    QTimer.singleShot(timeout_ms, loop.quit)
    if not condition():
        loop.exec()
    poll.stop()
    assert condition()


def test_adding_steps_builds_the_script(window):
    source, to_dict, out = chain(window, "echo", "toDict", "print")
    source.params["data"] = "a,b"
    to_dict.params["field_list"] = "_:text"
    window.refresh()
    assert window.script_view.toPlainText() == (
        'INPUT FROM echo[data="a,b"]\n| toDict[field_list="_:text"]\n| print'
    )
    assert window.dirty
    assert "*" in window.windowTitle()
    assert window.scene.selected_node() is out


def test_dropping_a_segment_near_a_step_attaches_it(window):
    source = window.scene.add_component("source", "echo", QPointF(40, 40))
    window.scene.drop_component("segment", "print", QPointF(40 + NODE_WIDTH + 60, 70))
    (added,) = [n for n in window.workflow.nodes.values() if n.name == "print"]
    assert window.workflow.upstream_of(added.id) == source.id
    # far away: a pipeline of its own
    window.scene.drop_component("segment", "firstN", QPointF(1500, 900))
    (alone,) = [n for n in window.workflow.nodes.values() if n.name == "firstN"]
    assert window.workflow.upstream_of(alone.id) is None
    # a source never attaches
    window.scene.drop_component("source", "echo", QPointF(60, 60))
    assert len(window.workflow.chains()) == 3


def test_dropping_between_two_steps_inserts(window):
    source, out = chain(window, "echo", "print")
    window.scene.add_component("segment", "firstN", None, source.id)
    names = [n.name for n in window.workflow.chains()[0]]
    assert names == ["echo", "firstN", "print"]
    assert window.scene.items_by_id[out.id].pos().x() > 2 * NODE_WIDTH


def test_links_can_be_made_and_refused(window):
    source = window.scene.add_component("source", "echo")
    other = window.scene.add_component("source", "echo")
    seg = window.scene.add_component("segment", "print")
    said = []
    window.scene.message.connect(said.append)
    assert window.scene.connect_nodes(source.id, seg.id)
    assert not window.scene.connect_nodes(seg.id, other.id)
    assert "source" in said[0]
    window.scene.select(seg.id)
    window.scene.delete_selection()
    assert seg.id not in window.workflow.nodes
    assert window.workflow.links == []


def test_editing_a_parameter_updates_the_script(window):
    (source,) = chain(window, "echo")
    assert window.inspector.node is source
    window.inspector.set_value("data", "x,y")
    window.inspector.set_value("n", "2")
    assert source.params == {"data": "x,y", "n": 2}
    assert 'echo[data="x,y", n=2]' in window.script_view.toPlainText()
    window.inspector.set_value("n", "")
    assert "n" not in source.params


def test_boolean_parameters_use_a_choice(window):
    _, prompt = chain(window, "echo", "llmPrompt")
    window.inspector.set_value("multi_turn", "False")
    assert prompt.params["multi_turn"] is False
    window.inspector.set_value("multi_turn", "nonsense")  # back to default
    assert "multi_turn" not in prompt.params


def test_nothing_selected_is_an_empty_inspector(window):
    chain(window, "echo")
    window.scene.clearSelection()
    assert window.inspector.node is None
    assert "Nothing selected" in window.inspector.title.text()


def test_save_and_open_round_trip(window, tmp_path):
    source, _ = chain(window, "echo", "print")
    source.params["data"] = "a"
    window.refresh()
    before = window.script.text
    target = tmp_path / "flow.tpflow"
    window.save_to(target)
    assert not window.dirty
    assert json.loads(target.read_text())["format"] == 1
    window.new_workflow()
    assert window.script.text == ""
    window.load(target)
    assert window.script.text == before
    assert "flow.tpflow" in window.windowTitle()
    window.export_script(tmp_path / "flow.script")
    assert (tmp_path / "flow.script").read_text().strip() == before
    (tmp_path / "bad.tpflow").write_text("not json")
    with pytest.raises(WorkflowError):
        window.load(tmp_path / "bad.tpflow")


def test_an_unknown_component_is_a_problem_not_a_crash(app):
    w = Workflow()
    w.add("noSuchSegment", "segment")
    window = MainWindow(w)
    window.confirm_discard = False
    assert window.problems.count() == 1
    assert "noSuchSegment" in window.problems.item(0).text()
    window.problems.itemClicked.emit(window.problems.item(0))
    assert window.scene.selected_node().name == "noSuchSegment"
    window.close()


def test_output_of_a_replaced_workflow_is_cleared(window, tmp_path):
    window.output.setPlainText("output of the old workflow")
    window.import_script('INPUT FROM echo[data="a"] | print', replace=False)
    assert window.output.toPlainText() == "output of the old workflow"
    window.import_script('INPUT FROM echo[data="b"] | print', replace=True)
    assert window.output.toPlainText() == ""
    saved = tmp_path / "flow.tpflow"
    window.save_to(saved)
    window.output.setPlainText("old")
    window.load(saved)
    assert window.output.toPlainText() == ""
    window.output.setPlainText("old")
    window.new_workflow()
    assert window.output.toPlainText() == ""


def test_run_streams_the_output(window):
    source, _ = chain(window, "echo", "print")
    source.params["data"] = "alpha,beta"
    window.refresh()
    window.run()
    assert not window.run_action.isEnabled()
    wait_for_runner(window)
    assert "alpha" in window.output.toPlainText()
    assert "beta" in window.output.toPlainText()
    assert window.run_action.isEnabled()


def test_a_workflow_starting_with_a_segment_reads_the_input_box(window):
    window.scene.add_component("segment", "print")
    assert window.needs_input()
    window.input_box.setPlainText("one\ntwo")
    window.run()
    wait_for_runner(window)
    assert "one" in window.output.toPlainText()
    assert "two" in window.output.toPlainText()


def test_serving_needs_one_pipeline_that_starts_with_a_segment(window):
    assert "nothing to serve" in window.serve_problem()
    chain(window, "echo", "print")
    assert "start with a segment" in window.serve_problem()
    window.new_workflow()
    window.scene.add_component("segment", "print")
    assert window.serve_problem() is None
    window.scene.add_component("segment", "firstN", QPointF(900, 900))
    assert "single pipeline" in window.serve_problem()


def test_tidy_lines_chains_up(window):
    a, b = chain(window, "echo", "print")
    window.scene.items_by_id[b.id].setPos(900, 700)
    window.scene.tidy()
    assert (a.y, b.y) == (40, 40)
    assert b.x > a.x


def test_palette_marks_what_fits_after_the_selected_step(window):
    chain(window, "echo", "readFile")
    picker = window.picker
    assert picker.fit_of(window.library[("segment", "llmPrompt")]).status == "yes"
    assert picker.fit_of(window.library[("segment", "scale")]).status == "no"
    assert picker.fit_of(window.library[("segment", "lambda")]).status == "unknown"
    assert "After <b>Read each file</b>" in picker.context.text()
    shown = picker.visible_names("segment")
    # in one group: fitting first, though the list by itself has concat earlier
    assert shown.index("shingleText") < shown.index("concat")
    picker.only_fitting.setChecked(True)
    assert "scale" not in picker.visible_names("segment")
    assert "llmPrompt" in picker.visible_names("segment")
    picker.search.setText("prompt")
    assert "print" not in picker.visible_names("segment")
    # with nothing selected the list is about the last step of the pipeline
    window.scene.clearSelection()
    assert picker.fit_of(window.library[("segment", "scale")]).status == "no"
    assert "After <b>Read each file</b> (the last step, as none is selected)" in (
        picker.context.text()
    )


def test_dragging_shows_the_fit_on_the_step_it_would_attach_to(window):
    source = window.scene.add_component("source", "echo", QPointF(40, 40))
    item = window.scene.items_by_id[source.id]
    near = QPointF(40 + NODE_WIDTH + 30, 40 + NODE_HEIGHT / 2)
    window.scene.drag_over("segment", "scale", near)
    assert item.drop_hint == "no"
    window.scene.drag_over("segment", "llmPrompt", near)
    assert item.drop_hint == "yes"
    window.scene.drag_over("segment", "llmPrompt", QPointF(2000, 2000))
    assert item.drop_hint is None


def test_an_attached_segment_is_pointed_at_the_content(window):
    _, _, prompt = chain(window, "echo", "readFile", "llmPrompt")
    # one file after another: the model is not to remember the one before
    assert prompt.params == {"field": "content", "multi_turn": False}
    assert 'llmPrompt[multi_turn=False, field="content"]' in window.script.text
    assert window.inspector.editors["field"].text() == "content"
    assert not window.inspector.suggest.isVisibleTo(window.inspector)


def test_a_mismatch_is_shown_on_the_step_and_listed(window):
    source, prompt = chain(window, "echo", "llmPrompt")
    source.params["data"] = "a"  # echo's required parameter: not the point here
    window.inspector.set_value("set_as", "answer")
    item = window.scene.items_by_id[prompt.id]
    assert item.severity == "mismatch"
    assert window.problems.count() == 1
    assert "set_as" in window.inspector.issues.text()
    assert "Problems (1)" in window.tabs.tabText(2)
    window.inspector.set_value("set_as", "")
    assert item.severity is None
    assert window.problems.count() == 0


def test_the_inspector_says_what_flows_in_and_out(window):
    _, read = chain(window, "echo", "readFile")
    text = window.inspector.types.text()
    assert "Receives" in text
    assert "ExtractionResult" in text
    assert window.scene.items_by_id[read.id].emits.startswith("ExtractionResult")


def test_a_cleared_suggestion_is_offered_again(window):
    _, _, prompt = chain(window, "echo", "readFile", "llmPrompt")
    window.inspector.set_value("field", "")
    assert "field" not in prompt.params
    assert window.inspector.suggest.isVisibleTo(window.inspector)
    assert 'field="content"' in window.inspector.suggest.text()
    window.inspector.suggest.click()
    assert prompt.params["field"] == "content"


def test_clicking_a_component_shows_its_help_before_it_is_used(window):
    picker = window.picker
    # the hint is whole, not a placeholder Qt cuts off after one line
    assert picker.help.toPlainText() == HELP_HINT
    picker.show_component("segment", "llmPrompt")
    text = picker.help.toPlainText()
    assert "llmPrompt" in text
    assert HELP_HINT not in text
    # the docstring's opening line is the summary: it is shown once
    assert text.count(window.library[("segment", "llmPrompt")].summary) == 1
    assert "Parameters" in text
    assert "system_prompt" in text
    assert "temperature" in text
    assert window.workflow.nodes == {}  # reading is not adding
    picker.show_component("source", "echo")
    assert "data" in picker.help.toPlainText()
    assert "llmPrompt" not in picker.help.toPlainText()


def test_a_pasted_script_becomes_steps(window):
    window.import_script('INPUT FROM echo[data="a,b"] | firstN[n=1] | print')
    assert [n.name for n in window.workflow.chains()[0]] == ["echo", "firstN", "print"]
    assert len(window.scene.items_by_id) == 3
    assert len(window.scene.links) == 2
    assert window.dirty
    assert window.scene.selected_node().name == "echo"
    window.import_script("| print", replace=False)
    assert len(window.workflow.chains()) == 2
    window.import_script("| print")
    assert len(window.workflow.chains()) == 1


def test_the_paste_dialog_reports_what_it_cannot_draw(window, app):
    window.paste_dialog("INPUT FROM echo -> later; later -> print")
    dialog = window._paste_dialog
    ok = dialog.buttons.button(dialog.buttons.StandardButton.Ok)
    ok.click()
    assert dialog.isVisible()
    assert "named fork (-> later)" in dialog.problem.text()
    assert window.workflow.nodes == {}
    dialog.editor.setPlainText("INPUT FROM echo | print")
    ok.click()
    assert not dialog.isVisible()
    assert len(window.workflow.nodes) == 2


def test_the_prompt_source_takes_typed_lines(window, app):
    chain(window, "prompt", "print")
    assert window.has_prompt()
    assert not window.prompt_row.isHidden()
    assert window.input_box.isHidden()
    assert not window.prompt_line.isEnabled()
    window.run()
    for line in ("first line", "second line"):
        # the run asks for each line when it is ready for it
        wait_until(lambda: window.runner.interactive)
        assert window.prompt_line.isEnabled()
        window.prompt_line.setText(line)
        window.send_prompt_line()
        assert not window.prompt_line.isEnabled()
    wait_until(lambda: window.runner.interactive)
    window.end_prompt_input()
    wait_for_runner(window)
    assert "Waiting for input" in window.output.toPlainText()
    lines = window.output.toPlainText().splitlines()
    # each line is echoed as typed ("> ...") and then printed by the pipeline
    assert lines.count("first line") == 1
    assert lines.count("> second line") == 1
    assert lines.count("second line") == 1
    assert "\x1b" not in window.output.toPlainText()
    assert not window.prompt_line.isEnabled()
    assert window.run_action.isEnabled()


def test_a_run_asks_in_dialogs_and_shows_on_the_dashboard(window, monkeypatch):
    asked = []

    def pick(parent, title, label, options, current, editable):
        asked.append((label, list(options)))
        return "0.75", True

    monkeypatch.setattr(QInputDialog, "getItem", pick)
    window.import_script(
        'INPUT FROM askChoice[options="0.25,0.75", label="How full"]'
        ' | cast[cast_type="float"] | showProgress[total=1] | showGauge | showTable | print'
    )
    assert window.asking_note().startswith("askChoice asks the user")
    window.run()
    wait_for_runner(window)
    assert asked == [("How full", ["0.25", "0.75"])]
    assert "0.75" in window.output.toPlainText()
    board = window.tab.dashboard
    board.flush()
    assert set(board.shown) == {"Progress", "Gauge", "Table"}
    assert board.shown["Gauge"][1].value() == 750
    assert board.shown["Progress"][1].count.text() == "1 of 1"
    table = board.shown["Table"][1]
    assert (table.rowCount(), table.item(0, 0).text()) == (1, "0.75")
    assert window.tabs.currentWidget() is window.dashboards
    assert board.empty.isHidden()
    # the next run starts with an empty dashboard; a cancelled question
    # ends the source without a failure
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a: ("", False))
    window.run()
    wait_for_runner(window)
    board.flush()
    assert set(board.shown) == {"Progress"}  # nothing passed: it stays at 0
    assert board.shown["Progress"][1].count.text() == "0 of 1"
    assert "exit code" not in window.output.toPlainText()


def test_the_dashboard_keeps_the_latest_value_and_every_row(window):
    board = window.tab.dashboard
    board.show_update("G", "gauge", {"value": 1, "high": 4})
    board.show_update("G", "gauge", {"value": 3, "high": 4})
    board.show_update("T", "table", {"columns": ["a"], "add": []})
    board.show_update("T", "table", {"add": [[1]]})
    board.show_update("T", "table", {"add": [[2]]})
    board.show_update("Odd", "dial", {"text": "as text"})
    assert board.shown == {}  # drawn at the next redraw, not per update
    board.flush()
    assert board.shown["G"][1].value() == 750
    assert board.shown["T"][1].rowCount() == 2
    assert board.shown["T"][1].horizontalHeaderItem(0).text() == "a"
    assert board.shown["Odd"][1].text() == "as text"
    board.clear()
    assert board.shown == {}


def test_a_table_keeps_its_last_rows_and_leaves_the_rows_sent_alone(window):
    from talkpipe.app.composer.ui.interaction import TABLE_ROWS

    board = window.tab.dashboard
    first = [[0], [1], [2]]
    board.show_update("T", "table", {"columns": ["n"], "add": first})
    board.show_update("T", "table", {"add": [[n] for n in range(3, TABLE_ROWS + 5)]})
    assert first == [[0], [1], [2]]
    board.flush()
    table = board.shown["T"][1]
    assert table.rowCount() == TABLE_ROWS
    assert table.item(0, 0).text() == "5"
    assert table.item(TABLE_ROWS - 1, 0).text() == str(TABLE_ROWS + 4)
    board.show_update("T", "table", {"add": [["last"]]})
    board.flush()
    assert table.rowCount() == TABLE_ROWS
    assert table.item(TABLE_ROWS - 1, 0).text() == "last"


def test_a_link_follows_its_steps_and_shows_its_selection(window):
    from talkpipe.app.composer.ui import theme

    source, out = chain(window, "echo", "print")
    link = window.scene.links[(source.id, out.id)]
    step = window.scene.items_by_id[out.id]
    step.setPos(step.pos() + QPointF(200, 80))
    end = link.path().pointAtPercent(1)
    assert (round(end.x()), round(end.y())) == (
        round(step.in_port().x()),
        round(step.in_port().y()),
    )
    link.setSelected(True)
    assert link.pen().color() == QColor(theme.SELECTION_COLOUR)
    link.setSelected(False)
    assert link.pen().color() != QColor(theme.SELECTION_COLOUR)


def test_a_path_parameter_is_chosen_or_asked_at_each_run(window, monkeypatch, tmp_path):
    source, write = chain(window, "echo", "writeString")
    source.params["data"] = "kept"
    window.scene.select(write.id)
    field = window.inspector.editors["fname"]
    assert set(field.choices) == {
        "file",
        "folder",
        "ask_open",
        "ask_save",
        "ask_folder",
    }
    assert window.inspector.editors["field"].choices == {}
    chosen = tmp_path / "chosen.txt"
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", lambda *a, **k: (str(chosen), "")
    )
    field.choices["file"].trigger()
    assert write.params["fname"] == str(chosen)
    field.choices["ask_save"].trigger()
    assert write.params["fname"] == Reference(f"$ask_save_fname_{write.id}")
    assert f"fname=$ask_save_fname_{write.id}" in window.script_view.toPlainText()
    # asked when Run is pressed, and given to the run
    asked = []

    def save_dialog(parent, label, start, *rest, **more):
        asked.append((label, start))
        return str(tmp_path / "asked.txt"), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", save_dialog)
    window.run()
    wait_for_runner(window)
    assert (tmp_path / "asked.txt").read_text() == "kept\n"
    assert asked == [("writeString: fname", "")]
    # the last answer is offered again; cancelling runs nothing
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        lambda parent, label, start, *a, **k: (asked.append(start), ("", ""))[1],
    )
    window.run()
    assert not window.runner.is_running()
    assert asked[-1] == str(tmp_path / "asked.txt")


def test_serve_asks_what_is_asked_each_run(window, monkeypatch, tmp_path):
    write = window.scene.add_component("segment", "writeString")
    window.scene.select(write.id)
    window.inspector.editors["fname"].choices["ask_save"].trigger()
    key = f"ask_save_fname_{write.id}"
    served = []
    monkeypatch.setattr(
        window.runner, "serve", lambda *a, **k: served.append(k["environment"])
    )
    answer = str(tmp_path / "served.txt")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (answer, ""))
    window.serve()
    # the server is given the answer, as a run is
    assert served == [{f"TALKPIPE_{key}": answer}]
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: ("", ""))
    window.serve()
    assert len(served) == 1  # cancelled: nothing is served
    assert "a question was cancelled" in window.statusBar().currentMessage()


def test_a_run_emptied_by_a_cancelled_question_says_so(window, monkeypatch):
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("", False))
    window.import_script('INPUT FROM askText[label="Name"] | print')
    window.run()
    wait_for_runner(window)
    text = window.output.toPlainText()
    assert "a question was cancelled" in text
    assert "only where a pipeline reaches a print step" not in text


def test_a_plugin_draws_a_widget_its_own_way(window):
    class Dial(QLabel):
        def show_props(self, props):
            self.setText(f"dial at {props['angle']}")

    window.composer.add_widget("dial", Dial)
    window.composer.add_widget("year", lambda props, parent: 2031, kind="ask")
    assert {"dial", "year", "gauge"} <= set(window.runner.widgets)
    window.new_tab()
    assert "dial" in window.runner.widgets  # a tab opened later knows it too
    window._on_shown("D", "dial", {"angle": 30}, window.tab)
    window.tab.dashboard.flush()
    assert window.tab.dashboard.shown["D"][1].text() == "dial at 30"
    answered = []
    window.runner.reply = lambda asked, value: answered.append((asked, value))
    window._on_asked("7", "year", {"label": "When"}, window.tab)
    assert answered == [("7", 2031)]


def test_a_configuration_key_in_a_script_is_not_reported_as_a_problem(window):
    window.import_script("INPUT FROM echo[data=$a_key_nobody_set] | print")
    assert window.problems.count() == 0
    source = window.workflow.chains()[0][0]
    assert window.scene.items_by_id[source.id].severity is None


def test_a_script_that_does_not_parse_is_listed_once_and_blames_no_step(window):
    (source,) = chain(window, "echo")
    source.params["data"] = Reference("[")
    window.refresh()
    assert window.problems.count() == 1
    assert window.scene.items_by_id[source.id].severity is None


def test_opening_a_script_as_a_workflow_points_at_import(window, tmp_path):
    (tmp_path / "flow.script").write_text("INPUT FROM echo | print")
    with pytest.raises(WorkflowError, match="Import Script"):
        window.load(tmp_path / "flow.script")
    with pytest.raises(WorkflowError, match="No such file"):
        window.load(tmp_path / "missing.tpflow")
    (tmp_path / "damaged.tpflow").write_text('{"nodes": [{"id": "n1"}]}')
    with pytest.raises(WorkflowError, match="not a talkpipe-composer workflow"):
        window.load(tmp_path / "damaged.tpflow")


def test_an_empty_input_box_is_no_items_and_says_so(window):
    window.scene.add_component("segment", "print")
    window.input_box.setPlainText("  ")
    window.run()
    wait_for_runner(window)
    text = window.output.toPlainText()
    assert "input box is empty" in text
    assert text.strip().endswith("run again.")  # nothing was printed


def test_stopping_is_not_reported_as_a_failure(window):
    chain(window, "prompt", "print")
    window.run()
    window.stop()
    assert window.output.toPlainText().endswith("[stopped]\n")
    assert "exit code" not in window.output.toPlainText()
    assert window.statusBar().currentMessage() == "Run stopped"
    assert window.run_action.isEnabled()


def test_the_port_cannot_change_under_a_running_server(window):
    assert window.port.isEnabled()
    window._on_started("serve")
    assert not window.port.isEnabled()
    window._on_finished("serve", 0)
    assert window.port.isEnabled()


def test_the_parameter_form_fits_the_panel(window, app):
    chain(window, "echo", "llmPrompt")  # has long parameter names
    window.show()
    app.processEvents()
    for editor in window.inspector.editors.values():
        right = editor.mapTo(window.inspector, editor.rect().topRight()).x()
        assert right <= window.inspector.width()


def test_version_names_the_program(capsys):
    with pytest.raises(SystemExit):
        main(["--version"])
    assert capsys.readouterr().out.startswith("chatterlang_composer ")


def test_deleting_a_middle_step_links_its_neighbours(window):
    _, first, second, out = chain(window, "echo", "firstN", "toList", "print")
    window.scene.clearSelection()
    for node in (first, second):
        window.scene.items_by_id[node.id].setSelected(True)
    window.scene.delete_selection()
    assert [n.name for n in window.workflow.chains()[0]] == ["echo", "print"]
    assert len(window.workflow.chains()) == 1
    window.scene.select(out.id)
    window.scene.delete_selection()
    assert [n.name for n in window.workflow.chains()[0]] == ["echo"]


def test_double_click_adds_after_the_selected_step(window):
    source, _ = chain(window, "echo", "print")
    window.scene.select(source.id)
    window.picker.activated.emit("segment", "firstN")
    assert [n.name for n in window.workflow.chains()[0]] == ["echo", "firstN", "print"]


def test_a_later_pipeline_without_a_source_is_listed(window):
    source, _ = chain(window, "echo", "print")
    source.params["data"] = "a"
    window.refresh()
    assert window.problems.count() == 0
    window.scene.add_component("segment", "firstN", QPointF(900, 900))
    assert window.problems.count() == 1
    assert "receives nothing" in window.problems.item(0).text()


def test_a_new_step_is_in_view_and_the_cards_stay_readable(window, app):
    window.show()
    app.processEvents()
    nodes = chain(window, "echo", "firstN", "toList", "print", "print", "print")
    app.processEvents()
    shown = window.view.mapToScene(window.view.viewport().rect()).boundingRect()
    assert shown.contains(window.scene.items_by_id[nodes[-1].id].sceneBoundingRect())
    assert window.view.transform().m11() >= 0.69


def test_typed_text_counts_without_leaving_the_field(window, tmp_path):
    """Run, Save and Export are reached by buttons and shortcuts, which do
    not take the focus away from the field being typed in."""
    source, _ = chain(window, "echo", "print")
    window.scene.select(source.id)
    window.inspector.editors["data"].setText("typed")  # no Enter, no focus change
    assert 'data="typed"' in window.script.text  # the script follows the typing
    window.save_to(tmp_path / "flow.tpflow")
    assert source.params == {"data": "typed"}
    assert "typed" in (tmp_path / "flow.tpflow").read_text()
    window.inspector.editors["data"].setText("again")
    window.run()
    wait_for_runner(window)
    assert window.output.toPlainText().strip() == "again"
    window.inspector.editors["data"].setText("exported")
    window.export_script(tmp_path / "flow.script")
    assert 'data="exported"' in (tmp_path / "flow.script").read_text()


def test_the_keyboard_adds_components(window, app):
    picker = window.picker
    picker.search.setText("echo")
    picker.focus_first_match()  # Enter or Down in the search box
    assert picker.current_component().name == "echo"
    QTest.keyClick(picker.tree, Qt.Key.Key_Return)
    assert [n.name for n in window.workflow.nodes.values()] == ["echo"]
    picker.search.setText("firstN")
    picker.focus_first_match()
    QTest.keyClick(picker.tree, Qt.Key.Key_Return)
    assert [n.name for n in window.workflow.chains()[0]] == ["echo", "firstN"]


def test_arrow_keys_move_the_selection(window):
    a, b = chain(window, "echo", "print")
    c, d = chain(window, "echo", "print")
    scene = window.scene
    scene.clearSelection()
    scene.select_neighbour(1, 0)  # nothing selected: the first step
    assert scene.selected_node() is a
    scene.select_neighbour(1, 0)
    assert scene.selected_node() is b
    scene.select_neighbour(1, 0)  # stops at the end
    assert scene.selected_node() is b
    scene.select_neighbour(0, 1)
    assert scene.selected_node() is d
    scene.select_neighbour(-1, 0)
    assert scene.selected_node() is c
    scene.select_neighbour(0, -1)
    assert scene.selected_node() is a
    QTest.keyClick(window.view, Qt.Key.Key_Right)
    assert scene.selected_node() is b


def test_delete_is_a_shortcut_but_still_edits_text(window, app):
    source, _ = chain(window, "echo", "print")
    assert window.delete_action.shortcut().toString() == "Del"
    window.show()
    app.processEvents()
    window.scene.select(source.id)
    editor = window.inspector.editors["data"]
    editor.setText("abc")
    editor.setFocus()
    editor.edit.setCursorPosition(0)
    QTest.keyClick(editor.edit, Qt.Key.Key_Delete)
    assert editor.text() == "bc"
    assert source.id in window.workflow.nodes


def test_undo_and_redo(window):
    _, middle, _ = chain(window, "echo", "firstN", "print")
    window.scene.select(middle.id)
    window.inspector.set_value("n", "3")
    before = window.script.text
    window.scene.delete_selection()
    assert "firstN" not in window.script.text
    window.undo()
    assert window.script.text == before  # the step, its value and its links
    window.undo()
    assert "n=3" not in window.script.text
    window.redo()
    window.redo()
    assert "firstN" not in window.script.text
    assert not window.redo_action.isEnabled()
    window.undo()
    # the form edits the restored step, not the one that was replaced
    window.scene.select(window.workflow.chains()[0][1].id)
    window.inspector.set_value("n", "5")
    assert "firstN[n=5]" in window.script.text
    # a replaced canvas comes back too
    window.import_script("| print")
    window.undo()
    assert "firstN[n=5]" in window.script.text
    window.new_workflow()
    assert not window.undo_action.isEnabled()  # another workflow: no way back


def test_unsaved_changes_can_be_saved_from_the_question(window, tmp_path, monkeypatch):
    chain(window, "echo", "print")
    window.path = tmp_path / "kept.tpflow"
    window.confirm_discard = True
    monkeypatch.setattr(
        QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Save
    )
    window.new_workflow()
    assert "echo" in (tmp_path / "kept.tpflow").read_text()
    assert window.workflow.nodes == {}
    window.confirm_discard = False


def test_a_file_that_cannot_be_written_is_reported(window, tmp_path, monkeypatch):
    chain(window, "echo", "print")
    said = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: said.append(a[2]))
    window.path = tmp_path / "no-such-folder" / "flow.tpflow"
    window.save()
    assert "Could not write flow.tpflow" in said[0]
    assert window.dirty


def test_opening_fits_the_view_and_new_resets_it(window, app, tmp_path):
    window.show()
    app.processEvents()
    nodes = chain(window, "echo", *["print"] * 7)
    window.save_to(tmp_path / "long.tpflow")
    window.new_workflow()
    assert window.view.transform().m11() == 1.0
    window.load(tmp_path / "long.tpflow")
    app.processEvents()
    assert 0.69 <= window.view.zoom() < 1.0  # small, but it can be read

    def seen():
        shown = window.view.mapToScene(window.view.viewport().rect()).boundingRect()
        cards = window.scene.items_by_id
        return [shown.contains(cards[n.id].sceneBoundingRect()) for n in nodes]

    assert seen()[0]
    assert not seen()[-1]
    window.view.zoom_to_fit()
    assert all(seen())


def test_a_link_that_replaces_another_says_so(window):
    first, out = chain(window, "echo", "print")
    other = window.scene.add_component("source", "echo")
    said = []
    window.scene.message.connect(said.append)
    assert window.scene.connect_nodes(other.id, out.id)
    assert "replaced the link from echo to print" in said[0]
    assert window.workflow.downstream_of(first.id) is None
    said.clear()
    extra = window.scene.add_component("segment", "firstN")
    window.scene.connect_nodes(out.id, extra.id)  # nothing replaced
    assert said == []


def test_a_parameter_the_component_does_not_take_can_be_cleared(window):
    window.import_script('INPUT FROM echo[data="a"] | firstN[count=2] | print')
    step = window.workflow.chains()[0][1]
    window.scene.select(step.id)
    assert "count" in window.inspector.editors
    assert window.problems.count() == 1
    assert "'count' is not a parameter of firstN" in window.problems.item(0).text()
    window.inspector.set_value("count", "")
    assert step.params == {}
    assert window.problems.count() == 0


def test_an_unknown_component_is_not_called_a_misfit(app):
    w = Workflow()
    w.add("noSuchSegment", "segment")
    window = MainWindow(w)
    window.confirm_discard = False
    (item,) = window.scene.items_by_id.values()
    assert item.severity == "error"  # drawn as "not known", not "does not fit"
    window.close()


def test_a_silent_run_says_why(window):
    chain(window, "echo", "firstN")[0].params["data"] = "a"
    window.scene.add_component("segment", "print", QPointF(900, 900))  # not linked
    window.refresh()
    window.run()
    wait_for_runner(window)
    text = window.output.toPlainText()
    assert "without printing anything" in text
    assert "Problems tab lists 1 thing" in text


def test_the_component_panel_keeps_its_width(window, app):
    window.show()
    app.processEvents()
    before = window.picker.width()
    window.picker.explain.trigger()
    chain(window, "echo", "print")  # the legend appears with the selection
    app.processEvents()
    assert window.picker.legend.isVisibleTo(window)
    assert window.picker.width() == before


def test_the_link_dot_is_as_easy_to_catch_when_zoomed_out(window):
    (source,) = chain(window, "echo")
    item = window.scene.items_by_id[source.id]
    near = item.out_port() + QPointF(20, 0)
    assert not item.on_out_port(near)
    assert item.on_out_port(near, zoom=0.4)  # 20 canvas units is 8 on screen


def test_the_script_follows_each_keystroke_and_undo_takes_the_word(window, app):
    source, _ = chain(window, "echo", "print")
    window.scene.select(source.id)
    window.show()
    app.processEvents()
    field = window.inspector.editors["data"]
    field.setFocus()
    before = len(window._undo)
    seen = []
    for letter in "abc":
        QTest.keyClick(field.edit, letter)
        seen.append(window.script.text.splitlines()[0])
    assert seen == [
        'INPUT FROM echo[data="a"]',
        'INPUT FROM echo[data="ab"]',
        'INPUT FROM echo[data="abc"]',
    ]
    assert field.text() == "abc"  # typing is never interrupted by a rebuild
    assert len(window._undo) == before + 1  # three keystrokes, one change
    window.undo()
    assert "data" not in source_of(window).params
    window.redo()
    assert source_of(window).params == {"data": "abc"}


def source_of(window):
    return window.workflow.chains()[0][0]


def test_a_prompt_gets_room_and_may_span_lines(window, app):
    _, prompt, _ = chain(window, "echo", "llmPrompt", "print")
    window.scene.select(prompt.id)
    from PySide6.QtWidgets import QLineEdit, QPlainTextEdit

    field = window.inspector.editors["system_prompt"]
    assert isinstance(field.edit, QPlainTextEdit)
    assert isinstance(window.inspector.editors["model"].edit, QLineEdit)
    field.setText("You are terse.\nAnswer in one line.")
    assert prompt.params["system_prompt"] == "You are terse.\nAnswer in one line."
    # the step after a two-line value is still found on its own line
    out = window.workflow.chains()[0][2]
    line = window.script.line_of_node[out.id]
    assert window.script.text.splitlines()[line - 1] == "| print"
    assert window.script.node_at_line[line] == out.id


def test_any_text_field_opens_large_and_grows_when_given_lines(window, app):
    source, _ = chain(window, "echo", "print")
    window.scene.select(source.id)
    field = window.inspector.editors["data"]
    field.expand.click()
    field.dialog.editor.setPlainText("one\ntwo")
    field.dialog.accept()
    assert source.params["data"] == "one\ntwo"
    from PySide6.QtWidgets import QPlainTextEdit

    assert isinstance(window.inspector.editors["data"].edit, QPlainTextEdit)
    assert window.inspector.editors["data"].text() == "one\ntwo"


def test_a_multi_line_value_runs(window):
    source, _ = chain(window, "echo", "print")
    window.scene.select(source.id)
    window.inspector.set_value("data", "first\nsecond")
    window.run()
    wait_for_runner(window)
    assert window.output.toPlainText().strip() == "first\nsecond"


MODULE = """
from talkpipe.chatterlang import registry
from talkpipe.pipe import core


@registry.register_segment("{name}")
@core.segment()
def {name}(items, suffix: str = "!"):
    \"\"\"Add a suffix to every item.\"\"\"
    for item in items:
        yield str(item) + suffix
"""


def module_file(tmp_path, name):
    path = tmp_path / f"{name}_module.py"
    path.write_text(MODULE.format(name=name))
    return str(path)


def test_run_with_config_names_modules_for_the_project(window, tmp_path):
    path = module_file(tmp_path, "shoutOne")
    assert ("segment", "shoutOne") not in window.library
    source, _ = chain(window, "echo", "print")
    source.params["data"] = "hi"
    window.run_with_config()
    dialog = window._run_config_dialog
    dialog.modules.path_edit.setText(path)  # typed, Add not pressed
    dialog.accept()
    wait_for_runner(window)
    assert window.project_modules == [path]
    assert ("segment", "shoutOne") in window.library
    assert "shoutOne" in window.picker.visible_names("segment")
    window.scene.add_component("segment", "shoutOne", None, source.id)
    assert window.problems.count() == 0
    assert "suffix" in window.inspector.editors
    window.run()  # plain Run keeps using what the project was given
    wait_for_runner(window)
    assert window.output.toPlainText().strip() == "hi!"
    # and the list is saved with the project, not with the workflow
    window.save_to(tmp_path / "flow.tpflow")
    saved = json.loads((tmp_path / "flow.tpflow").read_text())
    assert "modules" not in saved.get("settings", {})
    window.save_project(tmp_path / "flow.tpproject")
    saved = json.loads((tmp_path / "flow.tpproject").read_text())
    assert saved["modules"] == [Path(path).name]


def test_settings_modules_apply_to_every_workflow(window, tmp_path, app):
    from talkpipe.app.composer import settings

    path = module_file(tmp_path, "shoutTwo")
    try:
        window.settings_dialog()
        window._settings_dialog.modules.add(path)
        window._settings_dialog.accept()
        assert settings.global_modules() == [path]
        assert ("segment", "shoutTwo") in window.library
        window.new_workflow()
        assert window.all_modules() == [path]
        other = MainWindow()
        other.confirm_discard = False
        assert ("segment", "shoutTwo") in other.library
        other.close()
    finally:
        settings.set_global_modules([])


def test_a_module_that_cannot_load_is_a_problem_not_a_crash(window, tmp_path):
    broken = tmp_path / "broken.py"
    broken.write_text("raise RuntimeError('no good')")
    window.set_project_modules([str(broken), str(tmp_path / "missing.py")])
    texts = [window.problems.item(i).text() for i in range(window.problems.count())]
    assert any("no good" in t for t in texts)
    assert any("does not exist" in t for t in texts)


def test_an_opened_workflows_modules_are_only_loaded_when_agreed(
    window, tmp_path, monkeypatch
):
    from PySide6.QtWidgets import QMessageBox

    path = module_file(tmp_path, "shoutThree")
    saved = tmp_path / "flow.tpflow"
    saved.write_text(
        json.dumps(
            {
                "format": 1,
                "nodes": [{"id": "n1", "name": "shoutThree", "kind": "segment"}],
                "links": [],
                "settings": {"modules": [path]},
            }
        )
    )
    window.confirm_discard = True
    asked = []

    def decline(*args, **kwargs):
        asked.append(args[2])
        return QMessageBox.StandardButton.No

    monkeypatch.setattr(QMessageBox, "question", decline)
    window.load(saved)
    assert path in asked[0]
    assert ("segment", "shoutThree") not in window.library
    assert window.all_modules() == []  # not handed to Run either
    monkeypatch.setattr(
        QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes
    )
    window.load(saved)
    assert ("segment", "shoutThree") in window.library
    assert window.all_modules() == [path]
    # they are the project's from here on, not the workflow's
    assert window.project_modules == [path]
    assert window.workflow.modules == []
    window.confirm_discard = False


def test_run_and_serve_have_drop_downs(window):
    run = [a.text() for a in window.run_button.menu().actions()]
    serve = [a.text() for a in window.serve_button.menu().actions()]
    assert run == [
        "▶ Run",
        "Try 20 Items",
        "Run from This Step",
        "Run with Config…",
    ]
    assert serve == ["⇄ Serve", "Serve Settings…"]
    assert window.run_button.defaultAction() is window.run_action


def test_the_served_form_follows_the_first_step_or_the_settings(window):
    assert window.form_config() is None  # nothing to go on: talkpipe's own form
    window.import_script('| llmPrompt[field="query"] | print')
    assert window.suggested_form_fields() == ["query"]
    assert [f["name"] for f in window.form_config()["fields"]] == ["query"]
    window.serve_settings_dialog()
    dialog = window._serve_dialog
    dialog.title.setText("Ask the handbook")
    dialog.use_suggested()
    dialog.add_field({"name": "tone", "type": "select"})
    dialog.accept()
    assert dialog.isVisible()  # a select needs options
    assert "options" in dialog.problem.text()
    dialog.table.cellWidget(1, 5).setText("brief, detailed")
    dialog.accept()
    assert not dialog.isVisible()
    config = window.form_config()
    assert config["title"] == "Ask the handbook"
    assert [f["name"] for f in config["fields"]] == ["query", "tone"]
    assert config["fields"][1]["options"] == ["brief", "detailed"]
    assert window.dirty
    window.undo()
    assert window.workflow.serve_settings == {}


def test_an_unknown_component_gets_the_closest_names(window):
    window.import_script('INPUT FROM echo[data="hi"] | llmPromt | print')
    assert any(
        "'llmPromt' is not a segment" in p and "Did you mean 'llmPrompt'" in p
        for p in window.composer.problems()
    )


def test_an_unknown_component_points_at_the_modules_panel(window):
    # a workflow opened without the module file its components come from
    window.import_script("INPUT FROM zzOfMyOwn | print")
    (problem,) = window.composer.problems()
    assert "'zzOfMyOwn' is not a source the installed talkpipe knows." in problem
    assert "attached in the Modules panel" in problem
    assert "put it back there from the trash" in problem


def test_serving_says_when_the_first_step_reads_the_whole_submission(window):
    window.import_script('| llmPrompt[system_prompt="Translate."] | print')
    note = window.whole_submission_note("prompt")
    assert "llmPrompt reads each whole submission" in note
    assert 'field="prompt"' in note
    window.import_script('| llmPrompt[field="prompt"] | print', replace=True)
    assert window.whole_submission_note("prompt") == ""
    window.import_script("| print", replace=True)  # takes no field
    assert window.whole_submission_note("prompt") == ""


def test_serving_uses_the_form(window, tmp_path):
    import urllib.request

    window.import_script('| toDict[field_list="question:q"] | print')
    window.set_serve_settings(
        {
            "title": "Composer test form",
            "fields": [{"name": "question", "type": "textarea", "required": True}],
        }
    )
    window.port.setValue(28733)
    window.serve()
    try:
        page = ""
        for _ in range(60):
            loop = QEventLoop()
            QTimer.singleShot(250, loop.quit)
            loop.exec()
            try:
                with urllib.request.urlopen(
                    "http://localhost:28733/stream", timeout=2
                ) as response:
                    page = response.read().decode()
                break
            except OSError:
                continue
        assert "Composer test form" in page
        assert "question" in window.output.toPlainText()
    finally:
        window.stop()


def test_panels_can_be_hidden_to_make_room(window, app):
    window.show()
    app.processEvents()
    assert list(window.docks) == [
        "Components",
        "Selected step",
        "Workflow",
        "Modules",
    ]
    toggle = window.docks["Components"].toggleViewAction()
    assert toggle.shortcut().toString() == "Ctrl+1"
    width = window.view.width()
    toggle.trigger()
    app.processEvents()
    assert window.docks["Components"].isHidden()
    assert window.view.width() > width
    toggle.trigger()
    app.processEvents()
    assert not window.docks["Components"].isHidden()


needs_required = pytest.mark.skipif(
    not any(p.required for c in components.load_components() for p in c.params),
    reason="the installed talkpipe does not say which parameters are required",
)


@needs_required
def test_a_required_parameter_is_marked_and_missed(window):
    source, _ = chain(window, "echo", "print")
    window.scene.select(source.id)
    texts = [window.problems.item(i).text() for i in range(window.problems.count())]
    assert texts == [
        "echo: echo needs a value for 'data'. Set it in the step's parameters."
    ]
    assert window.scene.items_by_id[source.id].severity == "possible"
    field = window.inspector.editors["data"]
    assert field.edit.placeholderText() == "required"
    labels = [
        window.inspector.form.itemAt(i).widget().text()
        for i in range(window.inspector.form.count())
        if hasattr(window.inspector.form.itemAt(i).widget(), "text")
    ]
    assert "data  (required)" in labels
    assert "n  (required)" not in labels
    window.picker.show_component("source", "echo")
    assert "required" in window.picker.help.toPlainText()
    field.setText("x")
    assert window.problems.count() == 0
    assert window.scene.items_by_id[source.id].severity is None


def test_a_component_that_takes_anything_has_no_stray_parameters(window):
    takes_any = [c for c in window.library.values() if c.accepts_extra]
    if not takes_any:
        pytest.skip("no component here takes extra parameters")
    component = takes_any[0]
    assert component.param("kwargs") is None  # never offered as a field
    node = window.scene.add_component(component.kind, component.name)
    node.params["anything_at_all"] = 1
    window.refresh()
    texts = [window.problems.item(i).text() for i in range(window.problems.count())]
    assert not any("anything_at_all" in t for t in texts)


# -- loops, forks and variables --------------------------------------------


def problems(window):
    return [window.problems.item(i).text() for i in range(window.problems.count())]


def forked(window):
    """echo -> fork -> (scale | firstN) -> toList, built as a user would."""
    scene = window.scene
    source = scene.add_component("source", "echo")
    source.params["data"] = "1,2"
    window._on_palette_activated("fork", "Fork")  # after the selected step
    fork = scene.selected_node()
    top = scene.add_component("segment", "scale", None, fork.id)
    scene.select(fork.id)
    window._on_palette_activated("segment", "firstN")  # a second branch
    low = scene.selected_node()
    join = scene.add_component("segment", "toList", None, top.id)
    assert scene.connect_nodes(low.id, join.id)
    return source, fork, top, low, join


def test_the_component_list_offers_flow_constructs(window):
    picker = window.picker
    last = picker.tree.topLevelItem(picker.tree.topLevelItemCount() - 1)
    assert {last.child(i).text(0) for i in range(3)} == {"Variable", "Fork", "Loop"}
    assert set(picker.visible_names("fork")) == {"Variable", "Fork", "Loop"}
    picker.search.setText("loop")
    assert "Loop" in picker.visible_names("loop")
    picker.show_component("loop", "Loop")
    assert "LOOP 3 TIMES" in picker.help.toPlainText()
    picker.show_component("fork", "Fork")
    assert "declare" not in picker.help.toPlainText()  # that is about components
    # a search still goes to the first match that is a component
    picker.search.setText("echo")
    picker.focus_first_match()
    assert picker.current_component().name == "echo"


def test_a_fork_is_built_by_linking_branches(window):
    source, fork, top, low, join = forked(window)
    assert fork.kind == "fork"
    assert window.workflow.upstream_of(fork.id) == source.id
    # the second branch was put under the first
    assert (low.x, low.y > top.y) == (top.x, True)
    assert window.script_view.toPlainText() == (
        'INPUT FROM echo[data="1,2"]\n| fork(\n  scale,\n  firstN\n)\n| toList'
    )
    assert sorted(window.workflow.inputs_of(join.id)) == sorted([top.id, low.id])
    assert len(window.scene.links) == 5
    assert window.scene.items_by_id[fork.id].detail() == "2 branches"
    # a step dropped on the fork starts a third branch; one added after a
    # branch's last step goes in before the branches rejoin
    third = window.scene.drop_component(
        "variable", "Variable", QPointF(fork.x + 100, fork.y + 40)
    )
    assert (third.kind, third.name) == ("variable", "x")
    assert window.workflow.inputs_of(third.id) == [fork.id]
    extra = window.scene.add_component("segment", "cast", None, low.id)
    assert window.workflow.inputs_of(join.id).count(extra.id) == 1
    assert low.id not in window.workflow.inputs_of(join.id)
    assert "  firstN\n  | cast,\n  @x\n)" in window.script_view.toPlainText()


def test_links_the_script_could_not_say_are_refused_with_the_reason(window):
    _source, fork, _top, _low, join = forked(window)
    scene = window.scene
    other = scene.add_component("source", "echo")
    stray = scene.add_component("segment", "firstN", None, other.id)
    said = []
    scene.message.connect(said.append)
    before = list(window.workflow.links)
    assert not scene.connect_nodes(stray.id, join.id)
    assert "Only another branch of the same fork" in said[-1]
    assert not scene.connect_nodes(fork.id, join.id)
    assert "at least one step" in said[-1]
    assert not scene.connect_nodes(join.id, fork.id)
    assert "Loop frame" in said[-1]
    assert window.workflow.links == before
    # a link that takes a branch away says what went with it
    assert scene.connect_nodes(other.id, _low.id)
    assert "replaced the link from fork to firstN" in said[-1]
    assert "from echo to firstN" in said[-1]
    assert "from firstN to toList" in said[-1]  # it no longer rejoins


def test_a_branch_that_does_not_rejoin_is_listed(window):
    _source, fork, *_ = forked(window)
    loose = window.scene.add_component("segment", "print", None, fork.id)
    assert any(
        t.startswith("print: this branch ends here") and "reach toList too" in t
        for t in problems(window)
    )
    assert window.scene.items_by_id[loose.id].severity == "possible"
    lone = window.scene.add_component("fork", "Fork")
    assert any("fork: this fork has no branches yet" in t for t in problems(window))
    assert window.scene.items_by_id[lone.id].detail().startswith("no branches yet")
    assert "fork(\n  scale,\n  firstN,\n  print\n)" in window.script_view.toPlainText()


def test_deleting_a_fork_or_the_step_where_its_branches_rejoin(window):
    _source, fork, top, low, join = forked(window)
    scene = window.scene
    out = scene.add_component("segment", "print", None, join.id)
    scene.select(join.id)
    scene.delete_selection()
    # the branches now rejoin at the step that followed
    assert sorted(window.workflow.inputs_of(out.id)) == sorted([top.id, low.id])
    assert window.script_view.toPlainText().endswith("  firstN\n)\n| print")
    scene.select(low.id)
    scene.delete_selection()  # a whole branch: it just goes
    assert window.workflow.outputs_of(fork.id) == [top.id]
    window.undo()
    scene.select(fork.id)
    scene.delete_selection()
    # its branches are pipelines of their own; one stays linked onwards
    assert [[n.name for n in c] for c in window.workflow.chains()] == [
        ["echo"],
        ["scale", "print"],
        ["firstN"],
    ]
    window.undo()
    assert len(window.workflow.inputs_of(out.id)) == 2
    assert fork.id in window.workflow.nodes


def test_the_panel_edits_a_variable_a_fork_and_a_loop(window):
    scene = window.scene
    source, fork, _top, _low, join = forked(window)
    kept = scene.add_component("variable", "Variable", None, join.id)
    assert window.inspector.title.text() == "@x  ·  variable"
    assert list(window.inspector.editors) == ["name"]
    window.inspector.set_value("name", "@totals")  # with or without the @
    assert kept.name == "totals"
    assert window.script_view.toPlainText().endswith("| toList\n| @totals")
    assert scene.items_by_id[kept.id].title() == "@totals"
    window.inspector.set_value("name", "2 many")
    assert any("@2 many: a variable needs a name" in t for t in problems(window))
    window.inspector.set_value("name", "totals")
    window.undo()
    assert window.workflow.nodes[kept.id].name == "2 many"
    window.redo()

    fork = window.workflow.nodes[fork.id]  # undo put a copy in its place
    scene.select(fork.id)
    assert window.inspector.title.text() == "fork"
    assert list(window.inspector.editors) == ["mode", "max_queue_size", "num_threads"]
    window.inspector.set_value("mode", "round_robin")
    assert '| fork([mode="round_robin"]\n' in window.script_view.toPlainText()
    assert not any("mode" in t for t in problems(window))
    window.inspector.set_value("mode", "")
    assert "| fork(\n" in window.script_view.toPlainText()

    loop = scene.add_component("loop", "Loop")
    assert scene.selected_node() is loop
    assert window.inspector.title.text() == "Loop"
    assert window.inspector.types.isHidden()
    window.inspector.set_value("times", "7")
    assert loop.times == 7
    assert "LOOP 7 TIMES {" in window.script_view.toPlainText()
    assert scene.frames[loop.id].title() == "LOOP 7 TIMES"
    window.inspector.set_value("times", "often")
    assert any(t.startswith("LOOP: the number of times") for t in problems(window))
    assert "LOOP 1 TIMES {" in window.script_view.toPlainText()
    assert any("LOOP: this loop is empty" in t for t in problems(window))
    window.problems.setCurrentRow(window.problems.count() - 1)
    window._on_problem_clicked(window.problems.currentItem())
    assert scene.selected_node() is loop
    assert source.id in window.workflow.nodes


def test_types_flow_through_forks_variables_and_loops(window):
    window.import_script(
        'INPUT FROM echo[data="1"] | cast[cast_type="int"] '
        "| fork(scale[multiplier=2] | toList, firstN) | @x; "
        "LOOP 2 TIMES { INPUT FROM @x | toList | @x }; INPUT FROM @x | print"
    )
    flow = window.workflow
    first, body, last = flow.chains()
    _echo, cast, fork, _scale, to_list, first_n, kept = first
    assert window.problems.count() == 0
    emits = {n.id: window.emits_of(n.id) for n in flow.nodes.values()}
    assert emits[fork.id] == emits[kept.id] == "list[int | float] | int"
    assert emits[to_list.id] == "list[int | float]"
    # the loop changes what the variable holds, so after it nobody knows
    assert emits[body[0].id] == "list[int | float] | int"
    assert emits[last[0].id] == emits[last[1].id] == "unknown"
    assert window.scene.items_by_id[kept.id].emits == emits[kept.id]

    window.scene.select(first_n.id)  # a branch receives what the fork does
    assert "<td>int</td>" in window.inspector.types.text()
    window.scene.select(kept.id)  # after the fork: what all branches emit
    assert "Receives" in window.inspector.types.text()
    assert "list[int | float] | int" in window.inspector.types.text()
    window.scene.select(body[0].id)  # a variable that starts a pipeline
    assert "Receives" not in window.inspector.types.text()

    # what fits is asked for the place the new step would take
    assert window.fit_status(cast.id, "scale") == "yes"
    assert window.fit_status(fork.id, "scale") == "yes"  # a new branch
    assert window.fit_status(to_list.id, "scale") == "no"  # inside a branch
    assert window.fit_status(kept.id, "scale") == "possible"  # after the fork
    assert window.fit_status(body[1].id, "print") == "yes"
    # a step attached after the fork's branches gets its field from all of it
    window.scene.select(kept.id)
    assert "After <b>@x</b>" in window.picker.context.text()
    window.scene.select(next(iter(flow.loops)))
    assert window.picker.context.text().startswith("Start with your data")


def test_a_loop_frame_holds_the_pipelines_that_start_in_it(window, app):
    scene = window.scene
    outside = scene.add_component("source", "echo")
    loop = scene.add_component("loop", "Loop")
    # with the frame selected, what is added goes inside it
    window._on_palette_activated("variable", "Variable")
    read = scene.selected_node()
    out = scene.add_component("segment", "print", None, read.id)
    assert window.script_view.toPlainText() == (
        "INPUT FROM echo;\nLOOP 3 TIMES {\n  INPUT FROM @x\n  | print\n}"
    )
    scene.select(loop.id)
    window._on_palette_activated("source", "echo")
    second = scene.selected_node()
    assert second.y > read.y
    assert loop.contains(second.x + 10, second.y + NODE_HEIGHT)
    assert [n.id for n in window.workflow.outline(loop.id)] == [read.id, second.id]

    # moving the frame moves what is in it, and nothing else
    places = {n.id: (n.x, n.y) for n in (read, out, second, outside)}
    scene.move_frame(loop.id, 300, 40)
    assert (read.x, read.y) == (places[read.id][0] + 300, places[read.id][1] + 40)
    assert (out.x, second.y) == (places[out.id][0] + 300, places[second.id][1] + 40)
    assert (outside.x, outside.y) == places[outside.id]
    assert scene.items_by_id[out.id].pos().x() == out.x
    assert len(window.workflow.outline(loop.id)) == 2

    # so does dragging it by its title
    window.show()
    window.view.resetTransform()
    app.processEvents()
    grip = window.view.mapFromScene(QPointF(loop.x + 60, loop.y + 10))
    QTest.mousePress(window.view.viewport(), Qt.MouseButton.LeftButton, pos=grip)
    QTest.mouseMove(window.view.viewport(), grip + QPoint(15, 10))
    QTest.mouseMove(window.view.viewport(), grip + QPoint(30, 20))
    QTest.mouseRelease(
        window.view.viewport(), Qt.MouseButton.LeftButton, pos=grip + QPoint(30, 20)
    )
    assert scene.selected_node() is loop
    assert (read.x, read.y) == (places[read.id][0] + 330, places[read.id][1] + 60)
    assert (outside.x, outside.y) == places[outside.id]
    assert window.dirty

    # a frame too small to hold a pipeline's first step no longer has it
    scene.resize_frame(loop.id, 400, 110)
    assert window.script_view.toPlainText().startswith(
        "INPUT FROM echo;\nLOOP 3 TIMES {\n  INPUT FROM @x\n  | print\n};"
    )
    scene.resize_frame(loop.id, 10, 10)  # there is a smallest size
    assert (loop.width, loop.height) == (160, 90)
    assert "LOOP 3 TIMES {\n};" in window.script_view.toPlainText()
    window.undo()
    window.undo()
    assert len(window.workflow.outline(loop.id)) == 2

    # deleting the frame leaves its pipelines, which then run once
    scene.select(loop.id)
    scene.delete_selection()
    assert not window.workflow.loops
    assert not scene.frames
    assert "LOOP" not in window.script_view.toPlainText()
    assert len(window.workflow.nodes) == 4
    window.undo()
    assert list(scene.frames) == [loop.id]


def test_dragging_a_step_into_a_frame_puts_its_pipeline_in_the_loop(window, app):
    scene = window.scene
    loop = scene.add_component("loop", "Loop")
    source = scene.drop_component("source", "echo", QPointF(900, 600))
    assert window.workflow.outline(loop.id) == []
    window.show()
    window.view.resetTransform()
    app.processEvents()
    grip = window.view.mapFromScene(QPointF(source.x + 100, source.y + 40))
    drop = window.view.mapFromScene(QPointF(loop.x + 150, loop.y + 90))
    QTest.mousePress(window.view.viewport(), Qt.MouseButton.LeftButton, pos=grip)
    QTest.mouseMove(window.view.viewport(), (grip + drop) / 2)
    QTest.mouseMove(window.view.viewport(), drop)
    QTest.mouseRelease(window.view.viewport(), Qt.MouseButton.LeftButton, pos=drop)
    assert window.workflow.outline(loop.id) == [source]
    assert window.script_view.toPlainText() == "LOOP 3 TIMES {\n  INPUT FROM echo\n}"
    window.undo()  # a move can be taken back
    assert window.script_view.toPlainText() == "LOOP 3 TIMES {\n};\nINPUT FROM echo"


def test_tidy_fit_and_the_arrow_keys_with_forks_and_loops(window, app):
    window.import_script(
        "INPUT FROM echo | fork(scale, firstN | cast) | print; "
        "LOOP 2 TIMES { INPUT FROM @x | print }"
    )
    scene, flow = window.scene, window.workflow
    script = window.script_view.toPlainText()
    for item in scene.items_by_id.values():
        item.setPos(item.pos().x() * 0.7 + 13, item.pos().y() * 1.1)
    scene.tidy()
    assert window.script_view.toPlainText() == script
    (loop,) = flow.loops.values()
    frame = scene.frames[loop.id]
    assert (frame.pos().x(), frame.pos().y()) == (loop.x, loop.y)
    assert frame.boundingRect().width() >= loop.width
    inside = flow.chains(loop.id)[0]
    assert all(
        frame.sceneBoundingRect().contains(scene.items_by_id[n.id].sceneBoundingRect())
        for n in inside
    )
    window.show()
    app.processEvents()
    window.view.zoom_to_fit()
    shown = window.view.mapToScene(window.view.viewport().rect()).boundingRect()
    assert shown.contains(frame.sceneBoundingRect())

    echo = flow.chains()[0][0]
    scene.select(echo.id)
    walked = []
    for _ in range(6):
        scene.select_neighbour(1, 0)
        walked.append(scene.selected_node().name)
    assert walked == ["fork", "scale", "firstN", "cast", "print", "print"]
    scene.select_neighbour(0, 1)
    assert scene.selected_node() is inside[-1]
    scene.select(loop.id)
    scene.select_neighbour(1, 0)  # from a frame: into it
    assert scene.selected_node() is inside[0]


def test_serving_takes_a_fork_but_not_a_loop_or_a_variable_source(window):
    scene = window.scene
    fork = scene.add_component("fork", "Fork")
    scene.add_component("segment", "print", None, fork.id)
    scene.add_component("segment", "firstN", None, fork.id)
    assert window.serve_problem() is None
    assert window.needs_input()
    loop = scene.add_component("loop", "Loop")
    assert "loop" in window.serve_problem()
    scene.select(loop.id)
    scene.delete_selection()
    assert window.serve_problem() is None
    scene.select(fork.id)
    scene.delete_selection()
    window.new_workflow()
    read = scene.add_component("variable", "Variable")
    scene.add_component("segment", "print", None, read.id)
    assert "'@x' variable" in window.serve_problem()
    assert not window.needs_input()


def test_a_workflow_with_everything_is_saved_and_opened(window, tmp_path):
    text = (
        'INPUT FROM echo[data="1"] | cast[cast_type="int"] | @x; '
        "LOOP 3 TIMES { INPUT FROM @x | fork(scale[multiplier=2], scale) | @x }; "
        "INPUT FROM @x | print"
    )
    window.import_script(text)
    script = window.script_view.toPlainText()
    (loop,) = window.workflow.loops.values()
    size = (loop.x, loop.y, loop.width, loop.height)
    target = tmp_path / "all.tpflow"
    window.save_to(target)
    assert json.loads(target.read_text())["format"] == 2
    window.new_workflow()
    window.load(target)
    assert window.script_view.toPlainText() == script
    (loop,) = window.workflow.loops.values()
    assert (loop.x, loop.y, loop.width, loop.height) == size
    assert len(window.scene.frames) == 1
    assert not window.dirty
    # a workflow of straight pipelines is still a file older versions open
    window.import_script("INPUT FROM echo | print")
    window.save_to(target)
    assert json.loads(target.read_text())["format"] == 1


def test_run_executes_a_loop(window):
    window.import_script(
        'INPUT FROM echo[data="1"] | cast[cast_type="int"] | @x; '
        "LOOP 3 TIMES { INPUT FROM @x | scale[multiplier=2] | @x }; "
        "INPUT FROM @x | print"
    )
    assert not window.needs_input()
    window.run()
    wait_for_runner(window)
    assert window.output.toPlainText().split() == ["8"]


def test_run_executes_a_fork(window):
    source, _fork, top, low, join = forked(window)
    source.params["data"] = "1,2,3"
    top.params["multiplier"] = 10
    low.params["n"] = 1
    cast = window.scene.add_component("segment", "cast", None, source.id)
    cast.params["cast_type"] = "int"
    window.scene.add_component("segment", "print", None, join.id)
    window.refresh()
    assert window.script_view.toPlainText() == (
        'INPUT FROM echo[data="1,2,3"]\n| cast[cast_type="int"]\n| fork(\n'
        "  scale[multiplier=10],\n  firstN[n=1]\n)\n| toList\n| print"
    )
    window.run()
    wait_for_runner(window)
    # every item goes down both branches; the branches run side by side, so
    # the order they are merged in is not fixed
    printed = window.output.toPlainText().strip()
    assert sorted(json.loads(printed)) == [1, 10, 20, 30]


def test_a_loop_added_to_a_selected_frame_goes_inside_it(window):
    scene = window.scene
    outer = scene.add_component("loop", "Loop")
    window._on_palette_activated("loop", "Loop")
    inner = scene.selected_node()
    assert window.workflow.container_of(inner) == outer.id
    window._on_palette_activated("source", "echo")
    source = scene.selected_node()
    assert window.script_view.toPlainText() == (
        "LOOP 3 TIMES {\n  LOOP 3 TIMES {\n    INPUT FROM echo\n  }\n}"
    )
    assert scene.frames[inner.id].zValue() > scene.frames[outer.id].zValue()
    before = (inner.x, source.y)
    scene.move_frame(outer.id, 50, 70)  # everything in it goes along
    assert (inner.x, source.y) == (before[0] + 50, before[1] + 70)
    scene.tidy()
    assert window.workflow.container_of(inner) == outer.id
    assert window.workflow.container_of(source) == inner.id


def test_the_mouse_links_branches_and_resizes_a_frame(window, app):
    scene = window.scene
    fork = scene.add_component("fork", "Fork")
    one = scene.drop_component("segment", "print", QPointF(700, 100))
    two = scene.drop_component("segment", "firstN", QPointF(700, 300))
    loop = scene.drop_component("loop", "Loop", QPointF(100, 400))
    window.show()
    window.view.resetTransform()
    app.processEvents()
    port = window.view.mapFromScene(scene.items_by_id[fork.id].out_port())
    for target in (one, two):  # a fork keeps every link drawn out of it
        end = window.view.mapFromScene(QPointF(target.x + 50, target.y + 40))
        QTest.mousePress(window.view.viewport(), Qt.MouseButton.LeftButton, pos=port)
        QTest.mouseMove(window.view.viewport(), end)
        QTest.mouseRelease(window.view.viewport(), Qt.MouseButton.LeftButton, pos=end)
    assert window.workflow.outputs_of(fork.id) == [one.id, two.id]
    assert window.script_view.toPlainText().startswith("| fork(\n  print,\n  firstN\n)")

    size = (loop.width, loop.height)
    corner = QPointF(loop.x + loop.width - 5, loop.y + loop.height - 5)
    grip = window.view.mapFromScene(corner)
    QTest.mousePress(window.view.viewport(), Qt.MouseButton.LeftButton, pos=grip)
    QTest.mouseMove(window.view.viewport(), grip + QPoint(60, 30))
    QTest.mouseMove(window.view.viewport(), grip + QPoint(120, 80))
    QTest.mouseRelease(
        window.view.viewport(), Qt.MouseButton.LeftButton, pos=grip + QPoint(120, 80)
    )
    assert (loop.width, loop.height) == (size[0] + 115, size[1] + 75)
    assert (loop.x, loop.y) == (60, 385)  # resized, not moved
    window.undo()
    assert next(iter(window.workflow.loops.values())).width == size[0]
    # the inside of a frame is not the frame: a click there selects nothing
    inside = window.view.mapFromScene(QPointF(loop.x + 200, loop.y + 90))
    QTest.mouseClick(window.view.viewport(), Qt.MouseButton.LeftButton, pos=inside)
    assert scene.selected_node() is None


def test_a_fork_with_one_branch_is_deleted_like_any_step(window):
    scene = window.scene
    source = scene.add_component("source", "echo")
    fork = scene.add_component("fork", "Fork", None, source.id)
    only = scene.add_component("segment", "print", None, fork.id)
    scene.select(fork.id)
    scene.delete_selection()
    assert window.workflow.links == [(source.id, only.id)]


def test_the_drawing_tools_sit_in_the_corner_of_the_canvas(window, app):
    from PySide6.QtWidgets import QToolBar, QToolButton

    window.show()
    app.processEvents()
    view = window.view
    buttons = view.tools.findChildren(QToolButton)
    assert [b.defaultAction() for b in buttons] == [
        window.tidy_action,
        window.zoom_out_action,
        window.zoom_in_action,
        window.fit_action,
    ]
    assert [b.text() for b in buttons] == ["Tidy", "\u2212", "+", "Fit"]

    def corner_gap():
        shown = view.viewport().geometry()
        box = view.tools.geometry()
        return shown.right() - box.right(), shown.bottom() - box.bottom()

    assert corner_gap() == (view.TOOLS_MARGIN, view.TOOLS_MARGIN)
    window.resize(900, 600)
    app.processEvents()
    assert corner_gap() == (view.TOOLS_MARGIN, view.TOOLS_MARGIN)

    buttons[2].click()
    assert view.zoom() == pytest.approx(1.25)

    # none of them, nor Delete, is on the toolbar any more
    on_bar = [a for bar in window.findChildren(QToolBar) for a in bar.actions()]
    for action in (
        window.tidy_action,
        window.zoom_in_action,
        window.zoom_out_action,
        window.fit_action,
        window.delete_action,
    ):
        assert action not in on_bar


def test_delete_still_works_from_the_key_and_the_menu(window):
    from PySide6.QtGui import QKeySequence

    scene = window.scene
    source = scene.add_component("source", "echo", None, None)
    scene.select(source.id)
    assert window.delete_action.shortcut() == QKeySequence(
        QKeySequence.StandardKey.Delete
    )
    assert window.delete_action in window.menuBar().actions()[1].menu().actions()
    window.delete_action.trigger()
    assert not window.workflow.nodes


def test_without_pyside_the_command_says_what_to_install(monkeypatch, capsys):
    import sys

    monkeypatch.setitem(sys.modules, "PySide6.QtCore", None)
    assert main([]) == 1
    err = capsys.readouterr().err
    assert "without its 'composer' extra" in err
    assert 'pip install "talkpipe[composer]"' in err


def test_without_a_display_the_command_says_so_instead_of_aborting(monkeypatch, capsys):
    import sys

    monkeypatch.setattr(sys, "platform", "linux")
    for name in ("DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM", "XDG_SESSION_TYPE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(
        QApplication, "exec", lambda *_: pytest.fail("the window was opened")
    )
    assert main(["--no-plugins", "--no-splash"]) == 1
    err = capsys.readouterr().err
    assert "found no display" in err
    assert "chatterlang_script" in err


def test_the_canvas_zooms_from_the_menu_within_limits(window):
    view = window.view
    assert view.zoom() == pytest.approx(1.0)
    assert [a.text() for a in window.view_menu.actions()[:4]] == [
        "Zoom In",
        "Zoom Out",
        "Actual Size",
        "Fit",
    ]
    window.zoom_in_action.trigger()
    assert view.zoom() == pytest.approx(1.25)
    assert window.statusBar().currentMessage() == "Zoom 125%"
    for _ in range(10):
        window.zoom_in_action.trigger()
    assert view.zoom() == pytest.approx(view.MAX_ZOOM)
    for _ in range(20):
        window.zoom_out_action.trigger()
    assert view.zoom() == pytest.approx(view.MIN_ZOOM)
    window.reset_zoom_action.trigger()
    assert view.zoom() == pytest.approx(1.0)
    assert window.statusBar().currentMessage() == "Zoom 100%"


def test_the_canvas_zooms_with_the_wheel_and_a_pinch(window):
    from PySide6.QtCore import QPoint, QPointF
    from PySide6.QtGui import QNativeGestureEvent, QPointingDevice, QWheelEvent

    view = window.view

    def wheel(delta, modifiers):
        event = QWheelEvent(
            QPointF(50, 50),
            QPointF(50, 50),
            QPoint(0, 0),
            QPoint(0, delta),
            Qt.MouseButton.NoButton,
            modifiers,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        view.wheelEvent(event)

    wheel(120, Qt.KeyboardModifier.ControlModifier)
    assert view.zoom() == pytest.approx(1.15)
    wheel(-120, Qt.KeyboardModifier.ControlModifier)
    assert view.zoom() == pytest.approx(1.0)
    wheel(120, Qt.KeyboardModifier.NoModifier)  # scrolls, does not zoom
    assert view.zoom() == pytest.approx(1.0)

    pinch = QNativeGestureEvent(
        Qt.NativeGestureType.ZoomNativeGesture,
        QPointingDevice.primaryPointingDevice(),
        2,
        QPointF(50, 50),
        QPointF(50, 50),
        QPointF(50, 50),
        0.2,
        QPointF(0, 0),
    )
    assert view.viewportEvent(pinch)
    assert view.zoom() == pytest.approx(1.2)


def test_the_splash_shows_the_logo_and_the_haiku(app):
    from talkpipe.app.composer.ui import splash

    assert splash.HAIKU == (
        "Raw data rushes,",
        "reborn in digital veins,",
        "insight blooms downstream.",
    )
    assert not splash.logo().isNull()
    plain = splash.splash_pixmap("1.2.3")
    assert (plain.width(), plain.height()) == (splash.WIDTH, splash.HEIGHT)
    dense = splash.splash_pixmap("1.2.3", 2.0)
    assert (dense.width(), dense.height()) == (2 * splash.WIDTH, 2 * splash.HEIGHT)
    # the logo is drawn: its blue is on the left, the dark ground in a corner
    image = plain.toImage()
    assert image.pixelColor(120, 150).blue() > 100
    assert image.pixelColor(600, 20).lightness() < 40


def test_the_splash_stays_in_front_of_other_windows(app):
    from talkpipe.app.composer.ui.splash import Splash

    flags = Splash("1.2.3").windowFlags()
    assert flags & Qt.WindowType.WindowStaysOnTopHint
    assert flags & Qt.WindowType.SplashScreen


def test_the_splash_closes_once_the_window_is_up(app, window):
    from talkpipe.app.composer.ui.splash import Splash

    shown = Splash("1.2.3")
    shown.show()
    window.show()
    shown.finish_after(window, minimum_ms=0)
    QTest.qWait(50)
    assert not shown.isVisible()


def test_the_composer_starts_behind_a_splash_unless_told_not_to(app, monkeypatch):
    from talkpipe.app.composer.ui import splash

    made = []
    monkeypatch.setattr(splash.Splash, "show", lambda self: made.append(self))
    monkeypatch.setattr(QApplication, "exec", lambda *_: 0)
    monkeypatch.setattr(MainWindow, "show", lambda self: None)
    assert main(["--no-plugins"]) == 0
    assert len(made) == 1
    assert main(["--no-plugins", "--no-splash"]) == 0
    assert len(made) == 1


def test_the_components_are_counted_as_they_are_read():
    from talkpipe.chatterlang import registry

    seen = []
    found = components.read_components(lambda done, total: seen.append((done, total)))
    total = len(registry.input_registry.list_entry_points()) + len(
        registry.segment_registry.list_entry_points()
    )
    assert total > 50
    assert seen == [(n, total) for n in range(total + 1)]
    assert found == components.load_components()


def test_the_splash_says_how_many_components_are_read(app):
    from talkpipe.app.composer.ui.splash import HEIGHT, WIDTH, Splash

    def bar(shown):
        app.processEvents()
        row = shown.grab().toImage().scaled(WIDTH, HEIGHT)
        return [row.pixelColor(x, HEIGHT - 11).name() for x in (40, WIDTH - 40)]

    shown = Splash("1.2.3")
    shown.show()
    assert shown.progress_text() == ""
    assert "#22c3ee" not in bar(shown)
    shown.set_progress(3, 10)
    assert shown.progress_text() == "Loading sources and segments: 3 of 10"
    part = bar(shown)
    assert part[0] == "#22c3ee"
    assert part[1] != "#22c3ee"
    # a click does not take it away while there is nothing else on screen
    QTest.mouseClick(shown, Qt.MouseButton.LeftButton)
    assert shown.isVisible()
    shown.set_progress(10, 10)
    assert bar(shown) == ["#22c3ee", "#22c3ee"]
    QTest.mouseClick(shown, Qt.MouseButton.LeftButton)
    assert not shown.isVisible()


def test_the_splash_shows_progress_until_the_components_are_read(app, monkeypatch):
    import threading

    from talkpipe.app.composer.app import _read_components
    from talkpipe.app.composer.ui.splash import Splash

    main_thread = threading.current_thread()
    seen = []

    def slow(progress):
        assert threading.current_thread() is not main_thread
        for done in range(4):
            progress(done, 3)
            while (done, 3) not in seen:  # until the splash has shown it
                QTest.qSleep(1)

    monkeypatch.setattr(components, "read_components", slow)
    monkeypatch.setattr(
        Splash, "set_progress", lambda self, done, total: seen.append((done, total))
    )
    _read_components(app, Splash("1.2.3"))
    # (0, 0), nothing read of nothing yet, is shown only when the splash
    # paints before the reader has reported anything: a race either way
    shown = [step for n, step in enumerate(seen) if step not in seen[:n]]
    assert [step for step in shown if step != (0, 0)] == [
        (0, 3),
        (1, 3),
        (2, 3),
        (3, 3),
    ]


def test_a_step_with_a_required_parameter_unset_is_marked(window, app):
    step = window.composer.add_step("echo", "source")
    app.processEvents()
    item = window.scene.items_by_id[step]
    assert item.missing == ("data",)
    assert "echo needs a value for 'data'" in item.toolTip()
    # the line under the title does not claim the defaults will do
    assert item.detail() == "settings needed"
    # it paints, with the mark on its corner
    picture = QPixmap(400, 200)
    picture.fill(QColor("#ffffff"))
    painter = QPainter(picture)
    painter.translate(20, 20)
    item.paint(painter, None, None)
    painter.end()
    corner = picture.toImage().pixelColor(20 + int(NODE_WIDTH) - 5, 19)
    assert corner.red() > 180
    assert corner.green() < 120
    # a white exclamation mark on it, not a cross (which reads as "close")
    image = picture.toImage()
    centre = 20 + int(NODE_WIDTH) - 5
    assert image.pixelColor(centre, 20 - 3 + 6).green() > 200  # the bar
    assert image.pixelColor(centre - 3, 20 - 3 + 5).green() < 120  # no diagonal

    window.composer.set_param(step, "data", "a,b")
    app.processEvents()
    assert item.missing == ()
    # an optional parameter left empty is not marked
    printer = window.composer.add_step("print")
    app.processEvents()
    assert window.scene.items_by_id[printer].missing == ()
    assert window.scene.items_by_id[printer].detail() == "default settings"


def test_the_list_can_show_what_comes_before_a_step(window, app):
    picker = window.picker
    lib = window.library
    # nothing on the canvas: nothing to list
    assert picker.fit_of(lib[("segment", "print")]) is None

    reader = window.scene.add_component("segment", "readFile", QPointF(300, 40))
    window.scene.select(reader.id)
    app.processEvents()
    assert picker.follows.isChecked()
    assert picker.follows.isEnabled()
    picker.precedes.trigger()
    assert window.list_before
    assert "Before <b>Read each file</b>" in picker.context.text()
    # listFiles emits the paths it asks for; a plain string may be one
    assert picker.fit_of(lib[("segment", "listFiles")]).shade == "yes"
    assert picker.fit_of(lib[("source", "echo")]).shade == "possible"
    assert picker.fit_of(lib[("source", "rss")]).status == "no"
    # what a pass-through emits depends on what it is given
    assert picker.fit_of(lib[("segment", "print")]).status == "unknown"
    assert "Emits this" in picker._items[("segment", "listFiles")].toolTip(0)
    assert not picker._groups["Start with"].isHidden()
    assert picker._groups["Start with"].isExpanded()
    shown = picker.visible_names("segment")
    assert {"listFiles", "llmEmbed"} <= set(shown)
    picker.only_fitting.setChecked(True)
    assert "rss" not in picker.visible_names("source")
    assert "echo" in picker.visible_names("source")
    picker.only_fitting.setChecked(False)

    # a double click puts the component in front of the step and links it
    picker.activated.emit("segment", "listFiles")
    app.processEvents()
    lister = window.scene.selected_node()
    assert lister.name == "listFiles"
    assert window.workflow.upstream_of(reader.id) == lister.id
    assert window.scene.items_by_id[reader.id].pos().x() > lister.x

    # ...and a source goes at the head of the pipeline
    picker.activated.emit("source", "echo")
    app.processEvents()
    source = window.scene.selected_node()
    assert window.workflow.upstream_of(lister.id) == source.id
    assert [n.name for n in window.workflow.chains()[0]] == [
        "echo",
        "listFiles",
        "readFile",
    ]

    # a source has nothing before it: the list is of what follows, and fixed
    assert not picker.precedes.isEnabled()
    assert picker.follows.isChecked()
    assert "After <b>Fixed values</b>" in picker.context.text()
    assert picker.fit_of(lib[("segment", "listFiles")]).status == "yes"
    assert window.list_before  # the choice is kept for the next segment
    window.scene.select(reader.id)
    app.processEvents()
    assert picker.precedes.isEnabled()
    assert picker.precedes.isChecked()
    assert "Before <b>Read each file</b>" in picker.context.text()

    # a step between two others
    picker.activated.emit("segment", "firstN")
    app.processEvents()
    assert [n.name for n in window.workflow.chains()[0]] == [
        "echo",
        "listFiles",
        "firstN",
        "readFile",
    ]
    # a source cannot go in the middle: it starts a pipeline of its own
    window.scene.select(reader.id)
    picker.activated.emit("source", "echo")
    app.processEvents()
    assert len(window.workflow.chains()) == 2


def test_with_nothing_selected_the_list_is_about_the_ends_of_the_pipeline(window, app):
    picker = window.picker
    lib = window.library
    chain(window, "echo", "listFiles", "readFile")
    window.scene.clearSelection()
    app.processEvents()
    assert picker.follows.isEnabled()
    assert "After <b>Read each file</b> (the last step" in picker.context.text()
    assert picker.fit_of(lib[("segment", "llmPrompt")]).status == "yes"
    # a double click continues the pipeline from there
    picker.activated.emit("segment", "llmPrompt")
    app.processEvents()
    assert [n.name for n in window.workflow.chains()[0]][-1] == "llmPrompt"

    window.scene.clearSelection()
    picker.precedes.trigger()
    app.processEvents()
    # it starts with a source, which nothing can come before
    assert "starts with <b>Fixed values</b>" in picker.context.text()
    assert picker.fit_of(lib[("segment", "listFiles")]) is None
    assert picker.precedes.isEnabled()  # still switchable

    # a pipeline that starts with a segment: what could feed it
    window.new_workflow()
    window.scene.add_component("segment", "readFile", QPointF(300, 40))
    window.scene.clearSelection()
    app.processEvents()
    assert "Before <b>Read each file</b> (the first step" in picker.context.text()
    assert picker.fit_of(lib[("segment", "listFiles")]).shade == "yes"
    picker.follows.trigger()
    assert "After <b>Read each file</b> (the last step" in picker.context.text()


def test_how_the_list_is_marked_is_chosen_from_its_menu(window):
    picker = window.picker
    offered = picker.more.menu().actions()
    assert {picker.follows, picker.precedes, picker.only_fitting} < set(offered)
    assert picker.follows.isChecked()  # what can follow is the default
    assert not picker.legend.isVisibleTo(window)


def test_each_tab_is_a_workflow_of_its_own(window, tmp_path):
    first = window.tab
    chain(window, "echo", "print")[0].params["data"] = "a"
    window.refresh()
    window.input_box.setPlainText("typed in the first")
    window.new_action.trigger()
    assert window.canvases.count() == 2
    assert window.tab is not first
    assert window.canvases.currentWidget() is window.view
    assert [window.canvases.tabText(i) for i in range(2)] == [
        "Untitled *",
        "Untitled 2",
    ]
    # nothing of the first: its steps, its history, its changes, its input
    assert window.script.text == ""
    assert not window.dirty
    assert not window.undo_action.isEnabled()
    assert window.input_box.toPlainText() == ""
    window.scene.add_component("segment", "firstN")
    assert "firstN" in window.script_view.toPlainText()
    window.save_to(tmp_path / "second.tpflow")
    assert window.canvases.tabText(1) == "second.tpflow"
    window.show_tab(first)
    assert window.script_view.toPlainText() == 'INPUT FROM echo[data="a"]\n| print'
    assert window.dirty
    assert window.undo_action.isEnabled()
    assert window.input_box.toPlainText() == "typed in the first"
    assert "Untitled *" in window.windowTitle()
    while window.undo_action.isEnabled():
        window.undo()
    assert window.workflow.nodes == {}
    (kept,) = window.tabs_open()[1].scene.workflow.nodes.values()
    assert kept.name == "firstN"


def test_what_is_being_typed_stays_with_the_tab_that_is_left(window):
    chain(window, "echo", "firstN")
    step = window.workflow.chains()[0][1]
    window.scene.select(step.id)
    window.inspector.editors["n"].setText("7")  # typed, not yet confirmed
    window.new_tab()
    assert step.params["n"] == 7
    assert window.workflow.nodes == {}


def test_a_tab_can_be_named_and_closed(window, tmp_path, monkeypatch):
    chain(window, "echo", "print")
    window.save_to(tmp_path / "flow.tpflow")
    window.rename_tab("Daily digest")
    assert window.canvases.tabText(0) == "Daily digest *"
    assert "Daily digest" in window.windowTitle()
    window.save()
    assert json.loads((tmp_path / "flow.tpflow").read_text())["settings"] == {
        "name": "Daily digest"
    }
    window.rename_tab("")
    assert window.canvases.tabText(0) == "flow.tpflow *"
    window.undo()
    assert window.canvases.tabText(0) == "Daily digest *"

    window.new_tab()
    window.scene.add_component("segment", "print")
    window.confirm_discard = True
    asked = []

    def cancel(*args, **kwargs):
        asked.append(args[2])
        return QMessageBox.StandardButton.Cancel

    monkeypatch.setattr(QMessageBox, "question", cancel)
    assert not window.close_tab(window.tabs_open()[1])
    assert "Untitled has unsaved changes" in asked[0]
    assert window.canvases.count() == 2
    window.confirm_discard = False
    window.close_tab_action.trigger()
    assert [t.name for t in window.tabs_open()] == ["Daily digest"]
    assert "echo" in window.script_view.toPlainText()
    # the last tab leaves an empty one behind
    window.canvases.tabCloseRequested.emit(0)
    assert [t.name for t in window.tabs_open()] == ["Untitled"]
    assert window.script_view.toPlainText() == ""
    window.scene.add_component("segment", "print")  # and it is wired up
    assert window.dirty


def test_tabs_run_at_once_and_say_which_is_running(window):
    slow = window.tab
    window.scene.add_component("source", "prompt")  # runs until told to stop
    window.rename_tab("slow")
    window.run()
    assert window.canvases.tabText(0) == "▶ slow *"
    assert window.running.text() == "▶ slow"
    window.new_tab()
    # the new tab's Run is its own
    assert window.run_action.isEnabled()
    assert not window.stop_action.isEnabled()
    assert not window.prompt_line.isEnabled()
    assert window.running.text() == "▶ slow"
    source, _ = chain(window, "echo", "print")
    source.params["data"] = "quick"
    window.refresh()
    window.run()
    wait_for_runner(window)
    assert "quick" in window.output.toPlainText()
    assert "quick" not in slow.output.toPlainText()
    assert window.canvases.tabText(1) == "Untitled 2 *"
    assert slow.runner.is_running()
    window.show_tab(slow)
    assert not window.run_action.isEnabled()
    assert window.stop_action.isEnabled()
    # the slow run asks for its line when it is ready for it
    wait_until(window.prompt_line.isEnabled)
    assert "Waiting for input" in window.output.toPlainText()
    # stopped from another tab, it is named in the status bar
    window.show_tab(window.tabs_open()[1])
    slow.runner.stop()
    if slow.mode:
        wait = QEventLoop()
        slow.runner.finished.connect(lambda *_: wait.quit())
        QTimer.singleShot(10000, wait.quit)
        wait.exec()
    assert window.statusBar().currentMessage() == "slow: Run stopped"
    assert window.canvases.tabText(0) == "slow *"
    assert window.running.text() == ""


def test_two_tabs_cannot_serve_on_one_port(window, monkeypatch):
    window.scene.add_component("segment", "print")
    window.rename_tab("first")
    window._on_started("serve")
    assert window.canvases.tabText(0) == "⇄ first *"
    assert window.running.text() == "⇄ first at http://localhost:2025"
    window.new_tab()
    window.scene.add_component("segment", "print")
    assert window.port.isEnabled()
    said = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: said.append(a[2]))
    window.serve()
    assert "first is being served on port 2025" in said[0]
    assert not window.runner.is_running()
    # each tab keeps its own port
    window.port.setValue(2031)
    window.show_tab(window.tabs_open()[0])
    assert window.port.value() == 2025
    assert not window.port.isEnabled()
    window._on_finished("serve", 0)
    assert window.running.text() == ""


def test_files_open_in_tabs_and_a_project_opens_them_together(
    window, tmp_path, monkeypatch
):
    (tmp_path / "flows").mkdir()
    for name, data in (("one", "1"), ("two", "2")):
        window.import_script(f'INPUT FROM echo[data="{data}"] | print')
        window.save_to(tmp_path / "flows" / f"{name}.tpflow")
    # the file open in the tab is not opened again
    window.open_file(tmp_path / "flows" / "two.tpflow")
    assert window.canvases.count() == 1
    window.open_file(tmp_path / "flows" / "one.tpflow")
    assert [t.name for t in window.tabs_open()] == ["two.tpflow", "one.tpflow"]
    assert 'data="1"' in window.script.text
    assert not window.dirty

    # a project cannot list a workflow that has no file
    window.new_tab()
    window.import_script('INPUT FROM echo[data="3"] | print')
    said = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: said.append(a[2]))
    window.save_project_dialog()
    assert "Untitled has not been saved" in said[0]
    window.close_tab()
    group = tmp_path / "both.tpproject"
    window.save_project(group)
    assert json.loads(group.read_text())["workflows"] == [
        str(Path("flows") / "two.tpflow"),
        str(Path("flows") / "one.tpflow"),
    ]

    other = MainWindow()
    other.confirm_discard = False
    monkeypatch.setattr(
        QFileDialog, "getOpenFileNames", lambda *a, **k: ([str(group)], "")
    )
    other.open_dialog()
    # the empty tab it started with was used, not left behind
    assert [t.name for t in other.tabs_open()] == ["two.tpflow", "one.tpflow"]
    assert 'data="1"' in other.script.text
    other.close()

    # what cannot be opened is reported, the rest still opens
    (tmp_path / "flows" / "two.tpflow").unlink()
    other = MainWindow()
    other.confirm_discard = False
    with pytest.raises(WorkflowError, match=r"Could not read two\.tpflow"):
        other.open_file(group)
    assert [t.name for t in other.tabs_open()] == ["one.tpflow"]
    other.close()
    (tmp_path / "bad.tpproject").write_text("[]")
    with pytest.raises(WorkflowError, match="not a project"):
        window.open_file(tmp_path / "bad.tpproject")
    # a tab group of an earlier pre-release: the workflows alone
    (tmp_path / "old.tpgroup").write_text('{"format": 1, "workflows": []}')
    window.open_file(tmp_path / "old.tpgroup")


def test_open_recent_lists_what_was_opened_or_saved_latest_first(
    window, tmp_path, monkeypatch
):
    from talkpipe.app.composer import settings

    settings.set_recent_files([])

    def entries() -> list[str]:
        window.recent_menu.aboutToShow.emit()
        return [a.text() for a in window.recent_menu.actions()]

    assert entries() == ["No recent files"]
    assert not window.recent_menu.actions()[0].isEnabled()

    tmp_path = tmp_path.resolve()  # the list holds full, resolved paths
    one, two = tmp_path / "one.tpflow", tmp_path / "two.tpflow"
    window.import_script('INPUT FROM echo[data="1"] | print')
    window.save_to(one)
    window.new_tab()
    window.import_script('INPUT FROM echo[data="2"] | print')
    window.save_to(two)
    group = tmp_path / "both.tpproject"
    window.save_project(group)
    assert settings.recent_files() == [str(p) for p in (group, two, one)]

    # opening again moves a file to the top; a group's workflows stay off
    other = MainWindow()
    other.confirm_discard = False
    other.open_file(one)
    assert settings.recent_files() == [str(p) for p in (one, group, two)]
    other.open_file(group)
    assert settings.recent_files() == [str(p) for p in (group, one, two)]
    other.close()

    # choosing an entry opens it
    window.close_tab()
    assert [t.name for t in window.tabs_open()] == ["one.tpflow"]
    assert entries()[:3] == [str(group), str(one), str(two)]
    window.recent_menu.actions()[2].trigger()
    assert [t.name for t in window.tabs_open()] == ["one.tpflow", "two.tpflow"]
    assert entries()[:3] == [str(two), str(group), str(one)]

    # one that is gone is reported and dropped from the list
    said = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: said.append(a[2]))
    gone = tmp_path / "gone.tpflow"
    settings.add_recent_file(str(gone))
    window.open_recent(str(gone))
    assert "Could not read gone.tpflow" in said[0]
    assert str(gone) not in settings.recent_files()

    # the list is capped, and Clear Menu empties it
    for n in range(settings.RECENT_LIMIT + 2):
        settings.add_recent_file(str(tmp_path / f"{n}.tpflow"))
    assert len(settings.recent_files()) == settings.RECENT_LIMIT
    assert entries()[-1] == "Clear Menu"
    window.recent_menu.actions()[-1].trigger()
    assert settings.recent_files() == []


def test_the_command_line_opens_each_file_in_a_tab(app, tmp_path, monkeypatch):
    for name in ("one", "two"):
        (tmp_path / f"{name}.tpflow").write_text(
            json.dumps(
                {
                    "format": 1,
                    "nodes": [{"id": "n1", "name": "print", "kind": "segment"}],
                    "links": [],
                }
            )
        )
    shown = []
    monkeypatch.setattr(MainWindow, "show", lambda self: shown.append(self))
    monkeypatch.setattr(QApplication, "exec", lambda *_: 0)
    args = [str(tmp_path / "one.tpflow"), str(tmp_path / "two.tpflow")]
    assert main(["--no-plugins", "--no-splash", *args]) == 0
    assert [t.name for t in shown[0].tabs_open()] == ["one.tpflow", "two.tpflow"]
    shown[0].close()


# -- testing the service a step relies on -----------------------------------


def wait_for_checks(window, timeout_ms=60000):
    loop = QEventLoop()
    poll = QTimer()
    poll.timeout.connect(lambda: window._checking or loop.quit())
    poll.start(50)
    QTimer.singleShot(timeout_ms, loop.quit)
    if window._checking:
        loop.exec()
    poll.stop()


def model_step(window, **params):
    """echo | llmPrompt with ``params``; eliza answers without a network."""
    _source, step = chain(window, "echo", "llmPrompt")
    for name, text in {"model": "Dr. Eliza", "source": "eliza", **params}.items():
        set_param(window, step, name, text)
    return step


def set_param(window, step, name, text):
    """Type a parameter of ``step`` into its form, as a user would."""
    window.scene.select(step.id)
    window.inspector.set_value(name, text)


def click_scene(window, pos):
    view = window.view
    QTest.mouseClick(
        view.viewport(), Qt.MouseButton.LeftButton, pos=view.mapFromScene(pos)
    )


def test_a_step_with_a_check_is_marked_untested(window):
    source, step = chain(window, "echo", "llmPrompt")
    items = window.scene.items_by_id
    # echo has no check; neither has a model step it cannot name a test for
    assert items[source.id].check is None
    assert window.check_state(step) == ("untested", "")
    assert items[step.id].check == "untested"
    assert "Not tested" in items[step.id].toolTip()
    # what has yet to be looked at is not a problem
    listed = [window.problems.item(i).text() for i in range(window.problems.count())]
    assert not any("tested" in text.lower() for text in listed)


def test_a_step_missing_a_parameter_shows_that_and_no_test_mark(window):
    _source, step = chain(window, "echo", "everyN")
    assert window.scene.items_by_id[step.id].missing
    component = window.component_for(step)
    window.library[("segment", "everyN")] = components.replace(
        component, check_params=()
    )
    window.refresh()
    item = window.scene.items_by_id[step.id]
    assert item.check is None
    assert not item.on_test_mark(item.mapToScene(item.badge().center()))
    assert not window.test_all_action.isEnabled()


def test_test_all_is_greyed_out_with_nothing_to_test(window):
    assert not window.test_all_action.isEnabled()
    chain(window, "echo", "print")
    assert not window.test_all_action.isEnabled()
    assert not window.test_step_action.isEnabled()
    step = window.scene.add_component("segment", "llmPrompt", QPointF(600, 300))
    assert window.test_all_action.isEnabled()
    assert window.test_step_action.isEnabled()  # the new step is selected
    window.scene.select(None)
    assert not window.test_step_action.isEnabled()
    window.scene.select(step.id)
    window.scene.delete_selection()
    assert not window.test_all_action.isEnabled()


def test_clicking_the_mark_tests_the_step(window):
    step = model_step(window)
    window.show()
    QApplication.processEvents()
    item = window.scene.items_by_id[step.id]
    window.scene.select(None)
    click_scene(window, item.mapToScene(item.badge().center()))
    assert window.check_state(step)[0] == "testing"
    assert item.check == "testing"
    wait_for_checks(window)
    state, found = window.check_state(step)
    assert (state, item.check) == ("passed", "passed")
    assert "Dr. Eliza" in found
    assert "Tested" in item.toolTip()


def test_clicking_the_body_still_selects_the_step(window):
    step = model_step(window)
    window.show()
    QApplication.processEvents()
    item = window.scene.items_by_id[step.id]
    window.scene.select(None)
    click_scene(window, item.mapToScene(item.body().center()))
    assert window.scene.selected_node() is step
    assert not window._checking
    assert window.check_state(step)[0] == "untested"


def test_a_failed_test_is_red_and_listed_under_problems(window):
    step = model_step(window, source="nowhere")
    window.test_steps([step.id])
    wait_for_checks(window)
    state, found = window.check_state(step)
    assert state == "failed"
    assert "'nowhere' is not supported" in found
    assert window.scene.items_by_id[step.id].check == "failed"
    listed = [window.problems.item(i).text() for i in range(window.problems.count())]
    assert any("llmPrompt: the test of its service failed" in t for t in listed)
    # it can be tested again from its mark, and still be run
    item = window.scene.items_by_id[step.id]
    assert item.on_test_mark(item.mapToScene(item.badge().center()))
    assert window.run_action.isEnabled()


def test_a_result_holds_until_what_it_depends_on_changes(window):
    step = model_step(window)
    window.test_all_steps()
    wait_for_checks(window)
    assert window.check_state(step)[0] == "passed"
    # the test does not depend on it
    set_param(window, step, "system_prompt", "Be brief.")
    assert window.scene.items_by_id[step.id].check == "passed"
    set_param(window, step, "model", "another")
    assert window.scene.items_by_id[step.id].check == "untested"
    set_param(window, step, "model", "Dr. Eliza")  # as tested before
    assert window.scene.items_by_id[step.id].check == "passed"
    window._settings_closed()  # a setting may have changed what it reaches
    assert window.scene.items_by_id[step.id].check == "untested"


def test_steps_set_alike_share_one_test(window):
    _source, first, second = chain(window, "echo", "llmPrompt", "llmPrompt")
    for step in (first, second):
        set_param(window, step, "model", "Dr. Eliza")
        set_param(window, step, "source", "eliza")
    window.test_all_steps()
    assert len(window._checking) == 1
    wait_for_checks(window)
    assert window.check_state(first)[0] == "passed"
    assert window.check_state(second)[0] == "passed"


def test_a_result_is_not_saved_with_the_workflow(window, tmp_path):
    step = model_step(window)
    window.test_steps([step.id])
    wait_for_checks(window)
    window.save_to(tmp_path / "flow.tpflow")
    assert "passed" not in (tmp_path / "flow.tpflow").read_text()


def test_a_check_declared_in_an_extra_module_is_run(window, tmp_path):
    module = tmp_path / "checked.py"
    module.write_text(
        "from talkpipe import register_segment, segment\n"
        "from talkpipe.pipe.check import CheckFailed, declare_check\n"
        "def _check(params):\n"
        "    if params['door'] != 'open':\n"
        "        raise CheckFailed('the door is ' + params['door'])\n"
        "    return 'the door is open'\n"
        "@register_segment('knockForTest')\n"
        "@declare_check(_check, depends_on=('door',))\n"
        "@segment()\n"
        "def knock(items, door: str = 'open', times: int = 1):\n"
        "    yield from items\n"
    )
    try:
        window.set_project_modules([str(module)])
        _source, step = chain(window, "echo", "knockForTest")
        assert window.component_for(step).check_params == ("door",)
        window.test_selected_step()
        wait_for_checks(window)
        assert window.check_state(step) == ("passed", "the door is open")
        set_param(window, step, "door", "shut")
        window.test_steps([step.id])
        wait_for_checks(window)
        assert window.check_state(step) == ("failed", "the door is shut")
    finally:
        from talkpipe.chatterlang import registry

        registry.segment_registry.all.pop("knockForTest", None)
        components.clear_caches()


def test_a_test_that_never_answers_is_given_up(window, tmp_path):
    module = tmp_path / "slow.py"
    module.write_text(
        "import time\n"
        "from talkpipe import register_segment, segment\n"
        "from talkpipe.pipe.check import declare_check\n"
        "@register_segment('sleepForTest')\n"
        "@declare_check(lambda params: time.sleep(60))\n"
        "@segment()\n"
        "def sleeper(items):\n"
        "    yield from items\n"
    )
    try:
        window.set_project_modules([str(module)])
        _source, step = chain(window, "echo", "sleepForTest")
        window.checker.timeout = 3
        window.test_steps([step.id])
        wait_for_checks(window)
        state, found = window.check_state(step)
        assert (state, found) == ("failed", "no answer within 3 seconds")
    finally:
        from talkpipe.chatterlang import registry

        window.checker.stop()
        registry.segment_registry.all.pop("sleepForTest", None)
        components.clear_caches()


def test_a_source_and_a_model_are_chosen_from_a_list(window, monkeypatch):
    from talkpipe.app.composer.ui import model_choices
    from talkpipe.llm import model_listing

    lists = model_choices.MODEL_LISTS
    monkeypatch.setattr(lists, "_found", {})
    asked = []

    def list_models(source=None, kind=None, fail_on_error=False):
        asked.append((source, kind))
        if source == "openai":
            raise RuntimeError("no API key")
        names = {"ollama": ["b", "a"], "eliza": ["Dr. Eliza"]}
        return [
            {"source": s, "model": m, "capabilities": None}
            for s, models in names.items()
            if source in (None, s)
            for m in models
        ]

    monkeypatch.setattr(model_listing, "list_models", list_models)
    _source, step = chain(window, "echo", "llmPrompt")
    window.scene.select(step.id)
    inspector = window.inspector
    assert set(inspector.lists) == {"model", "source"}

    def offered(name):
        """What a parameter's list shows once it has been looked up."""
        menu = inspector.lists[name]
        menu.aboutToShow.emit()

        def answered():
            # the answer reaches the form as a queued signal, after the lookup
            QApplication.processEvents()
            shown = [a.text() for a in menu.actions()]
            return not any(text.startswith("Looking for") for text in shown)

        wait_until(answered)
        return {a.text(): a for a in menu.actions() if a.text()}

    # while the provider is asked, the list says so
    inspector.lists["model"].aboutToShow.emit()
    looking = [a.text() for a in inspector.lists["model"].actions()]
    assert looking[0] == "Looking for the models of every source…"
    # no source anywhere: every source's models, and one brings its source
    models = offered("model")
    assert list(models)[:3] == ["Dr. Eliza  (eliza)", "a  (ollama)", "b  (ollama)"]
    models["a  (ollama)"].trigger()
    step.params.pop("multi_turn", None)  # set when it was added
    assert step.params == {"source": "ollama", "model": "a"}
    assert 'model="a"' in window.script_view.toPlainText()
    # the sources are the registered ones; the models follow the source
    assert {"ollama", "openai", "eliza"} <= set(offered("source"))
    assert list(offered("model")) == ["a", "b", "Look again"]
    # a source that cannot list its models says why, and typing still works
    offered("source")["openai"].trigger()
    failed = offered("model")
    assert "Could not list the models of openai: no API key" in failed
    assert not failed["Could not list the models of openai: no API key"].isEnabled()
    inspector.set_value("model", "typed-by-hand")
    assert step.params == {"source": "openai", "model": "typed-by-hand"}
    # the answer is kept until asked again
    before = len(asked)
    offered("model")["Look again"].trigger()
    offered("model")
    assert asked[-1] == ("openai", "completion")
    assert len(asked) == before + 1
    # a source set only in the settings is the one whose models are listed
    inspector.set_value("source", "")
    monkeypatch.setenv("TALKPIPE_default_model_source", "ollama")
    from talkpipe.util.config import reset_config

    reset_config()
    assert list(offered("model")) == ["a", "b", "Look again"]
    # other text parameters have no list
    assert "system_prompt" not in inspector.lists


def test_the_source_field_comes_before_the_model_field(window):
    # which models can be chosen depends on the source, so it is set first
    for name in ("llmPrompt", "llmEmbed"):
        _source, step = chain(window, "echo", name)
        window.scene.select(step.id)
        fields = list(window.inspector.editors)
        assert fields.index("source") == fields.index("model") - 1, name


# -- the Modules panel -------------------------------------------------------


def later(path, seconds=10):
    """Make a file look changed ``seconds`` after it was."""
    stamp = Path(path).stat().st_mtime + seconds
    os.utime(path, (stamp, stamp))


def come_back(window, monkeypatch):
    """The user returns to the window from another application."""
    monkeypatch.setattr(window, "isActiveWindow", lambda: True)
    QApplication.sendEvent(window, QEvent(QEvent.Type.ActivationChange))


def problem_texts(window):
    return [window.problems.item(i).text() for i in range(window.problems.count())]


@pytest.fixture
def no_global_modules():
    from talkpipe.app.composer import settings

    settings.set_global_modules([])
    yield settings
    settings.set_global_modules([])


def test_the_modules_panel_attaches_several_files_and_removes_them(
    window, tmp_path, monkeypatch, no_global_modules
):
    assert "Modules" in window.docks
    one, two = module_file(tmp_path, "panelOne"), module_file(tmp_path, "panelTwo")
    panel = window.modules_panel
    assert panel.rows() == []
    monkeypatch.setattr(
        QFileDialog, "getOpenFileNames", lambda *a, **k: ([one, two], "")
    )
    panel.attach_action.trigger()
    assert window.project_modules == [one, two]
    assert [(r.path, r.everywhere, r.status, r.components) for r in panel.rows()] == [
        (one, False, "loaded", "panelOne"),
        (two, False, "loaded", "panelTwo"),
    ]
    assert "panelOne" in window.picker.visible_names("segment")
    assert "panelOne_module.py loaded: panelOne" in window.statusBar().currentMessage()
    # nothing selected: nothing to remove
    assert not panel.remove_action.isEnabled()
    panel.select(one)
    assert panel.remove_action.isEnabled()
    panel.remove_action.trigger()
    assert window.project_modules == [two]
    assert [r.path for r in panel.rows()] == [two]
    assert ("segment", "panelOne") not in window.library
    assert Path(one).exists()  # the file is the user's


def test_files_dropped_on_the_modules_panel_are_attached(
    window, tmp_path, no_global_modules
):
    path = module_file(tmp_path, "dropped")
    data = QMimeData()
    data.setUrls(
        [QUrl.fromLocalFile(path), QUrl.fromLocalFile(str(tmp_path / "a.txt"))]
    )
    window.modules_panel.dropEvent(
        QDropEvent(
            QPointF(5, 5),
            Qt.DropAction.CopyAction,
            data,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
    )
    assert window.project_modules == [path]


def test_a_module_can_be_moved_between_the_project_and_global(
    window, tmp_path, no_global_modules
):
    path = module_file(tmp_path, "moved")
    window.attach_modules([path])
    panel = window.modules_panel
    panel.select(path)
    assert panel.everywhere_action.isEnabled()
    assert not panel.here_action.isEnabled()
    panel.everywhere_action.trigger()
    assert no_global_modules.global_modules() == [path]
    assert window.project_modules == []
    assert [(r.everywhere, r.status) for r in panel.rows()] == [(True, "loaded")]
    panel.select(path)
    panel.here_action.trigger()
    assert no_global_modules.global_modules() == []
    assert window.project_modules == [path]


def test_a_module_saved_in_an_editor_is_loaded_on_coming_back(
    window, tmp_path, monkeypatch, no_global_modules
):
    path = module_file(tmp_path, "edited")
    window.attach_modules([path])
    step = window.scene.add_component("segment", "edited")
    window.scene.select(step.id)
    assert "suffix" in window.inspector.editors
    picker = window.picker
    come_back(window, monkeypatch)
    assert window.picker is picker  # nothing changed: nothing rebuilt
    Path(path).write_text(
        MODULE.format(name="edited").replace("suffix", "ending")
        + MODULE.format(name="editedToo")
    )
    later(path)
    come_back(window, monkeypatch)
    assert ("segment", "editedToo") in window.library
    assert "ending" in window.inspector.editors
    assert "suffix" not in window.inspector.editors
    assert (
        "edited_module.py loaded: edited, editedToo"
        in window.statusBar().currentMessage()
    )
    # a component the file no longer has is an unknown one on the canvas
    Path(path).write_text(MODULE.format(name="editedToo"))
    later(path, 20)
    come_back(window, monkeypatch)
    assert ("segment", "edited") not in window.library
    assert any("'edited' is not a segment" in t for t in problem_texts(window))


def test_replacing_a_component_is_a_prominent_note_not_an_error(
    window, tmp_path, no_global_modules
):
    from talkpipe.app.composer.ui import theme

    path = module_file(tmp_path, "print")
    source, _ = chain(window, "echo", "print")
    source.params["data"] = "hi"
    window.attach_modules([path])
    note = 'print_module.py replaces the built-in segment "print"'
    assert note in window.statusBar().currentMessage()
    listed = window.problems.findItems(note, Qt.MatchFlag.MatchExactly)
    assert len(listed) == 1
    amber = theme.dot_icon(theme.FIT_COLOURS["possible"]).cacheKey()
    assert listed[0].icon().cacheKey() == amber
    assert window.modules_panel.rows()[0].components == (
        "print (replaces the built-in segment)"
    )
    assert f"{title_of('print')} (replaces the built-in segment)" in [
        item.text(0) for item in window.picker._items.values()
    ]
    component = window.library[("segment", "print")]
    assert "Replaces the built-in segment" in window.picker.help_html(component)
    # the only thing said about it: nothing is wrong with the workflow
    assert problem_texts(window) == [note]
    window.detach_modules([path])
    assert window.library[("segment", "print")].replaces == ""
    assert note not in problem_texts(window)


def test_a_module_that_stops_loading_is_shown_as_out_of_sync(
    window, tmp_path, monkeypatch, no_global_modules
):
    path = module_file(tmp_path, "stale")
    window.attach_modules([path])
    step = window.scene.add_component("segment", "stale")
    assert not window.out_of_sync.text()
    Path(path).write_text(
        MODULE.format(name="stale") + "\nraise RuntimeError('typo')\n"
    )
    later(path)
    come_back(window, monkeypatch)
    # the last good version is still there to work with
    assert ("segment", "stale") in window.library
    row = window.modules_panel.rows()[0]
    assert row.status.startswith("out of sync (last loaded ")
    assert "typo" in row.detail
    assert "Run and Serve read the file itself" in row.detail
    assert window.out_of_sync.text() == "Out of sync: stale_module.py"
    assert not window.out_of_sync.isHidden()
    texts = problem_texts(window)
    assert any(
        t.startswith("stale_module.py is out of sync: RuntimeError: typo")
        for t in texts
    )
    assert any(t.startswith("stale: stale_module.py no longer loads") for t in texts)
    assert window.tabs.currentWidget() is window.problems
    assert "could not be loaded" in window.statusBar().currentMessage()
    assert "stale (out of sync)" in [
        item.text(0) for item in window.picker._items.values()
    ]
    assert window.scene.items_by_id[step.id].severity == "possible"
    # fixed: nothing left of it
    Path(path).write_text(MODULE.format(name="stale"))
    later(path, 20)
    come_back(window, monkeypatch)
    assert window.modules_panel.rows()[0].status == "loaded"
    assert window.out_of_sync.isHidden()
    assert problem_texts(window) == []


def test_new_module_writes_a_file_to_start_from_and_opens_it(
    window, tmp_path, monkeypatch, no_global_modules
):
    opened = []
    monkeypatch.setattr(
        "talkpipe.app.composer.ui.main_window.QDesktopServices.openUrl",
        lambda url: opened.append(url.toLocalFile()) or True,
    )
    target = tmp_path / "my_segments.py"
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        lambda *a, **k: (str(target.with_suffix("")), ""),
    )
    window.new_module_action.trigger()
    assert opened == [str(target)]
    assert window.project_modules == [str(target)]
    # another test may have left a shout of its own registered
    assert window.modules_panel.rows()[0].components.startswith("countTo, shout")
    assert window.modules_panel.selected() == [str(target)]
    # annotated, so the composer knows what each takes and emits
    assert window.library["segment", "shout"].emits == "str"
    assert window.library["source", "countTo"].emits == "int"
    assert window.library["source", "countTo"].params[0].description
    # what it offers runs as it is
    source = window.scene.add_component("source", "countTo")
    shout = window.scene.add_component("segment", "shout", None, source.id)
    window.scene.add_component("segment", "print", None, shout.id)
    assert [t for t in problem_texts(window) if "replaces" not in t] == []
    window.run()
    wait_for_runner(window)
    assert window.output.toPlainText().split() == ["1!", "2!", "3!"]
    # Edit opens the selected file again
    window.modules_panel.edit_action.trigger()
    assert opened == [str(target)] * 2


def test_modules_declined_on_opening_are_listed_and_can_be_loaded(
    window, tmp_path, monkeypatch, no_global_modules
):
    path = module_file(tmp_path, "declined")
    saved = tmp_path / "flow.tpflow"
    saved.write_text(
        json.dumps(
            {"format": 1, "nodes": [], "links": [], "settings": {"modules": [path]}}
        )
    )
    window.confirm_discard = True
    allowed_while_asking = []

    def decline(*args, **kwargs):
        # coming back from the question must not load what it asks about
        allowed_while_asking.append(window.all_modules())
        return QMessageBox.StandardButton.No

    monkeypatch.setattr(QMessageBox, "question", decline)
    window.load(saved)
    window.confirm_discard = False
    assert allowed_while_asking == [[]]
    panel = window.modules_panel
    assert [(r.status, r.declined) for r in panel.rows()] == [
        ("not loaded (declined)", True)
    ]
    assert panel.load_action.isVisible()
    come_back(window, monkeypatch)
    assert ("segment", "declined") not in window.library
    panel.load_action.trigger()
    assert ("segment", "declined") in window.library
    assert panel.rows()[0].status == "loaded"
    assert not panel.load_action.isVisible()


def test_a_project_records_its_modules_and_not_the_global_ones(
    window, tmp_path, monkeypatch, no_global_modules
):
    settings = no_global_modules
    tmp_path = tmp_path.resolve()  # the project names full, resolved paths
    shared = module_file(tmp_path, "projectShared")
    own = module_file(tmp_path, "projectOwn")
    (tmp_path / "flows").mkdir()
    window.attach_modules([shared], everywhere=True)
    window.attach_modules([own])
    window.save_to(tmp_path / "flows" / "one.tpflow")
    window.new_tab()
    window.save_to(tmp_path / "flows" / "two.tpflow")
    project = tmp_path / "flows" / "both.tpproject"
    window.save_project(project)
    data = json.loads(project.read_text())
    assert data["workflows"] == ["one.tpflow", "two.tpflow"]
    assert data["modules"] == [str(Path("..") / "projectOwn_module.py")]
    assert window.project_path == project
    assert "both" in window.windowTitle()
    settings.set_global_modules([])

    asked = []

    def opened(answer):
        monkeypatch.setattr(
            QMessageBox, "question", lambda *a, **k: asked.append(a[2]) or answer
        )
        other = MainWindow()
        other.open_file(project)  # asks: confirm_discard is on
        other.confirm_discard = False
        return other

    # one question for the whole project
    other = opened(QMessageBox.StandardButton.Yes)
    assert len(asked) == 1
    assert own in asked[0]
    assert [t.name for t in other.tabs_open()] == ["one.tpflow", "two.tpflow"]
    assert other.project_modules == other.all_modules() == [own]
    assert ("segment", "projectOwn") in other.library
    assert settings.global_modules() == []  # a project leaves the settings alone
    # one project at a time: another one takes the place of this one
    (tmp_path / "empty.tpproject").write_text('{"format": 2, "workflows": []}')
    other.open_file(tmp_path / "empty.tpproject")
    assert [t.name for t in other.tabs_open()] == ["Untitled"]
    assert other.project_modules == []
    assert ("segment", "projectOwn") not in other.library
    other.close()

    # declined: listed, not loaded, and the panel can load them later
    del asked[:]
    other = opened(QMessageBox.StandardButton.No)
    assert len(asked) == 1
    assert other.project_modules == [own]
    assert other.all_modules() == []
    assert [r.declined for r in other.modules_panel.rows()] == [True]
    other.close()


def test_a_projects_modules_work_in_every_tab(window, tmp_path, no_global_modules):
    path = module_file(tmp_path, "tabbed")
    window.attach_modules([path])
    first = window.tab
    window.new_tab()
    assert [r.path for r in window.modules_panel.rows()] == [path]
    assert window.all_modules() == [path]
    window.close_tab(first)
    assert ("segment", "tabbed") in window.library
    # New Project lets go of them
    window.new_project_action.trigger()
    assert window.project_modules == []
    assert window.modules_panel.rows() == []
    assert ("segment", "tabbed") not in window.library


def test_closing_asks_about_project_modules_that_are_not_saved(
    window, tmp_path, monkeypatch, no_global_modules
):
    path = module_file(tmp_path, "unsaved")
    window.confirm_discard = True
    asked = []
    answer = QMessageBox.StandardButton.Cancel
    monkeypatch.setattr(
        QMessageBox, "question", lambda *a, **k: asked.append(a[1]) or answer
    )
    assert window.close_project()  # nothing to lose: no question
    assert asked == []
    window.attach_modules([path])
    assert not window.close_project()
    assert asked == ["Unsaved project"]
    assert window.project_modules == [path]
    # saved with the project, there is nothing to ask about
    window.save_project(tmp_path / "kept.tpproject")
    assert window.close_project()
    assert asked == ["Unsaved project"]
    assert window.project_path is None
    window.confirm_discard = False


def test_the_file_named_in_a_components_help_leads_to_its_row(
    window, tmp_path, no_global_modules
):
    path = module_file(tmp_path, "linked")
    window.attach_modules([path])
    window.picker.show_component("segment", "linked")
    assert path in window.picker.help.toHtml()
    window.modules_panel.select("")
    window.picker.help.anchorClicked.emit(QUrl("#module"))
    assert window.modules_panel.selected() == [path]


def test_a_step_that_only_sets_something_up_shows_no_input_box(window):
    from talkpipe.chatterlang import registry
    from talkpipe.pipe import core
    from talkpipe.pipe.category import declare_setup

    @registry.register_segment("defineForUiTest")
    @declare_setup()
    @core.segment()
    def defineForUiTest(items, name: str = ""):
        """Define something by name; items pass through."""
        yield from items

    try:
        window.reload_library()
        window.import_script(
            'INPUT FROM echo[data="a"] | print; | defineForUiTest[name="t"]'
        )
        # not first: it still receives nothing, and needs nothing
        assert not any("starts with a segment" in p for p in window.composer.problems())
        window.import_script(
            '| defineForUiTest[name="t"]; INPUT FROM echo[data="a"] | print',
            replace=True,
        )
        # which is what shows the input box and, empty, the notice of a run
        assert not window.needs_input()
        window.import_script("| firstN[n=1] | print", replace=True)
        assert window.needs_input()
    finally:
        registry.segment_registry._registry.pop("defineForUiTest", None)


def test_a_question_of_a_workflow_is_not_titled_untitled(window, monkeypatch):
    titles = []

    def asked(parent, title, widget, props):
        titles.append(title)
        return True, "x"

    monkeypatch.setattr(
        "talkpipe.app.composer.ui.main_window.interaction.answer", asked
    )
    window.tab.runner.reply = lambda *a: None
    window._on_asked("1", "text", {"label": "Which team?"}, window.tab)
    window.workflow.settings["name"] = "Tickets"
    window._on_asked("2", "text", {"label": "Which team?"}, window.tab)
    assert titles == ["The workflow asks", "Tickets asks"]


def test_the_startup_windows_come_to_the_front_once_on_screen(app, monkeypatch):
    """Raised from its show event, before it was on the screen, the splash
    stayed behind the terminal on a Mac."""
    from talkpipe.app.composer import app as startup

    seen = []
    monkeypatch.setattr(
        startup, "to_front", lambda w: seen.append((type(w).__name__, w.isVisible()))
    )
    monkeypatch.setattr(QApplication, "exec", lambda *_: 0)
    try:
        assert main(["--no-plugins"]) == 0
        assert seen == [("Splash", True), ("MainWindow", True)]
        raised = []
        widget = type(
            "W",
            (),
            {
                "raise_": lambda s: raised.append("raise"),
                "activateWindow": lambda s: raised.append("activate"),
            },
        )()
        monkeypatch.undo()
        startup.to_front(widget)
        assert raised == ["raise", "activate"]
    finally:
        for top in QApplication.topLevelWidgets():
            if type(top).__name__ in ("Splash", "MainWindow") and top.isVisible():
                top.confirm_discard = False
                top.close()


def test_fit_wraps_a_workflow_wider_than_the_window(window, app):
    """It ran off the edge of the canvas, or shrank to fit."""
    steps = " | ".join(f"firstN[n={n}]" for n in range(1, 11))
    window.import_script(f'INPUT FROM echo[data="a"] | {steps} | print')
    script = window.script_view.toPlainText()
    window.resize(1500, 900)
    window.show()
    app.processEvents()
    scene, view = window.scene, window.view
    chain = window.workflow.chains()[0]
    assert len({n.y for n in chain}) == 1
    window.fit_action.trigger()
    app.processEvents()
    assert window.script_view.toPlainText() == script
    assert len({n.y for n in chain}) > 1
    shown = view.mapToScene(view.viewport().rect()).boundingRect()
    assert all(
        shown.contains(i.sceneBoundingRect()) for i in scene.items_by_id.values()
    )
    assert view.zoom() >= view.READABLE  # still readable, not shrunk to fit
    # the link from the end of a row runs between the rows to the next one
    last = max((n for n in chain if n.y == chain[0].y), key=lambda n: n.x)
    after = chain[chain.index(last) + 1]
    link = scene.links[(last.id, after.id)]
    assert link.goes_round()
    middle = link.path().pointAtPercent(0.5)
    assert last.y + NODE_HEIGHT < middle.y() < after.y
    straight = scene.links[(chain[0].id, chain[1].id)]
    assert not straight.goes_round()
    # a workflow that fits is left as it is; Tidy lines it up again
    placed = [(n.x, n.y) for n in chain]
    window.fit_action.trigger()
    assert [(n.x, n.y) for n in chain] == placed
    window.tidy_action.trigger()
    assert len({n.y for n in chain}) == 1
    window.undo()
    assert [(n.x, n.y) for n in window.workflow.chains()[0]] == placed
