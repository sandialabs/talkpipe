"""The way through the window: data in, the rows at every step, a step of
your own, and out. No display, no model."""

import csv
import json
import os
import time
import zipfile
from pathlib import Path

import pytest
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
)

from talkpipe.app.composer import settings, use
from talkpipe.app.composer.builtin import export
from talkpipe.app.composer.examples import EXAMPLES
from talkpipe.app.composer.importer import script_in, workflow_from_script
from talkpipe.app.composer.items import emptied
from talkpipe.app.composer.model import WorkflowError
from talkpipe.app.composer.ui import items as items_ui
from talkpipe.app.composer.ui import workbench
from talkpipe.app.composer.ui.dialogs import AddStepDialog
from talkpipe.app.composer.ui.main_window import MainWindow
from talkpipe.app.composer.ui.start import OpenTable
from talkpipe.app.composer.ui.workbench import request_text
from talkpipe.util.config import reset_config

FILE = "Machine 7\n\nheat,y\nA,872\nB,1105\nB,\nB,998\n"


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app):
    w = MainWindow(load_plugins=False)
    w.confirm_discard = False
    yield w
    w.close()
    w.deleteLater()


@pytest.fixture
def table(tmp_path):
    path = tmp_path / "t.csv"
    path.write_text(FILE)
    return str(path)


def settle(done, seconds=60):
    end = time.monotonic() + seconds
    while not done():
        assert time.monotonic() < end, "it took too long"
        QApplication.processEvents()
        time.sleep(0.01)
    QApplication.processEvents()


def ran(window):
    settle(lambda: not window.runner.is_running())


def shown(window):
    return {item.node.name: item.rows for item in window.scene.items_by_id.values()}


def by_name(window, name):
    return next(n for n in window.workflow.nodes.values() if n.name == name)


def card(window, name):
    return window.scene.items_by_id[by_name(window, name).id]


def rows_at(window, name):
    return window.workbench.bench().rows[by_name(window, name).id].rows


@pytest.fixture
def strong(window, table):
    """A filter and an average on the table, run once."""
    window.composer.import_script(
        f'INPUT FROM readTable[path="{table}", header_row=3] '
        '| keepWhere[field="y", compare=">", value=900] '
        '| summarizeBy[by="heat", value="y", stats="count,mean"]',
        True,
    )
    window.run()
    ran(window)
    return window


def test_an_empty_canvas_asks_what_there_is(window):
    cover = window.view.cover
    assert cover.isVisibleTo(window.view)
    assert len(cover.examples) == len(EXAMPLES)
    cover.blank.click()
    assert not cover.isVisibleTo(window.view)


def test_a_workflow_can_start_from_what_is_typed(window):
    window.view.cover.buttons["prompt"].click()
    assert window.script.text.strip() == "INPUT FROM prompt"
    assert not window.runner.is_running()
    assert window.has_prompt()


def test_nothing_runs_until_run_is_pressed(window, table, tmp_path, monkeypatch):
    started = []
    monkeypatch.setattr(window.runner, "run", lambda *a, **k: started.append(a))
    bench = window.workbench
    bench.start_with("readTable", {"path": table})
    window.composer.add_step("writeCsv", params={"fname": str(tmp_path / "o")})
    window.use_dialog()
    bench.dialog.name.setText("saved")
    bench.dialog.save_it()
    assert not bench.dialog.process.processId()
    bench.dialog.reject()
    assert not started
    assert not (tmp_path / "o").exists()
    assert window.tabs.currentWidget() is bench.pane
    window.run()
    assert len(started) == 1


def test_opening_a_table_shows_it_first_and_then_its_rows(window, table):
    window.workbench.open_table(table)
    dialog = window.workbench.dialog
    assert isinstance(dialog, OpenTable)
    assert dialog.header.value() == 3  # guessed: the machine's lines are above
    assert "Read as numbers: y." in dialog.said.text()
    assert "'y' is empty in 1 item." in dialog.said.text()
    dialog.header.setValue(4)  # wrong: the first row is taken for names
    assert "872" in dialog.table.table.columns
    dialog.lines.cellClicked.emit(2, 0)
    dialog.accept()
    assert not window.runner.is_running()
    assert shown(window) == {"readTable": ""}
    window.run()
    ran(window)
    assert shown(window) == {"readTable": "4 items"}
    assert not window.view.cover.isVisibleTo(window.view)
    assert window.workbench.pane.after.table.columns == ["heat", "y"]


def test_a_file_that_is_no_table_is_refused(window, tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{")
    dialog = OpenTable(str(bad))
    assert dialog.problem
    assert not dialog.use.isEnabled()


def test_a_run_leaves_the_rows_at_every_step(strong):
    assert shown(strong) == {
        "readTable": "4 items",
        "keepWhere": "2 items",
        "summarizeBy": "1 item",
    }
    keep = by_name(strong, "keepWhere")
    strong.scene.select(keep.id)
    pane = strong.workbench.pane
    pane.show_view("Before")
    assert len(pane.before.table.rows) == 4
    pane.show_view("After")
    assert [r["y"] for r in pane.after.table.rows] == [1105, 998]
    # the form offers the columns there are
    menu = strong.inspector.lists_of_columns["field"]
    menu.aboutToShow.emit()
    assert [(a.text(), a.isChecked()) for a in menu.actions()] == [
        ("heat", False),
        ("y", True),
    ]
    assert (
        [a.text() for a in strong.inspector.lists["compare"].actions()]
        if ("compare" in strong.inspector.lists)
        else True
    )


def test_a_change_marks_what_is_from_before_it_and_runs_from_there(strong):
    keep, last = by_name(strong, "keepWhere"), by_name(strong, "summarizeBy")
    strong.scene.select(keep.id)
    strong.inspector.set_value("value", "1000")
    items = strong.scene.items_by_id
    assert [i.stale for i in items.values()] == [False, True, True]
    assert strong.workbench.cannot_start(last.id)  # what is before it is old
    assert not strong.workbench.cannot_start(keep.id)
    assert strong.run_from_action.isEnabled()
    strong.run_from_action.trigger()
    ran(strong)
    assert not any(i.stale for i in items.values())
    assert rows_at(strong, "summarizeBy") == [
        {"heat": "B", "count": 1, "mean y": 1105.0, "blanks": 0}
    ]


def test_starting_again_from_kept_rows_gives_the_same_each_time(window, table):
    # lambda with set_as writes into the row it is given: the rows kept
    # before it must not have its column
    window.composer.import_script(
        f'INPUT FROM readTable[path="{table}", header_row=3] '
        '| lambda[expression="1", set_as="new"]',
        True,
    )
    window.run()
    ran(window)
    assert "new" not in rows_at(window, "readTable")[0]
    window.scene.select(by_name(window, "lambda").id)
    found = []
    for _ in range(2):
        window.workbench.run_from_selected()
        ran(window)
        found.append(rows_at(window, "lambda"))
    assert found[0] == found[1]
    assert "new" in found[0][0]
    assert "new" not in rows_at(window, "readTable")[0]


def test_a_step_that_stops_is_selected_and_says_why(window, table):
    window.composer.import_script(
        f'INPUT FROM readTable[path="{table}", header_row=3] '
        '| keepWhere[field="Y", compare=">", value=900] | print',
        True,
    )
    window.run()
    ran(window)
    assert window.scene.selected_node().name == "keepWhere"
    assert "Y" in window.workbench.pane.note.text()
    assert window.tabs.currentWidget() is window.workbench.pane


def test_numbers_as_text_are_noticed_and_read(window, tmp_path):
    path = tmp_path / "n.jsonl"
    path.write_text("".join(json.dumps({"y": v}) + "\n" for v in ("9", "10")))
    window.composer.import_script(f'INPUT FROM readTable[path="{path}"]', True)
    window.scene.select(by_name(window, "readTable").id)
    window.run()
    ran(window)
    pane = window.workbench.pane
    assert "numbers written as text" in pane.note.text()
    pane.fix.click()
    assert by_name(window, "asNumbers").params == {"fields": "y"}
    window.run()
    ran(window)
    assert [r["y"] for r in rows_at(window, "asNumbers")] == [9, 10]


def test_a_few_rows_are_the_same_few_each_time(window, tmp_path):
    path = tmp_path / "many.csv"
    path.write_text("n\n" + "".join(f"{i}\n" for i in range(200)))
    window.composer.import_script(f'INPUT FROM readTable[path="{path}"]', True)
    picked = []
    for _ in range(2):
        window.run_few_action.trigger()
        ran(window)
        picked.append([r["n"] for r in rows_at(window, "readTable")])
    assert picked[0] == picked[1]
    assert len(picked[0]) == 20
    assert picked[0][-1] > 20  # not just the first ones


def test_what_is_not_ready_is_not_run(window, table):
    window.composer.import_script(
        f'INPUT FROM readTable[path="{table}"] | keepWhere', True
    )
    window.run()
    assert not window.runner.is_running()
    assert window.scene.selected_node().name == "keepWhere"
    assert window.tabs.currentWidget() is window.problems


def test_a_model_step_without_a_model_asks_for_one(window, table, monkeypatch):
    from talkpipe.app.composer.ui import choose_model, workbench

    monkeypatch.setattr(workbench, "get_config", dict)
    monkeypatch.setattr(
        choose_model.MODEL_LISTS,
        "get",
        lambda *_: [("eliza", "Dr. Eliza"), ("ollama", "small")],
    )
    window.composer.import_script(
        f'INPUT FROM readTable[path="{table}", header_row=3] '
        '| classify[field="heat", labels="a,b"]',
        True,
    )
    window.run()
    dialog = window.workbench.dialog
    assert not window.runner.is_running()
    assert dialog.models.count() == 1  # a scripted stand-in is not offered
    assert not dialog.use.isEnabled()
    dialog.models.setCurrentRow(0)
    assert dialog.chosen() == ("small", "ollama")
    started = []
    monkeypatch.setattr(window.workbench, "run", lambda *_: started.append(True))
    dialog.accept()
    assert by_name(window, "classify").params["model"] == "small"
    assert started


# -- steps of the user's own ----------------------------------------------------


def keep(window, name="Strong ones"):
    window.workbench.keep()
    dialog = window.workbench.dialog
    dialog.name.setText(name)
    dialog.about.setText("Mean of the strong ones.")
    tick, called, about = dialog.settings.rows[2]
    tick.setChecked(True)
    called.setText("limit")
    about.setText("The least yield")
    dialog.accept()


def test_a_good_run_offers_to_keep_the_steps(strong):
    banner = strong.workbench.banner
    assert "Export the workflow" in banner.text.text()
    assert "keep these 2 steps as one" in banner.text.text()
    assert banner.buttons[0].text() == "Export…"
    banner.buttons[-1].click()
    assert not banner.text.text()


def test_the_suggestion_to_export_can_be_stopped_and_brought_back(strong):
    export.plugin(strong.composer)
    banner = strong.workbench.banner
    banner.buttons[0].click()
    [dock] = [p for p in strong.composer.panes() if p.windowTitle() == "Export"]
    assert not dock.isHidden()
    assert banner.again.isChecked()
    banner.again.click()
    assert not banner.text.text()
    assert not settings.suggest_export()
    strong.run()
    ran(strong)
    assert not banner.text.text()

    strong.settings_dialog()
    dialog = strong._settings_dialog
    assert not dialog.suggest_export.isChecked()
    dialog.suggest_export.setChecked(True)
    dialog.accept()
    assert settings.suggest_export()
    assert "Export the workflow" in banner.text.text()
    assert banner.again.isChecked()
    dock.widget().copy()  # it is taken along
    assert not banner.text.text()


def test_steps_are_kept_folded_opened_changed_and_used(strong, monkeypatch):
    before = rows_at(strong, "summarizeBy")
    keep(strong)
    file = settings.my_steps_folder() / "strong_ones.py"
    assert "-> Iterator[dict[str, Any]]:" in file.read_text()
    assert [n.name for n in strong.workflow.chains()[0]] == ["readTable", "strong_ones"]
    assert strong.picker.tree.topLevelItem(0).text(0) == "My steps"
    assert strong.picker.tree.topLevelItem(0).child(0).text(0) == "Strong ones"
    assert rows_at(strong, "strong_ones") == before  # no need to run again
    strong.run()
    ran(strong)
    assert rows_at(strong, "strong_ones") == before

    # inside it, with the rows it is given
    outer = strong.tab
    one = by_name(strong, "strong_ones")
    strong.workbench.open_step(one.id)
    assert strong.tab is not outer
    assert "inside" in strong.workbench.banner.text.text()
    strong.run()
    ran(strong)
    assert shown(strong) == {"keepWhere": "2 items", "summarizeBy": "1 item"}
    inner = by_name(strong, "keepWhere")
    strong.scene.select(inner.id)
    strong.inspector.set_value("value", "1000")
    assert strong.dirty
    assert strong.workbench.users_of("strong_ones") == [outer.name]
    strong.save()
    assert not strong.dirty
    assert '"The least yield"] = 1000' in file.read_text()

    # and the analysis that uses it does what it does now
    strong.show_tab(outer)
    strong.run()
    ran(strong)
    assert rows_at(strong, "strong_ones")[0]["count"] == 1
    # opening it again goes to the tab that has it
    strong.workbench.open_step(one.id)
    assert len(strong.tabs_open()) == 2


def test_a_name_that_is_taken_is_refused(strong):
    strong.workbench.keep()
    dialog = strong.workbench.dialog
    dialog.name.setText("sort by")
    assert dialog.save.isEnabled()
    dialog.name.setText("print")
    assert not dialog.save.isEnabled()
    assert "already has a step called print" in dialog.problem.text()


def test_undo_takes_the_steps_back_out(strong):
    keep(strong)
    strong.undo()
    assert [n.name for n in strong.workflow.chains()[0]] == [
        "readTable",
        "keepWhere",
        "summarizeBy",
    ]


def test_only_the_steps_that_are_used_go_into_a_run(strong):
    keep(strong)
    file = str(settings.my_steps_folder() / "strong_ones.py")
    assert file in strong.workbench.modules_to_run()
    strong.new_tab()
    assert file in strong.all_modules()
    assert file not in strong.workbench.modules_to_run()


def test_a_step_someone_sent_joins_the_users_own(window, tmp_path, monkeypatch):
    sent = tmp_path / "sent.py"
    sent.write_text(
        "from talkpipe import register_segment, segment\n\n\n"
        '@register_segment("same")\n@segment()\ndef same(items):\n'
        '    """Nothing changes."""\n    yield from items\n'
    )
    window.workbench.open_sent(str(sent))
    assert "same" in window.my_steps
    # a corrected version, in an answer with talk around it, takes its place
    fixed = sent.read_text().replace("Nothing changes", "Still nothing")
    answer = tmp_path / "answer.py"
    answer.write_text(f"Here is the file:\n```python\n{fixed}```\nEnjoy!\n")
    window.workbench.open_sent(str(answer))
    assert "Still nothing" in window.my_steps["same"].read_text()
    told = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a: told.append(a[2]))
    taken = tmp_path / "taken.py"
    taken.write_text(sent.read_text().replace("same", "sortBy"))
    window.workbench.open_sent(str(taken))
    assert "already has a step called sortBy" in told[0]
    other = tmp_path / "other.py"
    other.write_text("x = 1\n")
    window.workbench.open_sent(str(other))
    assert "does not define a step" in told[1]


def test_a_step_is_replaced_by_one_that_does_the_same_kind_of_thing(strong):
    keep_step = by_name(strong, "keepWhere")
    names = [c.name for c in strong.workbench.alternatives(keep_step)]
    assert "sortBy" in names
    assert "readTable" not in names
    menu = strong.workbench.menu_for(keep_step.id)
    assert "Replace with" in [a.text() for a in menu.actions()]
    strong.workbench.replace_step(keep_step.id, "sortBy")
    assert by_name(strong, "sortBy").params == {"field": "y"}  # what both have


# -- taking it away ----------------------------------------------------------------


def test_the_copy_is_saved_tried_and_compared(strong, tmp_path):
    keep(strong)
    strong.run()
    ran(strong)
    strong.use_dialog()
    dialog = strong.workbench.dialog
    dialog.name.setText("Strong mean")
    assert not dialog.ways.isVisibleTo(dialog)
    dialog.save_it()
    assert not dialog.process.processId()  # it runs when asked to, not before
    assert "runs every step again" in dialog.verdict.text()
    dialog.try_it.click()
    settle(lambda: dialog.try_it.isEnabled())
    assert dialog.verdict.text() == (
        "The copy works on its own. It gave the same 1 item as here."
    )
    folder = settings.my_analyses_folder() / "strong_mean"
    assert {p.name for p in folder.glob("*.*")} >= {
        "strong_mean.py",
        "strong_mean.tpflow",
        "README.md",
    }
    assert (folder / "strong_mean_steps" / "strong_ones.py").exists()
    assert "strong_mean(" in dialog.snippet.toPlainText()
    assert str(folder) in dialog.command.text()
    assert not dialog.buttons["Serve it"].isEnabled()

    dialog.zip_to(tmp_path / "send.zip")
    with zipfile.ZipFile(tmp_path / "send.zip") as sent:
        names = sent.namelist()
        text = "".join(sent.read(n).decode() for n in names if not n.endswith("/"))
    assert "strong_mean/strong_mean.py" in names
    assert str(tmp_path) not in text  # neither the data nor where it is
    dialog.reject()

    # whoever gets it can open the drawing, with the step it is made of
    strong.my_steps["strong_ones"].unlink()
    strong.reload_library()
    strong.workbench.open_sent(str(tmp_path / "send.zip"))
    assert "strong_ones" in strong.my_steps
    head = by_name(strong, "readTable")
    assert "path" not in head.params


@pytest.fixture
def trash(monkeypatch, tmp_path):
    """The trash of this test, not the user's."""
    folder = tmp_path / "trash"
    folder.mkdir()

    def move(path):
        Path(path).rename(folder / Path(path).name)
        return True

    monkeypatch.setattr(workbench.QFile, "moveToTrash", move)
    return folder


def test_a_step_of_your_own_can_be_deleted(strong, trash, monkeypatch):
    keep(strong)
    outer = strong.tab
    strong.workbench.open_step(by_name(strong, "strong_ones").id)
    strong.show_tab(outer)
    asked = []

    def answer(yes):
        def agreed(_self, title, question, button, careful=False):
            asked.append(question)
            return yes

        return agreed

    monkeypatch.setattr(strong, "confirm_discard", True)
    picker = strong.picker
    picker.show_component("segment", "strong_ones")
    menu = picker.menu_for(picker.current_component())
    delete = next(a for a in menu.actions() if a.text() == "Delete this step…")

    monkeypatch.setattr(type(strong.workbench), "_agreed", answer(False))
    delete.trigger()
    assert "strong_ones" in strong.my_steps  # the user thought better of it
    # it says what stops working: the workflow open here uses it
    assert f"These use it and will stop working: {outer.name}" in asked[0]
    assert "Any script, workflow or program that uses it stops working" in asked[0]

    monkeypatch.setattr(type(strong.workbench), "_agreed", answer(True))
    picker.help.anchorClicked.emit(QUrl("#delete"))
    assert "strong_ones" not in strong.my_steps
    assert (trash / "strong_ones.py").exists()
    assert ("segment", "strong_ones") not in strong.library
    assert strong.tabs_open() == [outer]  # its own tab went with it
    assert "Kept." not in strong.workbench.banner.text.text()

    # put back from the trash, it is there again
    (trash / "strong_ones.py").rename(settings.my_steps_folder() / "strong_ones.py")
    strong.reload_library()
    assert "strong_ones" in strong.my_steps


def test_a_step_is_deleted_for_good_where_there_is_no_trash(strong, monkeypatch):
    keep(strong)
    monkeypatch.setattr(workbench.QFile, "moveToTrash", lambda _path: False)
    file = strong.my_steps["strong_ones"]
    strong.workbench.delete_step("strong_ones")
    assert not file.exists()
    assert "gone for good" in strong.statusBar().currentMessage()


def test_only_steps_of_your_own_can_be_deleted(window):
    picker = window.picker
    picker.show_component("segment", "keepWhere")
    component = picker.current_component()
    texts = [a.text() for a in picker.menu_for(component).actions()]
    assert texts == ["Add to the canvas"]
    assert "#delete" not in picker.help_html(component)


def test_exporting_again_updates_the_same_function(strong):
    strong.run()
    ran(strong)
    strong.use_dialog()
    dialog = strong.workbench.dialog
    dialog.name.setText("Strong mean")
    at = next(i for i, s in enumerate(dialog.settings._offered) if s.param == "value")
    tick, called, about = dialog.settings.rows[at]
    tick.setChecked(True)
    called.setText("limit")
    about.setText("The least yield")
    assert dialog.save.text() == "Export"
    dialog.save_it()
    code = dialog.code
    written = code.read_text()
    assert "limit: int" in written
    dialog.reject()
    assert not strong.workbench.banner.text.text()  # it is exported as it is

    keep_step = by_name(strong, "keepWhere")
    strong.scene.select(keep_step.id)
    strong.inspector.set_value("compare", ">=")
    strong.run()
    ran(strong)
    assert "does not have your last changes" in strong.workbench.banner.text.text()
    strong.use_dialog()
    dialog = strong.workbench.dialog
    assert dialog.save.text() == "Update strong_mean"
    dialog.save_it()
    assert dialog.code == code
    assert code.read_text() == written.replace('compare=">"', 'compare=">="')
    dialog.reject()


def test_what_a_try_failed_on_is_said(strong):
    strong.use_dialog()
    dialog = strong.workbench.dialog
    head = by_name(strong, "readTable")
    dialog.save_it()
    Path(head.params["path"]).write_text("a\nb\nother,names\n1,2\n")
    dialog.try_it.click()
    settle(lambda: dialog.try_it.isEnabled())
    assert "There is no field 'y'" in dialog.verdict.text()
    dialog.reject()


def test_items_are_copied_and_saved(strong, tmp_path):
    strong.run()
    ran(strong)
    strong.scene.select(by_name(strong, "summarizeBy").id)
    pane = strong.workbench.pane
    assert pane.save.isVisibleTo(pane)
    pane.save_to(str(tmp_path / "out.csv"))
    with open(tmp_path / "out.csv", newline="") as f:
        saved = list(csv.reader(f))
    assert len(saved) == 2
    pane.after.copy()
    pasted = QApplication.clipboard().text().splitlines()
    assert [line.split("\t") for line in pasted] == saved


def test_a_kept_step_says_where_it_is(strong):
    keep(strong)
    banner = strong.workbench.banner
    assert "strong_ones.py" in banner.text.text()
    banner.buttons[0].click()
    assert "from strong_ones import strong_ones" in QApplication.clipboard().text()
    banner.buttons[-1].click()
    assert "strong_ones.py" not in banner.text.text()


def test_a_warning_from_inside_a_kept_step_is_shown(window, table):
    window.workbench.start_with("readTable", {"path": table})
    window.composer.import_script(
        f'INPUT FROM readTable[path="{table}", header_row=3] '
        '| keepWhere[field="y", compare=">", value=1] | firstN[n=9]',
        True,
    )
    window.run()
    ran(window)
    window.scene.select(by_name(window, "keepWhere").id)
    assert "with no 'y' left out" in window.workbench.pane.note.text()
    # the last step says it again: the result lacks what was left out
    window.scene.select(by_name(window, "firstN").id)
    assert "Before this: Keep items where…" in window.workbench.pane.note.text()
    window.scene.clearSelection()
    window.workbench.keep()
    dialog = window.workbench.dialog
    dialog.name.setText("above one")
    dialog.accept()
    window.run()
    ran(window)
    window.scene.select(by_name(window, "above_one").id)
    assert "with no 'y' left out" in window.workbench.pane.note.text()


def test_a_copy_that_differs_says_so(strong):
    strong.use_dialog()
    dialog = strong.workbench.dialog
    dialog.name.setText("x")
    head = by_name(strong, "readTable")
    with open(head.params["path"], "a", newline="") as f:
        csv.writer(f).writerow(["C", 2000])  # the file has changed since the run
    dialog.save_it()
    dialog.try_it.click()
    settle(lambda: dialog.try_it.isEnabled())
    assert "It gave 2 items, and here there were 1" in dialog.verdict.text()
    dialog.reject()


def test_a_workflow_with_a_fork_is_saved_as_a_script(window):
    window.composer.import_script(
        "INPUT FROM range[lower=0, upper=3] | fork(firstN, firstN)", True
    )
    window.use_dialog()
    dialog = window.workbench.dialog
    assert "fork" in dialog.refused
    dialog.name.setText("forked")
    dialog.save_it()
    folder = settings.my_analyses_folder() / "forked"
    assert "fork(" in (folder / "forked.script").read_text()
    assert "chatterlang_script --script" in dialog.command.text()
    dialog.reject()


# -- with an assistant ---------------------------------------------------------------


def test_a_script_is_found_in_what_an_assistant_says():
    script = 'INPUT FROM echo[data="a|b"]\n| print'
    for text in (
        script,
        f"Sure! Here it is:\n\n```\n{script}\n```\nIt prints.",
        f"Here it is:\n{script}\nHope that helps.",
    ):
        assert len(workflow_from_script(script_in(text)).nodes) == 2
    assert script_in("no script here") == "no script here"


def test_a_request_has_what_an_assistant_needs(window):
    text = request_text("Convert ksi to MPa", ["y"], [])
    assert '@register_segment("convert_ksi_to_mpa")' in text
    assert "these fields: y" in text
    assert "Three of them" not in text
    assert '"y": 1' in request_text("x", ["y"], [{"y": 1}])
    window.picker.search.setText("zzzz")
    assert window.picker.none_found.isVisibleTo(window)
    window.picker.request_it.click()
    assert window.workbench.dialog is not None
    window.workbench.dialog.reject()


def test_a_step_is_started_for_what_was_not_found(window, monkeypatch):
    opened = []
    monkeypatch.setattr(window, "edit_modules", opened.extend)
    window.new_step_for("Convert ksi")
    assert "convert_ksi" in window.my_steps
    assert opened[0].endswith("convert_ksi.py")


@pytest.mark.parametrize("index", range(len(EXAMPLES)))
def test_every_example_opens_and_has_its_file(window, index):
    window.workbench.open_example(index)
    head = window.workflow.chains()[0][0]
    assert OpenTable(head.params["path"]).problem == ""
    assert not window.problems.count()


# -- what three people ran into ----------------------------------------------------


def test_a_model_inside_a_kept_step_is_known(window, tmp_path):
    path = tmp_path / "l.csv"
    path.write_text("text,label\na,A\nb,B\n")
    window.composer.import_script(
        f'INPUT FROM readTable[path="{path}"] '
        '| classify[field="text", labels="A,B", set_as="by_model", model="m", '
        'source="ollama"]',
        True,
    )
    window.workbench.keep()
    window.workbench.dialog.name.setText("sorted_out")
    window.workbench.dialog.accept()
    node = by_name(window, "sorted_out")
    assert [n.name for n in window.workbench.model_steps_in(node)] == ["classify"]


def test_a_classified_column_never_replaces_the_answers(window, tmp_path):
    path = tmp_path / "l.csv"
    path.write_text("text,label\na,A\n")
    window.workbench.start_with("readTable", {"path": str(path)})
    head = by_name(window, "readTable")
    node = window.scene.add_component("segment", "classify")
    if window.workflow.feeder_of(node.id) is None:
        window.workflow.connect(head.id, node.id)
    node.params.pop("set_as", None)
    assert window.workbench.sensible(node, {}) == {"set_as": "by_model_label"}


def test_a_column_called_none_is_not_a_default_to_replace(window, tmp_path):
    path = tmp_path / "l.csv"
    path.write_text("text,None\na,A\n")
    window.workbench.start_with("readTable", {"path": str(path)})
    head = by_name(window, "readTable")
    node = window.scene.add_component("segment", "splitText")
    if window.workflow.feeder_of(node.id) is None:
        window.workflow.connect(head.id, node.id)
    node.params.pop("set_as", None)
    assert "set_as" not in window.workbench.sensible(node, {})


def test_rows_are_old_once_the_file_of_a_step_changed(strong):
    keep(strong)
    strong.run()
    ran(strong)
    bench = strong.workbench
    node = by_name(strong, "strong_ones")
    assert not bench.bench().rows[node.id].stale
    file = strong.my_steps["strong_ones"]
    os.utime(file, (1, 1))
    bench.refresh()
    assert bench.bench().rows[node.id].stale


def test_a_step_changed_outside_is_not_written_over(strong, monkeypatch):
    keep(strong)
    node = by_name(strong, "strong_ones")
    file = strong.my_steps["strong_ones"]
    strong.workbench.open_step(node.id)
    file.write_text(file.read_text() + "\n# by hand\n")
    told = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: told.append(a[2]))
    assert not strong.workbench.save_step()
    assert "changed outside the composer" in told[0]
    assert "# by hand" in file.read_text()


def test_an_emptied_value_is_named(window, tmp_path):
    path = tmp_path / "n.csv"
    path.write_text("y\n1\nslipped\n3\n")
    window.composer.import_script(
        f'INPUT FROM readTable[path="{path}"] '
        '| asNumbers[fields="y", otherwise="blank"]',
        True,
    )
    window.run()
    ran(window)
    window.scene.select(by_name(window, "asNumbers").id)
    assert "'slipped'" in window.workbench.pane.note.text()


def test_a_line_of_units_can_be_left_out_later(window, tmp_path):
    path = tmp_path / "u.csv"
    path.write_text("y\nMPa\n1\n3\n4\n5\n6\n7\n8\n9\n10\n11\n12\n")
    dialog = OpenTable(str(path))
    assert dialog.units.isChecked()
    assert dialog.settings() == {"skip": 1}
    window.workbench.start_with("readTable", {"path": str(path)})
    window.run()
    ran(window)
    pane = window.workbench.pane
    assert "looks like a unit" in pane.note.text()
    pane.fix.click()
    assert by_name(window, "readTable").params["skip"] == 1


def test_a_setting_outside_its_choices_is_not_run(strong):
    by_name(strong, "keepWhere").params["compare"] = "bigger"
    strong._on_workflow_changed()
    strong.run()
    assert not strong.runner.is_running()
    listed = [strong.problems.item(i).text() for i in range(strong.problems.count())]
    assert any("compare is 'bigger'" in text for text in listed)


def test_a_sent_step_that_does_not_load_can_be_corrected(window, tmp_path, monkeypatch):
    told = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: told.append(a[2]))
    good = (
        "from talkpipe import register_segment, segment\n\n\n"
        '@register_segment("mended")\n@segment()\ndef mended(items):\n'
        '    """Nothing changes."""\n    yield from items\n'
    )
    sent = tmp_path / "sent.py"
    sent.write_text(good + "\n\nimport nothing_like_this\n")
    window.workbench.open_sent(str(sent))
    assert "could not be loaded" in told[0]
    assert "mended" not in window.my_steps
    sent.write_text(good)
    window.workbench.open_sent(str(sent))
    assert "mended" in window.my_steps


def test_a_step_shows_the_name_scripts_have_for_it(strong):
    node = by_name(strong, "keepWhere")
    strong.scene.select(node.id)
    assert strong.inspector.title.text() == "Keep items where…"
    assert "<b>keepWhere</b>" in strong.inspector.real_name.text()
    assert not strong.inspector.real_name.isHidden()
    assert strong.scene.items_by_id[node.id].real_name() == "keepWhere"
    strong.scene.clearSelection()
    assert strong.inspector.real_name.isHidden()


def test_the_script_can_be_taken_as_it_is(strong, tmp_path):
    strong.script_buttons[0].click()
    assert QApplication.clipboard().text() == strong.script.text
    strong.export_script(tmp_path / "a.script")
    assert "chatterlang_script --script" in strong.statusBar().currentMessage()


def test_a_canvas_drawn_anew_names_no_item_that_is_gone(strong, capsys):
    strong.scene.select(by_name(strong, "keepWhere").id)
    strong.scene.rebuild()
    QApplication.processEvents()
    assert "already deleted" not in capsys.readouterr().err


def test_groups_that_look_alike_are_made_the_same(window, tmp_path):
    path = tmp_path / "t.csv"
    path.write_text("heat,y\nT6,1\nT6 ,2\nt6,3\nO,4\n")
    window.composer.import_script(
        f'INPUT FROM readTable[path="{path}"] | summarizeBy[by="heat", value="y"]',
        True,
    )
    window.run()
    ran(window)
    window.scene.select(by_name(window, "summarizeBy").id)
    pane = window.workbench.pane
    assert "differ only in capitals" in pane.note.text()
    assert pane.fix.text() == "Make them the same"
    pane.fix.click()
    assert by_name(window, "sameSpelling").params == {"fields": "heat"}
    window.run()
    ran(window)
    assert [r["heat"] for r in rows_at(window, "summarizeBy")] == ["T6", "O"]


def test_what_stopped_a_step_is_mended_with_a_button(window, tmp_path):
    path = tmp_path / "t.csv"
    path.write_text("heat,y\nA,1\nA,n/a\nB,3\n")
    window.composer.import_script(
        f'INPUT FROM readTable[path="{path}"] | summarizeBy[by="heat", value="y"]',
        True,
    )
    pane = window.workbench.pane
    for button in ("Read 'y' as numbers first", "Leave such entries empty"):
        window.run()
        ran(window)
        assert pane.fix.text() == button
        pane.fix.click()
    assert by_name(window, "asNumbers").params == {"fields": "y", "otherwise": "blank"}
    window.run()
    ran(window)
    assert [r["count"] for r in rows_at(window, "summarizeBy")] == [1, 1]
    # what an earlier step left out is said at the result too
    window.scene.select(by_name(window, "summarizeBy").id)
    assert "Before this: Read as numbers: 'y'" in pane.note.text()


def test_one_step_is_kept_alone_from_its_menu(strong):
    node = by_name(strong, "summarizeBy")
    strong.workbench.keep([node.id])
    dialog = strong.workbench.dialog
    dialog.name.setText("means")
    dialog.accept()
    text = strong.my_steps["means"].read_text()
    assert "summarizeBy" in text
    assert "keepWhere" not in text


def test_a_step_that_needs_something_is_not_kept(window, table, monkeypatch):
    window.composer.import_script(f'INPUT FROM readTable[path="{table}"]', True)
    node = window.scene.add_component(
        "segment", "sortBy", after=by_name(window, "readTable").id
    )
    said = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a: said.append(a[-1]))
    window.workbench.keep([node.id])
    assert "Sort needs field first." in said[0]


def test_an_answer_of_an_assistant_is_pasted_where_it_was_asked_for(window):
    window.workbench.request_step("shout")
    dialog = window.workbench.dialog
    answer = next(
        e
        for e in dialog.findChildren(QPlainTextEdit)
        if e.placeholderText().startswith("The answer")
    )
    add = next(
        b for b in dialog.findChildren(QPushButton) if b.text() == "Add the step"
    )
    assert not add.isEnabled()
    answer.setPlainText(
        "Sure! Here it is:\n\n```python\nfrom talkpipe import register_segment, "
        'segment\n\n@register_segment("shout_it")\n@segment()\ndef shout_it(items):\n'
        '    """Shout."""\n    for item in items:\n        yield str(item).upper()\n'
        "```\nHave fun!"
    )
    add.click()
    assert "shout_it" in window.my_steps
    assert not dialog.isVisible()


def test_a_step_put_back_from_the_trash_counts_at_the_next_run(strong, trash):
    keep(strong)
    strong.workbench.delete_step("strong_ones")
    assert "strong_ones" not in strong.my_steps
    (trash / "strong_ones.py").rename(settings.my_steps_folder() / "strong_ones.py")
    strong.run()
    ran(strong)
    assert "strong_ones" in strong.my_steps
    assert rows_at(strong, "strong_ones")


def test_a_form_that_is_not_filled_in_is_no_clash_of_types(window, table):
    window.composer.import_script(
        f'INPUT FROM readTable[path="{table}", header_row=3] '
        '| regexReplace[pattern="a", replacement="b"]',
        True,
    )
    node = by_name(window, "regexReplace")
    assert window.issues_for(node.id) == [
        "Choose the field it works on: set field, on the right."
    ]


def test_the_python_function_points_at_the_form_that_takes_a_file(strong):
    pane = export.ExportPane(strong.composer)
    pane.choose(export.FUNCTION)
    assert "It always reads t.csv" in pane.what_for.text()
    assert export.FOLDER in pane.what_for.text()
    assert "opens its own data" in pane.single_in.toolTip()


def test_what_a_comma_means_is_asked_with_the_repair(window, tmp_path):
    path = tmp_path / "t.csv"
    path.write_text("heat;y\nA;12,50\nA;1.500\nB;1.034,11\n")
    window.composer.import_script(
        f'INPUT FROM readTable[path="{path}"] | summarizeBy[by="heat", value="y"]',
        True,
    )
    window.run()
    ran(window)
    pane = window.workbench.pane
    decimal, _thousands = pane.fix.menu().actions()
    assert decimal.text() == "12,50 is 12.50"
    decimal.trigger()
    numbers = by_name(window, "asNumbers")
    assert numbers.params == {"fields": "y", "comma": "decimal"}
    window.run()
    ran(window)
    assert [r["y"] for r in rows_at(window, "asNumbers")] == [12.5, 1500, 1034.11]
    window.scene.select(numbers.id)
    assert "the point in '1.500' was read as separating thousands" in pane.note.text()


def test_a_new_step_does_not_show_the_items_of_a_deleted_one(strong):
    gone = by_name(strong, "summarizeBy")
    strong.scene.select(gone.id)
    strong.scene.delete_selection()
    added = strong.scene.add_component(
        "segment", "firstN", after=by_name(strong, "keepWhere").id
    )
    assert added.id not in strong.workbench.bench().rows


def test_a_change_inside_a_step_of_your_own_counts_as_a_change(strong):
    keep(strong)
    before = strong.workbench.mark()
    file = strong.my_steps["strong_ones"]
    file.write_text(file.read_text().replace("900", "950"))
    assert strong.workbench.mark() != before


def test_folding_steps_keeps_what_they_had_to_say(strong):
    window = strong
    window.workbench.keep()
    dialog = window.workbench.dialog
    dialog.name.setText("both")
    dialog.accept()
    window.scene.select(by_name(window, "both").id)
    assert "with no 'y' left out" in window.workbench.pane.note.text()


def test_a_search_with_one_unknown_word_lists_the_closest(window):
    picker = window.picker
    picker.search.setText("remove zzduplicates")
    assert "No step has all of" in picker.nothing.text()
    assert "keepWhere" in picker.visible_names("segment")
    picker.search.setText("zzduplicates")
    assert "No step here is for" in picker.nothing.text()
    assert picker.visible_names("segment") == []


def test_the_script_says_which_files_it_needs(strong):
    keep(strong)
    pane = export.ExportPane(strong.composer)
    pane.choose(export.SCRIPT)
    assert "also needs strong_ones.py" in pane.what_for.text()


def test_the_table_saved_is_the_one_at_the_end(strong, tmp_path, monkeypatch):
    strong.scene.add_component(
        "segment", "dropRepeats", after=by_name(strong, "readTable").id
    )
    strong.run()
    ran(strong)
    target = tmp_path / "out.csv"
    monkeypatch.setattr(
        items_ui.QFileDialog, "getSaveFileName", lambda *_a, **_k: (str(target), "")
    )
    banner = strong.workbench.banner
    next(b for b in banner.buttons if b.text() == "Save the table…").click()
    assert target.read_text().startswith("heat,count,mean y")


def test_a_step_of_your_own_says_how_many_its_conditions_left_out(strong):
    node = by_name(strong, "keepWhere")
    strong.scene.select(node.id)
    # on the drawing the card shows it
    assert "left out: only where" not in strong.workbench.pane.note.text()
    keep(strong)
    strong.run()
    ran(strong)
    strong.scene.select(by_name(strong, "strong_ones").id)
    assert "1 item left out: only where 'y' > 900" in strong.workbench.pane.note.text()


def test_fields_are_offered_before_the_steps_have_run(window, table):
    window.composer.import_script(
        f'INPUT FROM readTable[path="{table}", header_row=3] '
        '| classify[field="heat", labels="a,b"] '
        '| compareAnswers[known="heat", check="label"]',
        True,
    )
    last = by_name(window, "compareAnswers")
    assert window.workbench.columns_before(last.id) == ["heat", "y", "label"]


def test_saving_says_what_a_drawing_leaves_behind(strong, tmp_path):
    keep(strong)
    strong.save_to(tmp_path / "x.tpflow")
    assert "has your strong_ones too" in strong.statusBar().currentMessage()


def test_several_tables_are_opened_as_one(window, tmp_path):
    files = [tmp_path / "jan.csv", tmp_path / "feb.csv"]
    for file in files:
        file.write_text("heat,y\nA,1\n")
    window.workbench.open_tables([str(f) for f in files])
    dialog = window.workbench.dialog
    assert "2 items from 2 files" in dialog.said.text()
    dialog.accept()
    assert by_name(window, "readTable").params["path"] == str(tmp_path)


def test_the_description_and_settings_of_a_kept_step_can_be_changed(strong):
    keep(strong)
    strong.workbench.look_inside("strong_ones")
    strong.workbench.describe_step()
    dialog = strong.workbench.dialog
    dialog.about.setText("Only the strongest.")
    tick, name, _about = next(r for r in dialog.settings.rows if "value" in r[0].text())
    tick.setChecked(True)
    name.setText("at least")
    dialog.accept()
    text = strong.my_steps["strong_ones"].read_text()
    assert '"""Only the strongest."""' in text
    assert "at_least: Annotated[" in text


def test_an_export_remembers_what_was_ticked_when_the_workflow_was_not_saved(strong):
    strong.use_dialog()
    first = strong.workbench.dialog
    first.name.setText("report")
    first.settings.rows[0][0].setChecked(True)
    ticked = [s.name for s in first.settings.chosen()]
    first.save_it()
    strong.workflow.settings.pop("export")
    strong.workflow.settings["name"] = "report"
    strong.use_dialog()
    again = strong.workbench.dialog
    assert [s.name for s in again.settings.chosen()] == ticked
    assert "no longer will" not in again.where.text()
    again.settings.rows[0][0].setChecked(False)
    assert f"took {ticked[0]}, and no longer will" in again.where.text()


def test_sorting_empties_nothing():
    before = [{"t": "Annealed", "m": 1}, {"t": None, "m": 2}]
    assert emptied(before, before[::-1]) == ("", [])
    assert emptied(before, [{"t": None, "m": 1}, before[1]])[0] == "t"


def test_after_averaging_the_new_fields_are_offered(strong):
    strong.scene.add_component(
        "segment", "sortBy", after=by_name(strong, "summarizeBy").id
    )
    # changed since it ran, so its settings say what it will give
    average = by_name(strong, "summarizeBy")
    strong.composer.set_params(average.id, {"stats": "count,max"})
    offered = strong.workbench.columns_before(by_name(strong, "sortBy").id)
    assert offered == ["heat", "count", "max y"]


SHOUT = """Sure! Here it is:

```python
from talkpipe import register_segment, segment


@register_segment("shout_it")
@segment()
def shout_it(items):
    \"\"\"Shout.\"\"\"
    for item in items:
        yield str(item).upper()
```
"""


def test_a_plugin_reads_the_items_at_a_step(strong):
    composer = strong.composer
    node = by_name(strong, "keepWhere")
    seen = composer.items(node.id, limit=1)
    assert seen["count"] == len(rows_at(strong, "keepWhere"))
    assert seen["items"] == rows_at(strong, "keepWhere")[:1]
    assert (seen["failed"], seen["stale"]) == ("", False)
    assert not composer.was_stopped()
    composer.set_param(node.id, "value", 1)
    assert composer.items(node.id)["stale"]
    new = composer.add_step("print")
    assert composer.items(new) is None  # it has not run
    with pytest.raises(WorkflowError, match="no step"):
        composer.items("n999")


def test_a_plugin_adds_a_step_the_user_agreed_to(window, monkeypatch):
    composer = window.composer
    assert composer.add_my_step(SHOUT, "The agent") == "shout_it"
    assert composer.my_steps() == ["shout_it"]
    assert composer.component("shout_it") is not None

    with pytest.raises(WorkflowError, match="does not define a step"):
        composer.add_my_step("print('no step')", "The agent")
    with pytest.raises(WorkflowError, match="could not be loaded"):
        composer.add_my_step(
            SHOUT.replace("shout_it", "broken").replace("```python", "```python\n1/0"),
            "The agent",
        )
    # a step that does not load leaves nothing behind
    folder = settings.my_steps_folder()
    assert [p.name for p in folder.glob("*.py")] == ["shout_it.py"]
    with pytest.raises(WorkflowError, match="could not be loaded"):
        composer.add_my_step(
            SHOUT.replace("```python", "```python\nimport nosuchmod"), "The agent"
        )
    assert "nosuchmod" not in (folder / "shout_it.py").read_text()
    assert composer.my_steps() == ["shout_it"]

    # the user is shown the code, and may say no
    shown = []

    def no(box):
        shown.append((box.text(), box.code.toPlainText()))
        # read in the dialog, at a size for code, not behind Show Details
        assert box.code.isReadOnly()
        assert box.height() >= 500
        assert box.leave.isDefault()
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(AddStepDialog, "exec", no)
    window.confirm_discard = True
    try:
        with pytest.raises(WorkflowError, match="chose not to add"):
            composer.add_my_step(SHOUT.replace("shout_it", "other"), "The agent")
    finally:
        window.confirm_discard = False
    [(text, code)] = shown
    assert "The agent wrote a step called other" in text
    assert str(folder / "other.py") in text
    assert "def other(items)" in code
    assert "Here it is" not in code
    assert "other" not in composer.my_steps()


def test_a_request_goes_to_an_assistant_a_plugin_offers(strong):
    asked = []
    strong.composer.add_assistant("Helper", asked.append)
    strong.scene.select(by_name(strong, "keepWhere").id)
    strong.workbench.request_step("Convert ksi to MPa")
    dialog = strong.workbench.dialog
    send = next(
        b for b in dialog.findChildren(QPushButton) if b.text() == "Send to Helper"
    )
    send.click()
    assert not dialog.isVisible()
    [request] = asked
    assert "Convert ksi to MPa" in request
    assert "Three of them" not in request  # not ticked
    after = by_name(strong, "keepWhere").id
    assert request == strong.composer.step_request("Convert ksi to MPa", after)


def test_the_form_a_request_gives_runs_on_dicts_and_on_records(window, tmp_path):
    """A step written to the letter of the request works on what steps emit."""
    from talkpipe import compile

    code = request_text("Zzz double it", ["a"], [])
    code = code[code.index("from collections") : code.index("Rules:")]
    assert window.composer.add_my_step(code, "The agent") == "zzz_double_it"
    (tmp_path / "t.csv").write_text("a\nx\n")
    step = 'zzz_double_it[field="a", set_as="b"]'
    given = {"a": "x"}
    assert list(compile(f"| {step}")([given])) == [{"a": "x", "b": "x"}]
    assert given == {"a": "x"}
    [record] = compile(f"| readcsv | {step}")([str(tmp_path / "t.csv")])
    assert record.b == "x"


def test_a_name_with_letters_scripts_do_not_know(window):
    from talkpipe.app.composer.keep import python_name, step_name

    assert python_name("Streckgrenze Übersicht (MPa)") == "streckgrenze_uebersicht_mpa"
    assert python_name("Größe") == "groesse"
    assert python_name("résumé") == "resume"
    assert python_name("名前") == ""
    assert step_name("Statistics") == "statistics_step"
    with pytest.raises(WorkflowError, match="Python has a module"):
        window.composer.add_my_step(SHOUT.replace("shout_it", "statistics"), "me")


def test_a_name_typed_without_ending_does_not_replace_a_file(
    window, tmp_path, monkeypatch
):
    from talkpipe.app.composer.ui.dialogs import with_ending

    (tmp_path / "a.csv").write_text("mine")
    answers = [QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes]
    monkeypatch.setattr(QMessageBox, "question", lambda *_a: answers.pop(0))
    typed = str(tmp_path / "a")
    assert with_ending(window, typed, ".csv") == ""
    assert with_ending(window, typed, ".csv") == f"{typed}.csv"
    assert with_ending(window, f"{typed}.csv", ".csv") == f"{typed}.csv"  # asked there
    assert with_ending(window, str(tmp_path / "new"), ".csv").endswith("new.csv")
    assert not answers


def test_a_table_on_another_sheet_is_found(window, tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    book = openpyxl.Workbook()
    book.active.title = "Info"
    book.active.append(["Lab 3"])
    page = book.create_sheet("HV10")
    for line in (["heat", "HV"], ["A", 210], ["B", 220]):
        page.append(line)
    book.save(tmp_path / "h.xlsx")
    dialog = OpenTable(str(tmp_path / "h.xlsx"), window)
    assert dialog.settings() == {"sheet": "HV10"}
    assert [r["HV"] for r in dialog.rows] == [210, 220]
    dialog.sheets.setCurrentIndex(0)
    assert not dialog.use.isEnabled()
    assert dialog.settings() == {}


def test_units_above_numbers_with_a_decimal_comma(window, tmp_path):
    (tmp_path / "g.csv").write_text("heat;Rm\n;MPa\nA;512,4\nB;530,1\n")
    dialog = OpenTable(str(tmp_path / "g.csv"), window)
    assert dialog.settings() == {"skip": 1}
    assert len(dialog.rows) == 2


def test_a_stopped_run_does_not_look_finished(strong):
    bench = strong.workbench.bench()
    assert "then stopped" not in card(strong, "keepWhere").rows
    strong.workbench.was_stopped(strong.tab)
    assert card(strong, "keepWhere").rows.endswith("then stopped")
    assert "the run was stopped" in strong.workbench.pane.step.text()
    last = by_name(strong, "keepWhere").id
    assert bench.rows[last].partial
    assert not strong.workbench.banner.isVisibleTo(strong)


def test_exported_code_names_the_model_the_settings_give(window, monkeypatch):
    monkeypatch.setenv("TALKPIPE_default_model_name", "llama3.2")
    monkeypatch.setenv("TALKPIPE_default_model_source", "ollama")
    reset_config()
    try:
        window.import_script('| classify[field="text", labels="a,b"]')
        pane = export.ExportPane(window.composer)
        pane.refresh()
        assert 'model="llama3.2"' in pane.code
        assert 'source="ollama"' in pane.code
        assert "llama3.2" in pane.what_for.text()
        [node] = window.workflow.nodes.values()
        assert "model" not in node.params  # only what is exported
    finally:
        monkeypatch.undo()
        reset_config()


def test_a_score_of_a_model_that_saw_the_answers_says_so(window):
    def notes(field, known="team"):
        window.import_script(
            f'| llmPrompt[{field}set_as="by_model"] '
            f'| compareAnswers[known="{known}", check="by_model"]'
        )
        node = by_name(window, "compareAnswers")
        return window.workbench.answer_shown(node)

    assert "the whole item" in notes("")
    assert "'team'" in notes('field="team", ')
    assert notes('field="message", ') == ""
    notes("")
    listed = [window.problems.item(i).text() for i in range(window.problems.count())]
    assert any("could see the known answer" in text for text in listed)


def test_copying_the_code_does_not_silence_an_outdated_folder(strong):
    banner = strong.workbench.banner
    strong.workflow.settings["export"] = {"name": "a", "mark": "older"}
    strong.workbench.exported()
    assert banner.isVisibleTo(strong)
    assert "does not have your last changes" in banner.findChildren(QLabel)[0].text()


def test_ok_with_a_value_typed_asks_to_save_it(window, tmp_path, monkeypatch):
    from talkpipe.app.composer.ui.dialogs import SettingsDialog

    file = tmp_path / "talkpipe.toml"
    wanted = ["Cancel", "Save it"]

    def press(box):
        name = wanted.pop(0)
        [b] = [b for b in box.buttons() if b.text().replace("&", "") == name]
        monkeypatch.setattr(QMessageBox, "clickedButton", lambda _box: b)

    monkeypatch.setattr(QMessageBox, "exec", press)
    dialog = SettingsDialog([], window, config_path=file)
    page = dialog.environment
    page.key.setText("my_key")
    page._show("my_key")
    page.value.setEditText("hello")
    dialog.accept()
    assert not dialog.result()
    assert not file.exists()
    dialog.accept()
    assert dialog.result()
    assert 'my_key = "hello"' in file.read_text()
    assert not wanted


def test_a_model_is_asked_for_and_written_under_the_steps_own_names(
    window, monkeypatch
):
    """A plugin's step may call its model ``chat_model`` and fall back to a
    default of its own: the choice is written under its names, and a step
    with a default of its own is not asked about."""
    from talkpipe.app.composer.components import Component, Param

    def step(name, default=""):
        marks = (
            ("chat_model", "default_model_name"),
            ("chat_source", "default_model_source"),
        )
        params = tuple(
            Param(n, configured_by=key, configured_default=default) for n, key in marks
        )
        window.library[("segment", name)] = Component(name, "segment", params=params)

    step("askNotes")
    step("askWithDefault", "its-own")
    monkeypatch.setattr(workbench, "get_config", dict)
    window.import_script('INPUT FROM echo[data="q"] | askWithDefault | print')
    assert window.workbench._needs_model(lambda: None) is False
    window.import_script('INPUT FROM echo[data="q"] | askNotes | print')
    (asks,) = window.workbench.model_steps().values()
    assert asks == {"model": "chat_model", "source": "chat_source"}

    class Chosen:
        always = type("Box", (), {"isChecked": lambda self: False})()
        accepted = type("Signal", (), {"connect": lambda self, f: f()})()

        def __init__(self, *args):
            pass

        def chosen(self):
            return "m", "s"

        def open(self):
            pass

    monkeypatch.setattr(workbench, "ChooseModel", Chosen)
    # the export writes the settings of this computer under the same names
    monkeypatch.setattr(use, "get_config", lambda: {"default_model_name": "x"})
    (node,) = (n for n in window.workflow.nodes.values() if n.name == "askNotes")
    (written,) = use.with_models([node], window.workbench.model_steps())
    assert written.params == {"chat_model": "x"}
    assert window.workbench._needs_model(lambda: None) is True
    (node,) = (n for n in window.workflow.nodes.values() if n.name == "askNotes")
    assert node.params == {"chat_model": "m", "chat_source": "s"}
