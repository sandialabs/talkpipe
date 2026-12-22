"""The built-in help: its pages, and the window that shows them."""

import re
from importlib.resources import files

import pytest
from PySide6.QtCore import QUrl
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QApplication

from talkpipe.app.composer import help as pages
from talkpipe.app.composer.builtin import recipes
from talkpipe.app.composer.components import Param, load_components
from talkpipe.app.composer.ui.inspector import param_hint
from talkpipe.app.composer.ui.main_window import MainWindow
from talkpipe.util.config import reset_config

NAMES = [name for _group, name, _title in pages.TOPICS]


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def fresh_config():
    # the examples run here load talkpipe's configuration, with this
    # session's environment in it; later tests must not inherit that
    yield
    reset_config()


@pytest.fixture
def window(app):
    w = MainWindow()
    w.confirm_discard = False
    yield w
    w.close()
    w.deleteLater()


def test_every_page_is_listed_and_every_listed_page_exists():
    on_disk = {
        entry.name[:-3]
        for entry in files(pages).iterdir()
        if entry.name.endswith(".md")
    }
    assert on_disk == set(NAMES)
    assert len(NAMES) == len(set(NAMES))
    with pytest.raises(KeyError):
        pages.text("no such page")


@pytest.mark.parametrize("name", NAMES)
def test_a_page_is_short_titled_and_links_only_to_pages(name):
    text = pages.text(name)
    assert text.startswith(f"# {pages.title(name)}\n")
    # enough to get started, not enough to drown in
    assert len(text.split()) <= 320
    for target in re.findall(r"\]\(topic:([^)]*)\)", text):
        assert target in NAMES


@pytest.mark.parametrize("name", ["talkpipe", "python", "extending"])
def test_the_python_in_the_help_runs(name, capsys):
    blocks = re.findall(r"```python\n(.*?)```", pages.text(name), re.DOTALL)
    assert blocks
    for block in blocks:
        # a module name, as code in a file has: what an example registers
        # is then told apart from talkpipe's own components
        exec(compile(block, f"help/{name}.md", "exec"), {"__name__": "help_example"})
    capsys.readouterr()


def test_the_chatterlang_page_example_prints_what_it_says(capsys):
    from talkpipe.chatterlang import compile as compile_script

    script = re.search(r"```\n(.*?)```", pages.text("chatterlang"), re.DOTALL)
    compile_script(script.group(1)).as_function()()
    assert capsys.readouterr().out.strip() == "[10, 20]"


def test_the_components_page_names_components_that_exist():
    known = {c.name for c in load_components()}
    named = set(re.findall(r"\*\*([A-Za-z]+)\*\*", pages.text("components")))
    assert len(named) > 25
    assert named <= known


def test_the_expressions_page_lists_what_the_check_allows_and_refuses():
    from talkpipe.chatterlang import compile as compile_script
    from talkpipe.util import data_manipulation as dm

    text = pages.text("expressions")
    allowed = re.search(r"These built-ins only:(.*?)\.\n", text, re.DOTALL)
    assert set(re.findall(r"`(\w+)`", allowed.group(1))) == set(dm._SAFE_BUILTINS)
    refused = re.search(r"quoted string:(.*?)\.\n\n", text, re.DOTALL)
    listed = set(re.findall(r"`([^`]+)`", refused.group(1)))
    patterns = set(dm._PROHIBITED_PATTERNS + dm._PROHIBITED_ATTRIBUTE_PATTERNS)
    assert listed <= patterns
    # the two left out are refused through a shorter one that is listed
    assert all(any(word in pattern for word in listed) for pattern in patterns)

    steps = re.findall(r"^\| .*$", text, re.MULTILINE)
    assert len(steps) == 3
    for step in steps:
        compile_script(step)


def test_the_shortcuts_page_has_every_shortcut(window):
    text = pages.text("keys")
    for action in window.findChildren(QAction):
        for keys in action.shortcuts():
            shown = keys.toString().replace("Del", "Delete")
            assert f"**{shown}**" in text, (action.text(), shown)


def test_help_opens_on_f1_and_follows_links(window, app, monkeypatch):
    assert window.help_action.shortcut() == QKeySequence(
        QKeySequence.StandardKey.HelpContents
    )
    window.help_action.trigger()
    helper = window._help
    assert helper.isVisible()
    assert not helper.isModal()
    assert helper.name == "start"
    assert "A first pipeline" in helper.page.toPlainText()

    helper.follow(QUrl("topic:models"))
    assert helper.name == "models"
    assert helper.topics.currentItem().text(0) == "Models and settings"
    helper.follow(QUrl("topic:nowhere"))
    assert helper.name == "models"

    opened = []
    monkeypatch.setattr(
        "talkpipe.app.composer.ui.help.QDesktopServices.openUrl", opened.append
    )
    helper.follow(QUrl("https://example.com/docs"))
    assert opened == [QUrl("https://example.com/docs")]

    # the Help menu goes straight to a page, in the same window
    window.show_help("keys")
    assert window._help is helper
    assert helper.name == "keys"
    titles = [a.text() for a in window.help_menu.actions() if a.text()]
    assert titles == [
        "Composer Help",
        "TalkPipe in Brief",
        "Components Worth Knowing",
        "Keyboard Shortcuts",
        "About",
    ]


def test_searching_the_help_narrows_the_pages(window):
    window.show_help()
    helper = window._help
    assert helper.matching("") == NAMES
    assert "data" in helper.matching("set_as")
    assert helper.matching("zzz no such words") == []
    helper.search.setText("round_robin")
    assert helper.name == "flow"
    hidden = {n for n, item in helper._items.items() if item.isHidden()}
    assert "flow" not in hidden
    assert "keys" in hidden
    assert helper.page.textCursor().selectedText() == "round_robin"
    helper.search.clear()
    assert not any(item.isHidden() for item in helper._items.values())


def test_recipes_wait_behind_the_selected_step(window, app):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLabel

    window.show()
    composer = window.composer
    recipes.plugin(composer)
    composer.add_pane("Assistant", QLabel("hello"))
    app.processEvents()
    pane = next(p for p in composer.panes() if p.windowTitle() == "Recipes")
    step = window.docks["Selected step"]
    assert pane.visibleRegion().isEmpty()
    assert not step.visibleRegion().isEmpty()

    # with them in front, a click on a step still shows its form
    pane.raise_()
    app.processEvents()
    assert step.visibleRegion().isEmpty()
    node = composer.add_step("echo", kind="source")
    centre = window.view.mapFromScene(
        window.scene.items_by_id[node].sceneBoundingRect().center()
    )
    QTest.mouseClick(window.view.viewport(), Qt.MouseButton.LeftButton, pos=centre)
    app.processEvents()
    assert not step.visibleRegion().isEmpty()


def test_a_step_added_from_the_component_list_shows_its_form(window, app):
    # "A first pipeline": drag echo onto the canvas, then type into its data
    # field on the right, which must be the Selected step form, not Recipes
    from PySide6.QtCore import QPointF

    window.show()
    composer = window.composer
    recipes.plugin(composer)
    app.processEvents()
    pane = next(p for p in composer.panes() if p.windowTitle() == "Recipes")
    step = window.docks["Selected step"]
    pane.raise_()
    app.processEvents()
    assert step.visibleRegion().isEmpty()

    window.scene.drop_component("source", "echo", QPointF(200, 200))
    app.processEvents()
    assert not step.visibleRegion().isEmpty()

    pane.raise_()
    app.processEvents()
    window._on_palette_activated("segment", "print")  # a double click
    app.processEvents()
    assert not step.visibleRegion().isEmpty()
    assert window.composer.script().splitlines()[-1].strip() == "| print"


def test_hovering_over_a_parameter_shows_its_help(window, app):
    hint = param_hint(Param("n", "int", "5", "How many <items> to keep", True))
    assert "How many &lt;items&gt; to keep" in hint
    assert "Type: int" in hint
    assert "Default: 5" in hint
    assert "Required" in hint
    # a shared parameter the component does not document is still explained
    assert "whole item" in param_hint(Param("field"))
    assert "no description" in param_hint(Param("mystery"))

    window.composer.import_script("INPUT FROM echo[data=1] | llmPrompt", True)
    window.scene.select(list(window.workflow.nodes)[1])
    app.processEvents()
    editor = window.inspector.editors["system_prompt"]
    assert "The system prompt for the model" in editor.toolTip()
    # on the field itself, and on its label
    assert editor.edit.toolTip() == editor.toolTip()
    label = window.inspector.form.labelForField(editor)
    assert label.toolTip() == editor.toolTip()
    # the large-editor button keeps its own hint
    assert editor.expand.toolTip() == "Edit this value in a large window"
