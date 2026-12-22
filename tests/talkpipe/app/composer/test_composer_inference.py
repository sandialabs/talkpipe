"""What the composer fills in for the user: the part of its input a step
reads, and what the settings already provide."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from talkpipe.app.composer import components
from talkpipe.app.composer.components import Fit, Param
from talkpipe.app.composer.ui import theme
from talkpipe.app.composer.ui.inspector import param_hint
from talkpipe.app.composer.ui.main_window import MainWindow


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


def params(window, step):
    return dict(window.workflow.nodes[step].params)


def test_a_step_is_pointed_at_the_right_part_of_its_input(window):
    composer = window.composer
    source = composer.add_step("echo", kind="source", params={"data": "*.md"})
    listed = composer.add_step("listFiles", after=source)
    read = composer.add_step("readFile", after=listed)
    # a path on its own needs no pointing at
    assert params(window, read) == {}
    # prose for the model, the file's path for a reader
    # (which is asked about one item at a time, and must not remember the last)
    assert params(window, composer.add_step("llmPrompt", after=read)) == {
        "field": "content",
        "multi_turn": False,
    }
    other = composer.add_step("echo", kind="source", params={"data": "*.md"})
    reader = composer.add_step(
        "readFile", after=composer.add_step("listFiles", after=other)
    )
    assert params(window, composer.add_step("readcsv", after=reader)) == {
        "field": "source"
    }


def test_a_link_made_by_hand_fills_in_the_parameters_too(window):
    composer = window.composer
    source = composer.add_step("echo", kind="source", params={"data": "*.md"})
    read = composer.add_step(
        "readFile", after=composer.add_step("listFiles", after=source)
    )
    loose = composer.add_step("llmPrompt")
    chosen = composer.add_step("llmScore", params={"field": "title"})
    assert params(window, loose) == {}
    assert window.scene.connect_nodes(read, loose)
    assert params(window, loose) == {"field": "content", "multi_turn": False}
    assert "field" in window.statusBar().currentMessage()
    # one step back: the link and what it set
    window.undo()
    assert params(window, loose) == {}
    # a value the user chose is not replaced
    assert window.scene.connect_nodes(read, chosen)
    assert params(window, chosen) == {"field": "title", "multi_turn": False}


def test_the_form_says_what_the_settings_already_provide(window, app, monkeypatch):
    monkeypatch.setenv("TALKPIPE_DEFAULT_MODEL_NAME", "llama3.2")
    monkeypatch.delenv("TALKPIPE_DEFAULT_MODEL_SOURCE", raising=False)
    monkeypatch.setattr(
        "talkpipe.util.config.get_config",
        lambda *a, **k: {"default_model_name": "llama3.2", "email_password": "s3cret"},
    )
    monkeypatch.setattr(
        "talkpipe.app.composer.ui.inspector.get_config",
        lambda *a, **k: {"default_model_name": "llama3.2", "email_password": "s3cret"},
    )
    window.composer.import_script("INPUT FROM echo[data=1] | llmPrompt", True)
    step = list(window.workflow.nodes)[1]
    window.scene.select(step)
    app.processEvents()
    inspector = window.inspector
    assert inspector.editors["model"].edit.placeholderText() == (
        "llama3.2  (from settings)"
    )
    assert inspector.editors["source"].edit.placeholderText() == "not set"
    note = inspector.configured.text()
    assert not inspector.configured.isHidden()
    assert note.startswith("model: already set in your settings.")
    assert "source (default_model_source): can be set once" in note
    hint = inspector.editors["model"].toolTip()
    assert "read from the setting default_model_name, now llama3.2." in hint
    assert "default_model_source, which is not set" in (
        inspector.editors["source"].toolTip()
    )

    # a setting with a built-in default is not listed as missing
    assert "timeout" not in note
    assert inspector.editors["timeout"].edit.placeholderText() == "default: 120.0"
    assert "which is not set, so 120.0 is used." in (
        inspector.editors["timeout"].toolTip()
    )

    # a value typed on the step is the step's own: nothing to say about it
    window.composer.set_param(step, "model", "other")
    window.composer.set_param(step, "source", "ollama")
    window._shown_node = None
    window.refresh()
    assert inspector.configured.isHidden()

    # a secret is shown only as being set
    hint = param_hint(
        Param("password", "str", "", "The password", False, "email_password")
    )
    assert "s3cret" not in hint
    assert "(set)" in hint
    # and a parameter with no setting says nothing of settings
    assert "setting" not in param_hint(Param("n", "int"))


def test_the_list_tells_made_for_this_from_takes_anything(window, app):
    assert Fit("yes", specific=True).shade == "yes"
    assert Fit("yes").shade == "any"
    assert Fit("possible").shade == "possible"
    assert Fit("no").shade == "no"

    fits = components.fits_after('INPUT FROM echo[data="x"]')
    assert fits["splitText"].shade == "yes"  # asks for a string
    assert fits["log"].shade == "any"  # logs whatever arrives
    assert fits["readFile"].shade == "possible"  # the string may be a path
    assert fits["addToLanceDB"].shade == "no"
    as_path = components.fits_after(
        'INPUT FROM echo[data="x"] | cast[cast_type="path"]'
    )
    assert as_path["readFile"].shade == "yes"

    window.composer.import_script('INPUT FROM echo[data="x"]', True)
    window.scene.select(next(iter(window.workflow.nodes)))
    app.processEvents()
    palette = window.picker
    made, anything = (
        palette._items[("segment", name)] for name in ("splitText", "log")
    )
    assert made.font(0).bold()
    assert not anything.font(0).bold()
    assert "Made for this" in made.toolTip(0)
    assert "Takes anything" in anything.toolTip(0)
    assert "made for it" in palette.context.toolTip()
    assert "take anything" in palette.context.toolTip()
    # those made for the item are listed before those that take anything
    group = palette._items[("segment", "toList")].parent()
    fits = [
        palette.fit_of(group.child(i).data(0, Qt.ItemDataRole.UserRole))
        for i in range(group.childCount())
    ]
    ranks = [theme.FIT_ORDER[fit.shade] for fit in fits if fit is not None]
    assert ranks == sorted(ranks)


def test_print_diagprint_and_firstn_are_made_for_whatever_a_step_emits(window, app):
    # looking at the items is useful anywhere: these are listed with the
    # best fits after every step, also one whose output type is not known
    for script in (
        'INPUT FROM echo[data="x"]',
        "INPUT FROM range[lower=0, upper=3]",
        'INPUT FROM echo[data="x"] | lambda[expression="item"]',
    ):
        fits = components.fits_after(script)
        for name in ("print", "diagPrint", "firstN"):
            assert fits[name].shade == "yes", (name, script)
    # the other segments that take anything are not promoted with it
    assert components.fits_after('INPUT FROM echo[data="x"]')["log"].shade == "any"

    window.composer.import_script('INPUT FROM echo[data="x"]', True)
    window.scene.select(next(iter(window.workflow.nodes)))
    app.processEvents()
    palette = window.picker
    for name in ("print", "diagPrint", "firstN"):
        item = palette._items[("segment", name)]
        assert item.font(0).bold()
        assert "Made for this" in item.toolTip(0)
    assert set(theme.FIT_COLOURS) == set(theme.FIT_LABELS) == set(theme.FIT_HELP)
