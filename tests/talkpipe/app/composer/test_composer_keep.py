"""Keeping steps as a step of the user's own, and reading them back."""

import pytest

from talkpipe import compile
from talkpipe.app.composer import components
from talkpipe.app.composer.importer import workflow_from_script
from talkpipe.app.composer.keep import (
    CannotKeep,
    Checked,
    fingerprint,
    python_name,
    read_step,
    settings_offered,
    steps_to_keep,
    uses_of,
    whole_line,
    write_step,
)
from talkpipe.app.composer.script import workflow_script

SCRIPT = """INPUT FROM readTable[path="t.csv"]
| keepWhere[column="y", compare=">", value=1000]
| summarizeBy[by="heat", value="y", stats="count,mean"]
| print"""
ROWS = [{"heat": "A", "y": 872}, {"heat": "B", "y": 1105}, {"heat": "B", "y": 1001}]


@pytest.fixture
def line():
    workflow = workflow_from_script(SCRIPT)
    return steps_to_keep(workflow, whole_line(workflow))


@pytest.fixture
def loaded(tmp_path):
    """Loads a step's file, and takes everything back afterwards."""

    def load(text, name):
        path = tmp_path / f"{name}.py"
        path.write_text(text)
        assert components.load_modules([str(path)]) == []
        return path

    yield load
    components.load_modules([])


def kept(line, **more):
    limit = settings_offered(line)[2]
    limit.name, limit.about = "limit", 'The least "yield", in MPa'
    return write_step("strong", "Strong ones, by heat.", line, [limit], **more)


def test_the_source_and_the_print_are_not_part_of_it(line):
    assert [n.name for n in line] == ["keepWhere", "summarizeBy"]


def test_a_kept_step_works_in_a_script_with_its_own_setting(line, loaded):
    loaded(kept(line), "strong")
    assert list(compile("| strong")(list(ROWS))) == [
        {"heat": "B", "count": 2, "mean": 1053.0, "blanks": 0}
    ]
    (row,) = compile("| strong[limit=1100]")(list(ROWS))
    assert row["count"] == 1
    found = components.find_component("strong", "segment")
    assert found.summary == "Strong ones, by heat."
    assert found.param("limit").description == 'The least "yield", in MPa'


def test_the_file_is_the_drawing(line):
    text = kept(line, examples=ROWS[:1])
    step = read_step(text)
    assert step.not_drawn == ""
    assert (step.name, step.about) == ("strong", "Strong ones, by heat.")
    assert step.examples == ROWS[:1]
    (limit,) = step.settings
    assert (limit.name, limit.param, limit.value) == ("limit", "value", 1000)
    drawn = steps_to_keep(step.workflow, step.workflow.nodes)
    assert workflow_script(step.workflow).text.replace("\n", " ") == (
        '| keepWhere[column="y", compare=">", value=1000] '
        '| summarizeBy[by="heat", value="y", stats="count,mean"]'
    )
    assert write_step("strong", step.about, drawn, step.settings, ROWS[:1]) == text


def test_a_check_is_of_one_version_of_the_step(line):
    checked = Checked(29, 40, 10, "tickets.csv", "2026-12-22", "llama3.2")
    text = kept(line, checked=checked)
    step = read_step(text)
    assert not step.changed
    assert step.checked.text == (
        "29 of 40 right on tickets.csv (plain guessing 10), llama3.2, 2026-12-22"
    )
    assert read_step(text.replace("= 1000", "= 900")).changed
    assert read_step(text.replace('compare=">"', 'compare=">="')).changed
    # what it does is the same: its documentation and layout do not count
    same = text.replace("Strong ones, by heat.", "Other words.").replace("\n\n\n", "\n")
    assert not read_step(same).changed
    assert fingerprint(same) == fingerprint(text)


def test_a_step_changed_in_code_still_works_and_says_it_has_no_drawing(line, loaded):
    text = kept(line).replace(
        "    yield from steps(items)", "    for r in steps(items):\n        yield r"
    )
    assert "more than pass rows" in read_step(text).not_drawn
    loaded(text, "strong")
    assert len(list(compile("| strong")(list(ROWS)))) == 1


@pytest.mark.parametrize(
    ("old", "new", "why"),
    [
        ('by="heat"', 'by="he" + "at"', "worked out in code"),
        ("= 1000", "= 10 * 100", "is worked out"),
        ("| summarizeBy(", "| (lambda **k: k)(", "has no box"),
        ("def strong(", "def strong(((", "is not Python"),
        ('@register_segment("strong")', "", "does not define a step"),
    ],
)
def test_what_cannot_be_drawn_says_why(line, old, new, why):
    text = kept(line)
    assert old in text
    assert why in read_step(text.replace(old, new)).not_drawn


def test_a_kept_step_inside_another_is_imported_from_its_file(line, loaded, tmp_path):
    loaded(kept(line), "strong")
    workflow = workflow_from_script('| strong[limit=990] | sortBy[column="mean"]')
    text = write_step("ranked", "", steps_to_keep(workflow, workflow.nodes))
    assert "import strong" in text
    assert "keepWhere" not in text
    assert [n.name for n in read_step(text, tmp_path).workflow.nodes.values()] == [
        "strong",
        "sortBy",
    ]
    with pytest.raises(CannotKeep):  # it cannot be made of itself
        write_step("strong", "", steps_to_keep(workflow, workflow.nodes))


def test_what_was_written_by_hand_survives_a_save(line):
    text = kept(line, examples=ROWS)
    text = text.replace(
        "@register_segment",
        "# mine: do not lose\n\n\ndef helper():\n    return 1\n\n\n@register_segment",
        1,
    )
    step = read_step(text)
    next(iter(step.workflow.nodes.values())).params["value"] = 500
    limit = step.settings[0]
    limit.value = 500
    again = write_step(
        "strong", step.about, list(step.workflow.nodes.values()), [limit], into=text
    )
    assert "# mine: do not lose" in again
    assert "def helper():" in again
    assert "= 500," in again
    assert read_step(again).examples == ROWS


def test_two_steps_may_share_one_setting_when_it_is_the_same_for_both():
    workflow = workflow_from_script("| firstN[n=2] | firstN[n=2]")
    line = steps_to_keep(workflow, workflow.nodes)
    settings = settings_offered(line)
    for setting in settings:
        setting.name = "many"
    text = write_step("few", "", line, settings)
    assert text.count("many: Annotated[int") == 1
    assert len(read_step(text).settings) == 2  # one for each step it goes to
    settings[1].value = 3
    with pytest.raises(CannotKeep, match="Two settings are called many"):
        write_step("few", "", line, settings)


def test_what_cannot_be_kept_is_refused_with_a_reason():
    workflow = workflow_from_script(SCRIPT)
    source, first, _, last = workflow.nodes
    with pytest.raises(CannotKeep, match="at least one step"):
        steps_to_keep(workflow, [source])
    with pytest.raises(CannotKeep, match="none left out"):
        steps_to_keep(workflow, [first, last])
    forked = workflow_from_script("| fork(firstN, firstN)")
    with pytest.raises(CannotKeep, match="fork"):
        steps_to_keep(forked, forked.nodes)
    variable = workflow_from_script("| firstN | @x")
    with pytest.raises(CannotKeep, match="variable"):
        steps_to_keep(variable, variable.nodes)
    asks = workflow_from_script("| firstN[n=$many]")
    with pytest.raises(CannotKeep, match="configuration"):
        write_step("x", "", steps_to_keep(asks, asks.nodes))


def test_settings_of_the_same_name_are_told_apart():
    workflow = workflow_from_script("| firstN[n=1] | firstN[n=2]")
    line = steps_to_keep(workflow, workflow.nodes)
    assert [s.name for s in settings_offered(line)] == ["n", "firstn_n"]


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("Strong specimens!", "strong_specimens"),
        ("2nd pass", "step_2nd_pass"),
        ("class", "step_class"),
        (" ?? ", ""),
    ],
)
def test_python_name(text, name):
    assert python_name(text) == name


def test_which_files_use_a_step(tmp_path):
    uses, other = tmp_path / "a.tpflow", tmp_path / "b.tpflow"
    uses.write_text('{"nodes": [{"name": "strong"}]}')
    other.write_text("not json")
    assert uses_of("strong", [uses, other, tmp_path / "gone", uses]) == [uses]
