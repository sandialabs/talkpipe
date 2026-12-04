"""The plugins the composer comes with: recipes, environment and export."""

import os
import shlex
import stat
from importlib.metadata import entry_points

import pytest
import yaml
from PySide6.QtWidgets import QApplication

from talkpipe.app.composer import plugins
from talkpipe.app.composer.builtin import environment as env
from talkpipe.app.composer.builtin import export as ex
from talkpipe.app.composer.builtin import recipes
from talkpipe.app.composer.importer import workflow_from_script
from talkpipe.app.composer.ui.main_window import MainWindow
from talkpipe.util.config import get_config, reset_config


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
    for name, module in (
        ("recipes", recipes),
        ("environment", env),
        ("export", ex),
    ):
        assert offered[name].load() is module.plugin


def test_each_plugin_adds_its_pane(window):
    recipes.plugin(window.composer)
    env.plugin(window.composer)
    ex.plugin(window.composer)
    assert titles(window) == ["Recipes", "Environment", "Export"]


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


def test_recipe_names_are_distinct():
    names = [recipe.name for recipe in recipes.RECIPES]
    assert len(set(names)) == len(names)


def test_a_recipe_is_added_below_and_undone_in_one_step(window):
    composer = window.composer
    composer.import_script('INPUT FROM echo[data="mine"] | print', replace=True)
    before = composer.script()
    pane = recipes.RecipesPane(composer)
    pane.use(replace=False)
    assert composer.script().startswith(before + ";")
    assert len(composer.steps()) == 2 + 3
    composer.undo()
    assert composer.script() == before


def test_a_recipe_says_what_is_not_installed():
    recipe = recipes.RECIPES[0]
    assert recipes.components_of(recipe) == [
        ("segment", "llmPrompt"),
        ("segment", "print"),
        ("source", "echo"),
    ]
    missing = recipes.missing_components(recipe, lambda name, kind: name != "llmPrompt")
    assert missing == [("segment", "llmPrompt")]


# -- environment: the file -------------------------------------------------


def test_setting_a_key_keeps_comments_and_tables():
    text = '# mine\nDefault_Model_Name = "old"  # which\n\n[logging]\nlevel = 1\n'
    changed = env.set_in_text(text, "default_model_name", "new")
    assert changed == '# mine\nDefault_Model_Name = "new"\n\n[logging]\nlevel = 1\n'
    added = env.set_in_text(text, "llm_timeout", 300)
    assert added.splitlines()[2] == "llm_timeout = 300"
    assert added.endswith("[logging]\nlevel = 1\n")
    assert env.remove_from_text(added, "LLM_TIMEOUT") == text
    assert env.remove_from_text(text, "absent") == text


def test_a_value_is_written_as_valid_toml():
    import tomllib

    value = 'say "hi"\\ on\ttwo\nlines'
    assert tomllib.loads(env.set_in_text("", "greeting", value)) == {"greeting": value}
    assert env.set_in_text("", "flag", True) == "flag = true\n"


def test_what_cannot_be_edited_safely_is_refused():
    with pytest.raises(ValueError, match="by hand"):
        env.set_in_text("a = [\n  1,\n]\n", "a", "x")
    with pytest.raises(ValueError, match="not valid TOML"):
        env.set_in_text("a = = 1\n", "b", "x")


def test_values_are_stored_as_the_setting_takes_them():
    assert env.coerce("llm_timeout", " 300 ") == 300
    assert env.coerce("llm_timeout", "1.5") == 1.5
    assert env.coerce("composer_no_plugins", "True") is True
    assert env.coerce("smtp_server", "12345") == "12345"
    assert env.coerce("my_own_key", "7") == "7"
    with pytest.raises(ValueError, match="number"):
        env.coerce("llm_timeout", "soon")
    with pytest.raises(ValueError, match="true or false"):
        env.coerce("composer_no_plugins", "maybe")


def test_the_file_is_created_private_and_read_back(tmp_path):
    path = tmp_path / "talkpipe.toml"
    assert env.read_file(path) == ({}, "")
    env.save_to_file("default_model_name", "llama3.2", path)
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert env.read_file(path) == ({"default_model_name": "llama3.2"}, "")
    assert get_config(reload=True, path=str(path), ignore_env=True) == {
        "default_model_name": "llama3.2"
    }
    env.remove_from_file("default_model_name", path)
    assert env.read_file(path) == ({}, "")
    path.write_text("a = = 1\n")
    values, problem = env.read_file(path)
    assert values == {}
    assert "not valid TOML" in problem
    with pytest.raises(ValueError, match="environment only"):
        env.save_to_file("OPENAI_API_KEY", "sk", path)


# -- environment: the session and the listing ------------------------------


def test_session_values_are_environment_variables(monkeypatch):
    monkeypatch.delenv("TALKPIPE_MY_KEY", raising=False)
    assert env.set_for_session("my_key", "v") == "TALKPIPE_MY_KEY"
    assert os.environ["TALKPIPE_MY_KEY"] == "v"
    assert get_config().get("my_key") == "v"
    env.clear_for_session("my_key")
    assert "TALKPIPE_MY_KEY" not in os.environ
    assert get_config().get("my_key") is None


def test_a_variable_already_set_keeps_its_spelling(monkeypatch):
    # lower case on purpose: that spelling is what is under test
    monkeypatch.setenv("TALKPIPE_default_model_name", "a")
    assert env.variable_name("default_model_name") == "TALKPIPE_default_model_name"
    env.set_for_session("DEFAULT_MODEL_NAME", "b")
    assert os.environ["TALKPIPE_default_model_name"] == "b"  # noqa: SIM112
    assert env.variable_name("OPENAI_API_KEY") == "OPENAI_API_KEY"
    assert env.variable_name("other", {}) == "TALKPIPE_OTHER"


def test_rows_say_what_is_in_effect_and_where_from():
    listed = env.rows(
        {"default_model_name": "file", "llm_timeout": 60, "mine": "x", "t": {}},
        {
            "TALKPIPE_DEFAULT_MODEL_NAME": "session",
            "TALKPIPE_extra": "e",
            "OPENAI_API_KEY": "sk",
            "HOME": "/h",
        },
        used=["my_text", "llm_timeout"],
    )
    by_key = {row.setting.key: row for row in listed}
    assert [row.setting.key for row in listed[:2]] == ["my_text", "llm_timeout"]
    assert by_key["my_text"].group == env.USED
    assert (by_key["my_text"].value, by_key["my_text"].origin) == (None, "")
    assert (by_key["llm_timeout"].value, by_key["llm_timeout"].origin) == (60, "file")
    model = by_key["default_model_name"]
    assert (model.value, model.origin) == ("session", "session, over the file")
    assert by_key["OPENAI_API_KEY"].origin == "session"
    assert by_key["mine"].group == env.OTHER
    assert by_key["extra"].value == "e"
    assert "t" not in by_key
    assert "HOME" not in by_key
    assert len(by_key) == len(listed)


def test_secrets_are_listed_only_as_set():
    assert env.shown("email_password", "hunter2") == "•••• (set)"
    assert env.shown("OPENAI_API_KEY", "sk") == "•••• (set)"
    assert env.shown("default_model_name", "llama3.2") == "llama3.2"
    assert env.shown("llm_timeout", None) == ""


def test_every_documented_setting_is_one_talkpipe_reads():
    from talkpipe.util import constants

    known = {
        value.lower()
        for name, value in vars(constants).items()
        if name.isupper() and isinstance(value, str)
    }
    for setting in env.SETTINGS:
        assert setting.about
        assert setting.variable or setting.key.lower() in known, setting.key


def find(pane, key):
    for group in range(pane.tree.topLevelItemCount()):
        top = pane.tree.topLevelItem(group)
        for index in range(top.childCount()):
            if top.child(index).text(0) == key:
                return top.text(0), top.child(index)
    return None, None


def test_the_pane_lists_and_changes_settings(window, tmp_path, monkeypatch):
    monkeypatch.delenv("TALKPIPE_MY_TEXT", raising=False)
    path = tmp_path / "talkpipe.toml"
    path.write_text('email_password = "hunter2"\n')
    pane = env.EnvironmentPane(window.composer, path)
    assert find(pane, "my_text") == (None, None)
    window.composer.import_script("INPUT FROM echo[data=$my_text] | print", True)
    group, item = find(pane, "my_text")
    assert (group, item.text(1)) == (env.USED, "not set")

    pane.tree.setCurrentItem(item)
    assert pane.key.text() == "my_text"
    assert "TALKPIPE_MY_TEXT" in pane.about.text()
    assert not pane.unset_button.isEnabled()
    pane.value.setEditText("from the file")
    pane.save_to_file()
    assert 'my_text = "from the file"' in path.read_text()
    assert find(pane, "my_text")[1].text(1) == "from the file  (file)"

    pane.value.setEditText("for now")
    pane.set_for_session()
    assert os.environ["TALKPIPE_MY_TEXT"] == "for now"
    _, item = find(pane, "my_text")
    assert item.text(1) == "for now  (session, over the file)"
    assert pane.tree.currentItem().text(0) == "my_text"
    assert pane.unset_button.isEnabled()

    pane.clear_for_session()
    assert find(pane, "my_text")[1].text(1) == "from the file  (file)"
    pane.remove_from_file()
    assert "my_text" not in path.read_text()
    assert find(pane, "my_text")[1].text(1) == "not set"


def test_the_pane_never_shows_a_secret_and_explains_a_bad_value(window, tmp_path):
    path = tmp_path / "talkpipe.toml"
    path.write_text('email_password = "hunter2"\n')
    pane = env.EnvironmentPane(window.composer, path)
    _, item = find(pane, "email_password")
    assert item.text(1) == "•••• (set)  (file)"
    assert find(pane, "llm_timeout")[1].text(1) == ""
    pane.tree.setCurrentItem(item)
    assert pane.value.currentText() == ""
    assert pane.remove_button.isEnabled()

    _, item = find(pane, "default_model_source")
    pane.tree.setCurrentItem(item)
    assert [pane.value.itemText(i) for i in range(pane.value.count())] == [
        "ollama",
        "openai",
        "anthropic",
    ]
    pane.key.setText("llm_timeout")
    pane.value.setEditText("soon")
    pane.save_to_file()
    assert "takes a number" in pane.message.text()
    assert "llm_timeout" not in path.read_text()

    pane.key.setText("OPENAI_API_KEY")
    pane.key.textEdited.emit("OPENAI_API_KEY")
    assert not pane.file_button.isEnabled()
    assert pane.session_button.isEnabled()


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
    return source, namespace[name](*arguments)


def test_a_straight_pipeline_is_written_with_the_pipe_api():
    source, result = run_function(LINEAR)
    assert "compile" not in source
    assert "from talkpipe.pipe.io import echo" in source
    assert "    | firstN(n=2)\n" in source
    assert result == [{"t": "a"}, {"t": "b"}]


def test_a_fork_keeps_its_mode_and_a_builtin_name_is_not_shadowed():
    source, result = run_function(FORKED)
    assert "mode=ForkMode.ROUND_ROBIN" in source
    assert "slice as slice_" in source
    assert sorted(map(str, result)) == ["b", "{'t': 'a'}"]
    broadcast = ex.export(
        ex.PYTHON, workflow_from_script("| fork(firstN, firstN)"), "f"
    )
    assert "mode=ForkMode.BROADCAST" in broadcast


def test_a_workflow_that_takes_input_becomes_a_function_of_items():
    source, result = run_function(FED, ["p", "q", "r"])
    assert "def made(items: Iterable[Any]) -> list[Any]:" in source
    assert "run = pipeline.as_function(single_in=False, single_out=False)" in source
    assert "#   single_in=True   it takes one item" in source
    assert "#   single_out=True  it returns the one item emitted" in source
    assert result == [{"t": "p"}, {"t": "q"}]


def test_the_function_can_take_and_return_one_item():
    one = '| toDict[field_list="_:t"]'
    source, result = run_function(one, "p", single_in=True, single_out=True)
    assert "def made(item: Any) -> Any:" in source
    assert "as_function(single_in=True, single_out=True)" in source
    assert "Iterable" not in source
    assert result == {"t": "p"}

    source, result = run_function(one, "p", single_in=True)
    assert "def made(item: Any) -> list[Any]:" in source
    assert result == [{"t": "p"}]

    # nothing is emitted for one item out: as_function says so
    source = ex.export(ex.FUNCTION, workflow_from_script(FED), "made", single_out=True)
    namespace = {}
    exec(compile(source, "exported.py", "exec"), namespace)
    with pytest.raises(ValueError, match="Expected 1 result"):
        namespace["made"](["p", "q", "r"])


def test_a_workflow_with_a_source_takes_nothing_whatever_is_asked():
    source, result = run_function(LINEAR, single_in=True, single_out=False)
    assert "def made() -> list[Any]:" in source
    assert "run = pipeline.as_function(single_out=False)" in source
    assert "single_in does not apply" in source
    assert result == [{"t": "a"}, {"t": "b"}]
    # a source on its own has no as_function: its script is compiled
    source, result = run_function('INPUT FROM echo[data="a,b"]')
    assert "a source on its own has no as_function" in source
    assert result == ["a", "b"]
    alone = ex.export(ex.PYTHON, workflow_from_script('INPUT FROM echo[data="a"]'))
    assert "compile" not in alone


@pytest.mark.parametrize(
    ("script", "reason"),
    [(VARIABLES, "several pipelines"), (LOOPED, "has a loop")],
)
def test_what_the_pipe_api_cannot_say_is_compiled_from_the_script(script, reason):
    workflow = workflow_from_script(script)
    source = ex.export(ex.FUNCTION, workflow, "made")
    assert reason in source
    assert "pipeline = compile_(SCRIPT)" in source
    namespace = {}
    exec(compile(source, "exported.py", "exec"), namespace)
    assert namespace["SCRIPT"].strip() == ex.workflow_script(workflow).text
    if script is VARIABLES:
        assert namespace["made"](["p", "q", "r"]) == [{"t": "p"}, {"t": "q"}]
    else:
        assert namespace["made"]() == [{"t": {"t": "a"}}]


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
    source = ex.export(ex.FUNCTION, workflow, "made")
    assert "firstN(n=config['how_many'])" in source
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
    assert service["image"] == ex.IMAGE
    assert service["command"] == [
        "chatterlang_script",
        "--script",
        ex.workflow_script(workflow_from_script(LINEAR)).text,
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
    assert pane.text.toPlainText() == ex.EMPTY
    composer.import_script(LINEAR, replace=True)
    assert pane.text.toPlainText() == composer.script() + "\n"

    assert pane.single_out.isHidden()
    pane.kind.setCurrentText(ex.FUNCTION)
    assert "def workflow() -> list[Any]:" in pane.text.toPlainText()
    assert not pane.single_out.isHidden()
    assert not pane.single_in.isEnabled()
    pane.single_out.setChecked(True)
    assert "def workflow() -> Any:" in pane.text.toPlainText()
    assert "as_function(single_out=True)" in pane.text.toPlainText()
    pane.single_out.setChecked(False)
    window.save_to(tmp_path / "Find things.tpflow")
    pane.refresh()
    assert "def find_things() -> list[Any]:" in pane.text.toPlainText()
    pane.name.setText("chosen")
    assert "def chosen() -> list[Any]:" in pane.text.toPlainText()

    composer.add_step("print", after=composer.steps()[-1]["id"])
    assert "| Print()" in pane.text.toPlainText()
    pane.save_to(tmp_path / "out.py")
    assert (tmp_path / "out.py").read_text() == pane.text.toPlainText()
    pane.copy()
    assert QApplication.clipboard().text() == pane.text.toPlainText()
