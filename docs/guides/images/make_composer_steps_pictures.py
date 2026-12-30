"""Regenerate the pictures of docs/guides/composer-step-by-step.md.

``python docs/guides/images/make_composer_steps_pictures.py --model llama3.2``
follows the guide without a display. It needs that model on an Ollama at
http://localhost:11434, the address in the pictures.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from make_composer_pictures import app, picture, settle  # sets HOME, offscreen
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QTabBar, QWidget

from talkpipe.app.composer.builtin import export, recipes
from talkpipe.app.composer.ui.environment import EnvironmentPage
from talkpipe.app.composer.ui.main_window import MainWindow
from talkpipe.app.composer.ui.start import StartPage

NOTES = {
    "anna.txt": "The new release is great, but the export button does nothing on "
    "my laptop. I click it and no file appears. I need the report by Friday.",
    "ben.txt": "Is there a way to share a project with a colleague who does not "
    "have an account? I could not find it in the manual.",
    "carla.txt": "Just wanted to say thank you. Setting this up took ten minutes "
    "and the whole team is using it already.",
    "dmitri.txt": "Since yesterday I am logged out every few minutes and lose what "
    "I typed. It happens in two different browsers.",
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="llama3.2")
    model = parser.parse_args().model
    for name in [n for n in os.environ if n.upper().startswith("TALKPIPE_")]:
        del os.environ[name]
    notes = Path(os.environ["HOME"]) / "notes"
    notes.mkdir()
    for name, text in NOTES.items():
        (notes / name).write_text(text + "\n", encoding="utf-8")

    window = MainWindow(load_plugins=False)
    window.confirm_discard = False
    window.resize(1360, 920)
    window.show()
    settle()
    window.resizeDocks([window.docks["Workflow"]], [250], Qt.Orientation.Vertical)
    export.plugin(window.composer)
    recipes.plugin(window.composer)
    window.docks["Selected step"].raise_()
    bench = window.workbench

    def shot(name: str) -> None:
        picture(window, f"composer-steps-{name}.png")

    def marked(name: str, widget: QWidget, area: QRect) -> None:
        """A picture of the window with a frame around what to click."""
        settle()
        shown = window.grab()
        place = area.translated(widget.mapTo(window, QPoint(0, 0)))
        painter = QPainter(shown)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor("#dc2626"), 4))
        painter.drawRoundedRect(place.adjusted(-6, -5, 6, 5), 8, 8)
        painter.end()
        shown.save(str(Path(__file__).parent / f"composer-steps-{name}.png"))

    def menu_picture(name: str, node: str, *path: str) -> None:
        """The right-click menu of a step, open along ``path``, whose last
        entry is framed and then chosen."""
        settle()
        shown = window.grab()
        painter = QPainter(shown)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        card = window.scene.items_by_id[node].sceneBoundingRect().center()
        view = window.view
        at = view.viewport().mapTo(window, view.mapFromScene(card))
        menu = bench.menu_for(node)
        for text in path:
            action = next(a for a in menu.actions() if a.text() == text)
            menu.setActiveAction(action)
            painter.drawPixmap(at, menu.grab())
            place = menu.actionGeometry(action).translated(at)
            at = place.topRight()
            menu = action.menu() or menu
        painter.setPen(QPen(QColor("#dc2626"), 4))
        painter.drawRoundedRect(place.adjusted(-4, -3, 4, 3), 8, 8)
        painter.end()
        shown.save(str(Path(__file__).parent / f"composer-steps-{name}.png"))
        action.trigger()
        settle()

    def say(line: str) -> None:
        """Type a line for the running workflow and wait for the reply."""
        window.prompt_line.setText(line)
        window.send_prompt_line()
        settle(window.prompt_line.isEnabled)

    def add(kind: str, name: str) -> str:
        """Double-click a component, and the id of the step it adds."""
        window.picker.show_component(kind, name)
        window.picker.add_current()
        settle()
        return window.scene.selected_node().id

    def fill(**values: str) -> None:
        for name, value in values.items():
            window.inspector.set_value(name, value)
        settle()

    def run() -> None:
        window.run()
        settle(lambda: not window.runner.is_running())

    def test() -> None:
        window.test_selected_step()
        settle(lambda: not window._checking)

    # Part 1: hello world
    blank = window.findChild(StartPage).blank
    marked("0-start", blank, blank.rect())
    bench.open_data("blank")
    bar, at = next(
        (bar, at)
        for bar in window.findChildren(QTabBar)
        for at in range(bar.count())
        if bar.tabText(at) == "Recipes"
    )
    marked("1-empty", bar, bar.tabRect(at))
    echo = add("source", "echo")
    fill(data="Hello,world")
    shot("2-echo")
    add("segment", "print")
    run()
    window.fit_action.trigger()
    window.tabs.setCurrentWidget(window.run_panel)
    shot("3-run")
    window.scene.select(echo)
    window.tabs.setCurrentWidget(bench.pane)

    # Part 2: a model
    window.settings_dialog()
    settle()
    [page] = [w for w in app.allWidgets() if isinstance(w, EnvironmentPage)]
    for key, value in (
        ("default_model_source", "ollama"),
        ("default_model_name", model),
    ):
        page.key.setText(key)
        page._show(key)
        page.value.setEditText(value)
        page.save_to_file()
    picture(page.window(), "composer-steps-4-settings.png")
    page.window().accept()
    settle()

    bench.start_with("echo", {"data": "Say hello in five words.", "delimiter": ""})
    add("segment", "llmPrompt")
    window.fit_action.trigger()
    shot("5-untested")
    fill(model="llama9")
    test()
    window.tabs.setCurrentWidget(window.problems)
    shot("6-failed")
    fill(model="")
    test()
    run()
    window.tabs.setCurrentWidget(bench.pane)
    shot("7-passed")

    first, ask = window.workflow.nodes
    menu_picture("7-chat-replace", first, "Replace with", "Type lines while it runs")
    window.scene.select(ask)
    fill(multi_turn="True")
    add("segment", "print")
    window.fit_action.trigger()
    window.run()
    settle(window.prompt_line.isEnabled)
    say("My name is Maria and I grow tomatoes. Reply in one sentence.")
    say("What do I grow?")
    shot("7-chat")
    window.end_prompt_input()
    settle(lambda: not window.runner.is_running())

    # Part 3: a folder of notes
    bench.start_with("readDocuments", {"path": str(notes)})
    run()
    window.picker.explain.setChecked(True)
    window.picker.show_component("segment", "llmPrompt")
    settle()  # the legend and the help take room from the list
    window.picker.tree.scrollToItem(window.picker.tree.currentItem())
    shot("8-next")

    wrong = add("segment", "listFiles")
    window.tabs.setCurrentWidget(window.problems)
    window.fit_action.trigger()
    shot("9-misfit")
    window.scene.select(wrong)
    window.delete_action.trigger()
    settle()

    window.tabs.setCurrentWidget(bench.pane)
    window.scene.select(next(iter(window.workflow.nodes)))
    add("segment", "llmPrompt")
    fill(
        system_prompt="Summarize the message in one short sentence.",
        set_as="summary",
    )
    test()
    run()
    window.fit_action.trigger()
    shot("10-answered")
    fill(
        system_prompt="State in one short sentence what the writer reports or "
        "wants. Do not answer the writer."
    )
    bench.run_from_selected()
    settle(lambda: not window.runner.is_running())
    shot("11-summary")

    add("segment", "classify")
    fill(
        labels="problem,question,praise",
        instructions="problem: something does not work. question: asks how to do "
        "something. praise: only thanks.",
    )
    run()
    table = add("segment", "toDict")
    assert {"title", "summary", "label"} <= {*bench.columns_before(table)}
    fill(field_list="title,label,summary")
    run()
    window.fit_action.trigger()
    shot("12-table")

    window.tabs.setCurrentIndex(1)
    window.use_action.trigger()
    shot("13-export")
    print(window.script.text)
    window.close()


if __name__ == "__main__":
    main()
