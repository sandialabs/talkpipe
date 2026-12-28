"""The plugins the composer comes with: recipes and export."""

import os
import shlex
from importlib.metadata import entry_points
from pathlib import Path

import pytest
import yaml
from PySide6.QtWidgets import QApplication

import talkpipe
from talkpipe.app.composer import plugins
from talkpipe.app.composer.api import Recipe, WorkflowError
from talkpipe.app.composer.builtin import export as ex
from talkpipe.app.composer.builtin import recipes
from talkpipe.app.composer.importer import workflow_from_script
from talkpipe.app.composer.ui.main_window import MainWindow
from talkpipe.catalog import check_params
from talkpipe.chatterlang import compile as compile_script
from talkpipe.util.config import reset_config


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


@pytest.fixture(autouse=True)
def fresh_config():
    yield
    reset_config()


def titles(window):
    return [dock.windowTitle() for dock in window.composer.panes()]


def test_the_built_in_plugins_are_offered_as_entry_points():
    offered = {e.name: e for e in entry_points(group=plugins.GROUP)}
    for name, module in (("recipes", recipes), ("export", ex)):
        assert offered[name].load() is module.plugin
    # the configuration is in the Settings window, not a plugin
    assert "environment" not in offered


def test_each_plugin_adds_its_pane(window):
    recipes.plugin(window.composer)
    ex.plugin(window.composer)
    assert titles(window) == ["Recipes", "Export"]


# -- recipes ---------------------------------------------------------------


@pytest.mark.parametrize("recipe", recipes.RECIPES, ids=lambda r: r.name)
def test_every_recipe_draws_without_problems(window, recipe):
    pane = recipes.RecipesPane(window.composer)
    pane.listing.setCurrentRow(recipes.RECIPES.index(recipe))
    assert pane.summary.text() == recipe.summary
    assert pane.note.text() == ""
    pane.use(replace=True)
    assert window.composer.script().split() == recipe.script.split()
    assert window.composer.problems() == []


def named(name):
    return next(recipe for recipe in recipes.RECIPES if recipe.name == name)


PIPES = str(Path("docs", "pipes.md"))
OTHER = str(Path("docs", "other.md"))
SQUARES = [str({"n": n, "square": n * n}) for n in range(1, 6)]

# what each recipe that needs no model prints, given two files under docs/
# and, for the two that read what is typed, one typed line; nobody is there
# to answer the ones that ask, so each gets its default
OFFLINE_OUTPUT = {
    "Filter and format numbers": [f"{n} squared is {n * n}" for n in range(3, 21, 3)],
    "Tidy and deduplicate text": ["hello, world!", "good morning"],
    "Count words as you type": ["3 words: moves items along"],
    "Find files that mention a word": [str({"source": PIPES})],
    "Index files for word search": [str({"source": OTHER}), str({"source": PIPES})],
    "Search your files": ["Title: pipes.md", f"File: {PIPES}"],
    "Two branches side by side": ["HELLO WORLD", "dlrow olleh"],
    "Double in a loop": ["32"],
    "Greet by name": ["Hello, world!"],
    "Pick from a list": ["hello world"],
    "Count the words of a file you choose": [str({"source": "README.md", "words": 3})],
    "Watch a gauge and a progress bar": [str(n * n) for n in range(1, 21)],
    "Fill a table and save it": SQUARES,
}

# the components that ask or show, each used by a recipe that needs nothing
SHOWN_OFFLINE = {
    "askText",
    "askChoice",
    "askFile",
    "showProgress",
    "showGauge",
    "showTable",
    "saveAs",
}


def test_the_recipes_that_need_no_model_come_first():
    assert [recipe.name for recipe in recipes.OFFLINE_RECIPES] == list(OFFLINE_OUTPUT)
    assert recipes.RECIPES[: len(OFFLINE_OUTPUT)] == recipes.OFFLINE_RECIPES
    for recipe in recipes.OFFLINE_RECIPES:
        assert recipe.summary.startswith("Needs no model.")
        for kind, name in recipes.components_of(recipe):
            assert check_params(name, kind) is None, name


def test_the_recipes_that_need_no_model_run_as_they_are(tmp_path, monkeypatch, capsys):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "pipes.md").write_text("A pipeline moves items along.\n")
    (docs / "other.md").write_text("Nothing about that here.\n")
    (tmp_path / "README.md").write_text("Three words here.\n")
    monkeypatch.chdir(tmp_path)
    for recipe in recipes.OFFLINE_RECIPES:
        # a typed line stands in for the prompt, which needs a terminal
        script = recipe.script.replace(
            "INPUT FROM prompt", 'INPUT FROM echo[data="moves items along"]'
        )
        # formatItem wraps its lines at 80 columns, and under a deep temporary
        # directory a file's path is longer than that: it would be printed
        # over two lines, and the path taken out below would not be found
        script = script.replace("| formatItem[", "| formatItem[wrap_width=100000, ")
        compile_script(script).as_function()()
        out = capsys.readouterr().out.replace(f"{tmp_path}{os.sep}", "")
        # sorted: a fork's branches print in either order
        assert sorted(out.splitlines()) == sorted(OFFLINE_OUTPUT[recipe.name])
    # the save dialog's default is where the rows went
    assert (tmp_path / "squares.txt").read_text().splitlines() == SQUARES


def test_recipes_that_need_no_model_ask_and_show():
    used = {
        name
        for recipe in recipes.OFFLINE_RECIPES
        for _kind, name in recipes.components_of(recipe)
    }
    assert used >= SHOWN_OFFLINE


def test_recipe_names_are_distinct():
    names = [recipe.name for recipe in recipes.RECIPES]
    assert len(set(names)) == len(names)


def test_a_recipe_is_added_below_and_undone_in_one_step(window):
    composer = window.composer
    composer.import_script('INPUT FROM echo[data="mine"] | print', replace=True)
    before = composer.script()
    pane = recipes.RecipesPane(composer)
    pane.listing.setCurrentRow(recipes.RECIPES.index(named("Ask a model")))
    pane.use(replace=False)
    assert composer.script().startswith(before + ";")
    assert len(composer.steps()) == 2 + 3
    composer.undo()
    assert composer.script() == before


def test_a_recipe_says_what_is_not_installed():
    recipe = named("Ask a model")
    assert recipes.components_of(recipe) == [
        ("segment", "llmPrompt"),
        ("segment", "print"),
        ("source", "echo"),
    ]
    missing = recipes.missing_components(recipe, lambda name, kind: name != "llmPrompt")
    assert missing == [("segment", "llmPrompt")]


def test_a_recipe_a_plugin_adds_shows_in_the_tab_and_in_recipes(window):
    composer = window.composer
    composer.add_recipe("Early", "Added before the tab.", "INPUT FROM echo | print")
    pane = recipes.plugin(composer)
    pane.listing.setCurrentRow(1)
    added = composer.add_recipe(
        Recipe("Late", "Added after the tab.", 'INPUT FROM echo[data="hi"] | print')
    )
    listed = [pane.listing.item(row).text() for row in range(pane.listing.count())]
    built_in = [recipe.name for recipe in recipes.RECIPES]
    assert listed == [*built_in, "Early", "Late"]
    assert pane.listing.currentRow() == 1  # the chosen recipe stays chosen
    assert [r["name"] for r in composer.recipes()] == listed
    assert composer.recipes()[-1] == {
        "name": "Late",
        "summary": "Added after the tab.",
        "script": added.script,
        "missing": [],
    }
    pane.listing.setCurrentRow(listed.index("Late"))
    assert pane.summary.text() == "Added after the tab."
    pane.use(replace=True)
    assert composer.script() == 'INPUT FROM echo[data="hi"]\n| print'


def test_an_added_recipe_says_what_is_not_installed(window):
    composer = window.composer
    composer.add_recipe("Theirs", "Uses another package.", "INPUT FROM echo | noSuch")
    assert composer.recipes()[-1]["missing"] == ["noSuch"]
    assert all(r["missing"] == [] for r in composer.recipes()[:-1])
    pane = recipes.RecipesPane(composer)
    pane.listing.setCurrentRow(pane.listing.count() - 1)
    assert pane.note.text() == "Not installed here: noSuch."


def test_a_recipe_that_cannot_be_listed_is_refused(window):
    composer = window.composer
    before = composer.recipes()
    with pytest.raises(WorkflowError, match="already a recipe"):
        composer.add_recipe("Ask a model", "Taken.", "INPUT FROM echo | print")
    with pytest.raises(WorkflowError):
        composer.add_recipe("Broken", "Does not parse.", "INPUT FROM | |")
    assert composer.recipes() == before


def test_packages_offer_recipes_through_entry_points(app, monkeypatch):
    class Entry:
        def __init__(self, name, loaded):
            self.name, self.loaded = name, loaded

        def load(self):
            if isinstance(self.loaded, Exception):
                raise self.loaded
            return self.loaded

    one = Recipe("One", "A single recipe.", "INPUT FROM echo | print")
    two = Recipe("Two", "One of a list.", "INPUT FROM echo | firstN[n=1]")
    entries = {
        plugins.RECIPES_GROUP: [
            Entry("several", [two, "not a recipe", one]),
            Entry("broken", ImportError("no such module")),
            Entry("a", one),
        ]
    }
    monkeypatch.delenv(plugins.DISABLE_VARIABLE, raising=False)
    monkeypatch.setattr(plugins, "entry_points", lambda group: entries.get(group, []))
    w = MainWindow()
    try:
        offered = w.composer.recipes()[len(recipes.RECIPES) :]
        assert [r["name"] for r in offered] == ["One", "Two"]
    finally:
        w.close()
        w.deleteLater()
    off = MainWindow(load_plugins=False)
    assert len(off.composer.recipes()) == len(recipes.RECIPES)
    off.close()
    off.deleteLater()
    monkeypatch.setenv(plugins.DISABLE_VARIABLE, "1")
    assert plugins.offered_recipes() == []


# -- export ----------------------------------------------------------------

LINEAR = 'INPUT FROM echo[data="a,b,c"] | firstN[n=2] | toDict[field_list="_:t"]'
FORKED = (
    'INPUT FROM echo[data="a,b,c"] '
    '| fork([mode="round_robin"] firstN[n=1] | toDict[field_list="_:t"], '
    'slice[range="0:1"])'
)
FED = '| firstN[n=2] | toDict[field_list="_:t"]'
VARIABLES = '| firstN[n=2] | @kept; INPUT FROM @kept | toDict[field_list="_:t"]'
LOOPED = (
    'INPUT FROM echo[data="a"] | @x; '
    'LOOP 2 TIMES { INPUT FROM @x | toDict[field_list="_:t"] | @x }; '
    "INPUT FROM @x"
)


def words(shell):
    """A generated command as the shell would split it."""
    return shlex.split(shell.replace("\\\n", ""), comments=True)


def run_function(script, *arguments, name="made", **options):
    source = ex.export(ex.FUNCTION, workflow_from_script(script), name, **options)
    namespace = {}
    exec(compile(source, "exported.py", "exec"), namespace)
    return source, namespace["run"](*arguments)


def test_a_straight_pipeline_is_written_with_the_pipe_api():
    source = ex.export(ex.PYTHON, workflow_from_script(LINEAR), "made")
    assert "compile" not in source
    assert "from talkpipe.pipe.io import echo" in source
    assert "    | firstN(n=2)\n" in source


def test_the_function_compiles_the_script_and_makes_a_function_of_it():
    source, result = run_function(LINEAR)
    assert "from talkpipe.chatterlang import compile as compile_" in source
    assert "pipeline = compile_(SCRIPT)" in source
    assert "talkpipe.pipe" not in source  # no pipe API in this form
    assert result == [{"t": "a"}, {"t": "b"}]
    namespace = {}
    exec(compile(source, "exported.py", "exec"), namespace)
    workflow = workflow_from_script(LINEAR)
    assert namespace["SCRIPT"].strip() == ex.workflow_script(workflow).text
    # a fork, and a source on its own, go the same way
    _, forked = run_function(FORKED)
    assert sorted(map(str, forked)) == ["b", "{'t': 'a'}"]
    _, alone = run_function('INPUT FROM echo[data="a,b"]')
    assert alone == ["a", "b"]


def test_a_fork_keeps_its_mode_and_a_builtin_name_is_not_shadowed():
    source = ex.export(ex.PYTHON, workflow_from_script(FORKED), "made")
    assert "mode=ForkMode.ROUND_ROBIN" in source
    assert "slice as slice_" in source
    broadcast = ex.export(
        ex.PYTHON, workflow_from_script("| fork(firstN, firstN)"), "f"
    )
    assert "mode=ForkMode.BROADCAST" in broadcast


def test_a_workflow_that_takes_input_becomes_a_function_of_items():
    source, result = run_function(FED, ["p", "q", "r"])
    # no function around it: the pipeline, then the optional part
    assert "def " not in source
    assert source.index("\npipeline = compile_(SCRIPT)") < source.index("# Optional")
    assert '#     result = run(["an item", "another"])' in source
    assert "#     print(result)    # a list of the items the workflow emits" in source
    assert "# or from another file: from made import run" in source
    assert "run = pipeline.as_function(single_in=False, single_out=False)" in source
    assert "#   single_in=True   it takes one item" in source
    assert "#   single_out=True  it returns the one item emitted" in source
    assert result == [{"t": "p"}, {"t": "q"}]


def test_the_function_can_take_and_return_one_item():
    one = '| toDict[field_list="_:t"]'
    source, result = run_function(one, "p", single_in=True, single_out=True)
    assert '#     result = run("an item")' in source
    assert "#     print(result)    # the one item the workflow emits" in source
    assert "as_function(single_in=True, single_out=True)" in source
    assert result == {"t": "p"}

    source, result = run_function(one, "p", single_in=True)
    assert result == [{"t": "p"}]

    # nothing is emitted for one item out: as_function says so
    source = ex.export(ex.FUNCTION, workflow_from_script(FED), "made", single_out=True)
    namespace = {}
    exec(compile(source, "exported.py", "exec"), namespace)
    with pytest.raises(ValueError, match="Expected 1 result"):
        namespace["run"](["p", "q", "r"])


def test_a_workflow_with_a_source_takes_nothing_whatever_is_asked():
    source, result = run_function(LINEAR, single_in=True, single_out=False)
    assert "#     result = run()" in source
    assert "run = pipeline.as_function(single_out=False)" in source
    assert "single_in does not apply" in source
    assert result == [{"t": "a"}, {"t": "b"}]
    alone = ex.export(ex.PYTHON, workflow_from_script('INPUT FROM echo[data="a"]'))
    assert "compile" not in alone


@pytest.mark.parametrize(
    ("script", "reason"),
    [(VARIABLES, "several pipelines"), (LOOPED, "has a loop")],
)
def test_what_the_pipe_api_cannot_say_is_compiled_from_the_script(script, reason):
    workflow = workflow_from_script(script)
    assert reason in ex.export(ex.PYTHON, workflow, "made")
    source = ex.export(ex.FUNCTION, workflow, "made")
    assert "pipeline = compile_(SCRIPT)" in source
    namespace = {}
    exec(compile(source, "exported.py", "exec"), namespace)
    assert namespace["SCRIPT"].strip() == ex.workflow_script(workflow).text
    if script is VARIABLES:
        assert namespace["run"](["p", "q", "r"]) == [{"t": "p"}, {"t": "q"}]
    else:
        assert namespace["run"]() == [{"t": {"t": "a"}}]


def test_a_compiled_export_does_not_import_the_classes_it_does_not_use():
    workflow = workflow_from_script('INPUT FROM echo[data="a"] | noSuchStep | print')
    source = ex.export(ex.PYTHON, workflow, "made")
    assert "noSuchStep is not installed here" in source
    assert "pipeline = compile_(SCRIPT)" in source
    assert "import echo" not in source
    assert "import Print" not in source


def test_the_python_file_builds_the_same_pipeline():
    source = ex.export(ex.PYTHON, workflow_from_script(LINEAR), "made")
    namespace = {"__name__": "exported"}
    exec(compile(source, "exported.py", "exec"), namespace)
    assert list(namespace["pipeline"]()) == [{"t": "a"}, {"t": "b"}]
    fed = ex.export(ex.PYTHON, workflow_from_script(FED), "made")
    assert "for _item in pipeline(lines):" in fed
    compile(fed, "exported.py", "exec")


def test_a_configuration_key_is_read_when_the_code_runs(monkeypatch):
    monkeypatch.setenv("TALKPIPE_HOW_MANY", "1")
    reset_config()
    workflow = workflow_from_script('INPUT FROM echo[data="a,b"] | firstN[n=$how_many]')
    assert ex.config_keys(workflow) == ["how_many"]
    source = ex.export(ex.PYTHON, workflow, "made")
    assert "firstN(n=config['how_many'])" in source
    # the function compiles the script, which reads the key itself
    assert "firstN[n=$how_many]" in ex.export(ex.FUNCTION, workflow, "made")
    # both Python forms say where the value comes from, as the shell form does
    note = "# $how_many: set how_many = ... in ~/.talkpipe.toml, or TALKPIPE_HOW_MANY"
    assert note in source
    assert note in ex.export(ex.FUNCTION, workflow, "made")
    shell = ex.export(ex.SHELL, workflow)
    assert "# $how_many: pass --how_many VALUE, or set TALKPIPE_HOW_MANY." in shell
    compose = yaml.safe_load(ex.export(ex.COMPOSE, workflow))
    assert compose["services"]["workflow"]["environment"] == {
        "TALKPIPE_HOW_MANY": "${TALKPIPE_HOW_MANY}"
    }


def test_the_shell_command_carries_the_script_whole():
    script = '| llmPrompt[system_prompt="It\'s two\nlines"] | print'
    workflow = workflow_from_script(script)
    workflow.settings["modules"] = ["my module.py"]
    text = ex.export(ex.SHELL, workflow)
    command = words(text)
    assert command == [
        "chatterlang_script",
        "--stdin",
        "--load-module",
        "my module.py",
        "--script",
        ex.workflow_script(workflow).text,
    ]
    assert "--stdin" not in ex.export(ex.SHELL, workflow_from_script(LINEAR))


def test_the_compose_service_runs_or_serves_the_script():
    once = yaml.safe_load(
        ex.export(ex.COMPOSE, workflow_from_script(LINEAR), "My flow")
    )
    service = once["services"]["my-flow"]
    assert service["image"] == ex.image_for(talkpipe.__version__)
    assert service["command"] == [
        "chatterlang_script",
        "--script",
        # nobody sees what a container works out unless it is printed
        ex.workflow_script(workflow_from_script(LINEAR)).text + "\n| print",
    ]
    assert "ports" not in service

    workflow = workflow_from_script(FED)
    workflow.settings["modules"] = ["/home/me/extra.py"]
    workflow.settings["serve"] = {"port": 9000}
    served = yaml.safe_load(ex.export(ex.COMPOSE, workflow))["services"]["workflow"]
    assert served["command"][:5] == ["chatterlang_serve", "-o", "0.0.0.0", "-p", "9000"]
    assert served["command"][5:7] == ["--load-module", "/app/modules/extra.py"]
    assert served["ports"] == ["127.0.0.1:9000:9000"]
    assert served["volumes"] == ["/home/me/extra.py:/app/modules/extra.py:ro"]

    # a relative module path is written so compose reads it as a file, not
    # as the name of a volume
    workflow.settings["modules"] = ["extra.py", "../lib/more.py"]
    served = yaml.safe_load(ex.export(ex.COMPOSE, workflow))["services"]["workflow"]
    assert served["volumes"] == [
        "./extra.py:/app/modules/extra.py:ro",
        "../lib/more.py:/app/modules/more.py:ro",
    ]


def test_names_and_the_empty_workflow():
    assert ex.identifier("My flow.tpflow") == "my_flow"
    assert ex.identifier("3 steps") == "workflow_3_steps"
    assert ex.identifier("class") == "workflow_class"
    assert ex.identifier("!!!") == "workflow"
    from talkpipe.app.composer.model import Workflow

    for kind in ex.FORMATS:
        assert ex.export(kind, Workflow()) == ex.EMPTY


@pytest.mark.parametrize("recipe", recipes.RECIPES, ids=lambda r: r.name)
def test_every_recipe_exports_in_every_format(recipe):
    workflow = workflow_from_script(recipe.script)
    script = ex.workflow_script(workflow).text
    assert ex.export(ex.SCRIPT, workflow) == script + "\n"
    for kind in (ex.PYTHON, ex.FUNCTION):
        compile(ex.export(kind, workflow, recipe.name), "exported.py", "exec")
    assert words(ex.export(ex.SHELL, workflow))[-1] == script
    compose = yaml.safe_load(ex.export(ex.COMPOSE, workflow, recipe.name))
    [service] = compose["services"].values()
    assert service["command"][-1] == script


def test_the_pane_follows_the_workflow_and_saves(window, tmp_path):
    composer = window.composer
    pane = ex.ExportPane(composer)
    pane.show()
    assert pane.text.toPlainText() == ex.EMPTY
    composer.import_script(LINEAR, replace=True)
    assert pane.text.toPlainText() == composer.script() + "\n"

    assert pane.single_out.isHidden()
    pane.choose(ex.FUNCTION)
    assert "run = pipeline.as_function(single_out=False)" in pane.text.toPlainText()
    assert not pane.single_out.isHidden()
    assert not pane.single_in.isEnabled()
    pane.single_out.setChecked(True)
    assert "# the one item the workflow emits" in pane.text.toPlainText()
    assert "as_function(single_out=True)" in pane.text.toPlainText()
    pane.single_out.setChecked(False)
    window.save_to(tmp_path / "Find things.tpflow")
    pane.refresh()
    assert "from find_things import run" in pane.text.toPlainText()
    pane.name.setText("chosen")
    assert "from chosen import run" in pane.text.toPlainText()

    composer.add_step("print", after=composer.steps()[-1]["id"])
    assert "| print" in pane.text.toPlainText()
    pane.save_to(tmp_path / "out.py")
    assert (tmp_path / "out.py").read_text() == pane.text.toPlainText()
    pane.copy()
    assert QApplication.clipboard().text() == pane.text.toPlainText()
    pane.close()


def test_a_hidden_pane_catches_up_when_shown(window):
    pane = ex.ExportPane(window.composer)
    window.composer.import_script(LINEAR, replace=True)
    assert pane.text.toPlainText() == ex.EMPTY  # not written while unseen
    pane.show()
    assert pane.text.toPlainText() == window.composer.script() + "\n"
    pane.close()


@pytest.mark.parametrize("kind", [ex.SCRIPT, ex.PYTHON, ex.FUNCTION])
@pytest.mark.parametrize("fed", [False, True])
def test_the_lines_that_use_an_export_work(window, tmp_path, monkeypatch, kind, fed):
    source = "" if fed else 'INPUT FROM echo[data="an item|another", delimiter="|"] '
    window.composer.import_script(source + "| firstN[n=5]", replace=True)
    pane = ex.ExportPane(window.composer)
    name = f"used_{ex.FORMATS.index(kind)}_{fed}".lower()
    pane.choose(kind)
    pane.name.setText(name)
    pane.save_to(tmp_path / ex.FILE_NAMES[kind].format(name=name))
    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    pane.view.setCurrentIndex(1)
    pane.copy()
    seen: dict = {}
    exec(QApplication.clipboard().text(), seen)
    assert seen.get("items", seen.get("result")) == ["an item", "another"]


def test_every_form_says_what_it_is_for_and_the_folder_has_a_window(window):
    window.composer.import_script(LINEAR, replace=True)
    pane = ex.ExportPane(window.composer)
    for form in (*ex.FORMATS, ex.FOLDER):
        pane.choose(form)
        assert ex.ABOUT[form] in pane.what_for.text() or form == ex.FOLDER
    # it starts with a feed: no window and no other file is promised
    assert "gets its data itself" in pane.what_for.text()
    assert pane.text.isHidden()
    pane.save_button.click()
    assert window.workbench.dialog.windowTitle() == "Export as a folder"
    window.workbench.dialog.reject()


def test_the_export_loads_the_modules_from_settings_too(window, tmp_path):
    from talkpipe.app.composer import settings

    shared, own = str(tmp_path / "shared.py"), str(tmp_path / "own.py")
    try:
        settings.set_global_modules([shared])
        window.set_project_modules([own])
        pane = ex.ExportPane(window.composer)
        window.composer.import_script(LINEAR, replace=True)
        pane.choose(ex.SHELL)
        text = pane.text.toPlainText()
        assert f"--load-module {shared}" in text
        assert text.index(shared) < text.index(own)
        pane.choose(ex.FUNCTION)
        assert f"load_module_file({shared!r}" in pane.text.toPlainText()
    finally:
        settings.set_global_modules([])


def test_a_name_is_for_the_workflow_it_was_typed_for(window):
    pane = ex.ExportPane(window.composer)
    pane.show()
    window.composer.import_script(LINEAR, replace=True)
    pane.name.setText("first")
    first = window.tab
    window.new_tab()
    window.composer.import_script(LINEAR, replace=True)
    pane.refresh()
    assert pane.chosen_name() == "workflow"
    window.show_tab(first)
    pane.refresh()
    assert pane.chosen_name() == "first"
    pane.close()


def test_the_export_panel_fits_a_small_screen(window, app):
    pane = ex.ExportPane(window.composer)
    pane.resize(300, 500)
    pane.show()
    app.processEvents()
    # every form is in view, and most of the height is the code's
    for button in pane.forms.buttons():
        assert button.width() >= button.sizeHint().width()
        assert button.mapTo(pane, button.rect().topRight()).x() < pane.width()
    assert pane.text.height() > 200
    pane.close()


def test_the_compose_image_matches_the_talkpipe_version():
    assert ex.image_for("1.5.0") == "ghcr.io/sandialabs/talkpipe:1.5.0"
    assert ex.image_for("1.5.0a1") == "ghcr.io/sandialabs/talkpipe:experimental"
    assert ex.image_for("1.5.0rc2") == "ghcr.io/sandialabs/talkpipe:experimental"
    assert ex.image_for("1.5.1.dev3+g1234567") == ex.IMAGE


@pytest.fixture
def setup_segment():
    """A segment that only defines something, as a plugin's tool does."""
    from talkpipe.chatterlang import registry
    from talkpipe.pipe import core
    from talkpipe.pipe.category import declare_setup

    @registry.register_segment("defineForTest")
    @declare_setup()
    @core.segment()
    def defineForTest(items, name: str = ""):
        """Define something by name; items pass through."""
        yield from items

    yield "defineForTest"
    registry.segment_registry._registry.pop("defineForTest", None)


def test_a_statement_that_only_sets_something_up_asks_for_no_input(setup_segment):
    """A tool defined ahead of the pipeline that uses it: the workflow was
    taken for one that reads typed input."""
    defined = workflow_from_script(
        '| defineForTest[name="t"]; INPUT FROM echo[data="a"] | print'
    )
    assert not ex.takes_input(defined)
    command = ex.shell_command(defined)
    assert "--stdin" not in command
    assert "standard input" not in command
    # followed by other steps it is a pipeline like any other
    assert ex.takes_input(workflow_from_script('| defineForTest[name="t"] | print'))
    assert ex.takes_input(workflow_from_script(FED))
