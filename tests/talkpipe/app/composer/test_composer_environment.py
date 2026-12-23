"""The talkpipe configuration page of the Settings window."""

import os
import stat

import pytest
from PySide6.QtWidgets import QApplication

from talkpipe.app.composer.ui import environment as env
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
    with pytest.raises(ValueError, match="cannot be the name of a setting"):
        env.save_to_file("my flag", "x", path)
    assert not path.read_text().count("my flag")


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


def test_the_page_lists_and_changes_settings(app, tmp_path, monkeypatch):
    monkeypatch.delenv("TALKPIPE_MY_TEXT", raising=False)
    path = tmp_path / "talkpipe.toml"
    path.write_text('email_password = "hunter2"\n')
    assert find(env.EnvironmentPage(path=path), "my_text") == (None, None)
    said = []
    pane = env.EnvironmentPage(["my_text"], path, said.append)
    group, item = find(pane, "my_text")
    assert (group, item.text(1)) == (env.USED, "not set")

    pane.tree.setCurrentItem(item)
    assert pane.key.text() == "my_text"
    assert "TALKPIPE_MY_TEXT" in pane.about.text()
    assert not pane.unset_button.isEnabled()
    pane.value.setEditText("from the file")
    pane.save_to_file()
    assert 'my_text = "from the file"' in path.read_text()
    assert said == [f"Saved my_text to {path}."]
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


def test_the_page_never_shows_a_secret_and_explains_a_bad_value(app, tmp_path):
    path = tmp_path / "talkpipe.toml"
    path.write_text('email_password = "hunter2"\n')
    pane = env.EnvironmentPage(path=path)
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


def test_settings_opens_on_the_configuration_with_the_workflows_keys(
    window, tmp_path, monkeypatch
):
    monkeypatch.setattr(env, "CONFIG_PATH", str(tmp_path / "talkpipe.toml"))
    monkeypatch.delenv("TALKPIPE_MY_TEXT", raising=False)
    window.composer.import_script("INPUT FROM echo[data=$my_text] | print", True)
    window.settings_dialog()
    dialog = window._settings_dialog
    try:
        assert [dialog.pages.tabText(i) for i in range(dialog.pages.count())] == [
            "TalkPipe configuration",
            "Extra modules",
            "Composer",
        ]
        assert dialog.pages.currentIndex() == 0
        group, item = find(dialog.environment, "my_text")
        assert (group, item.text(1)) == (env.USED, "not set")
        dialog.environment.tree.setCurrentItem(item)
        dialog.environment.value.setEditText("now")
        dialog.environment.set_for_session()
        assert os.environ["TALKPIPE_MY_TEXT"] == "now"
        assert "TALKPIPE_MY_TEXT is set" in window.statusBar().currentMessage()
    finally:
        dialog.reject()
        monkeypatch.delenv("TALKPIPE_MY_TEXT", raising=False)
