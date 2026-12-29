"""Taking an analysis out: the code runs on its own, outside the composer."""

import csv
import json
import subprocess
import sys

import pytest

from talkpipe.app.composer import components, use
from talkpipe.app.composer.importer import workflow_from_script
from talkpipe.app.composer.keep import write_step

FILE = "heat,y\nA,872\nB,1105\nB,\nB,998\n"


@pytest.fixture
def table(tmp_path):
    path = tmp_path / "t.csv"
    path.write_text(FILE)
    return path


def analysis(script, name="strong_mean", **more):
    workflow = workflow_from_script(script)
    line = [p.node for p in use.parts_of(workflow) if p.taken]
    return use.Analysis(name, more.pop("about", ""), line, **more)


def mean_of(table):
    return (
        f'INPUT FROM readTable[path="{table}"] '
        '| keepWhere[field="y", compare=">", value=900] '
        '| summarizeBy[by="heat", value="y", stats="count,mean"] | print'
    )


def test_what_only_shows_or_checks_is_left_out(table):
    script = mean_of(table) + ' | compareAnswers[known="a", check="b"]'
    parts = use.parts_of(workflow_from_script(script))
    assert [p.taken for p in parts] == [True, True, True, False, False]
    assert "only shows" in parts[3].why


def test_the_function_works_on_a_file_rows_or_a_command(table, tmp_path):
    made = analysis(mean_of(table), about='Mean of the "strong" ones.')
    made.settings = [s for s in use.settings_for(made.line) if s.name == "value"]
    made.settings[0].about = "The least yield"
    folder = tmp_path / "out"
    code = use.write_folder(made, folder, "1.5")
    text = code.read_text()
    assert str(tmp_path) not in text  # nothing of this computer in it
    assert "composer" not in text
    told = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "from strong_mean import strong_mean as f; import json;"
                f"print(json.dumps([f({str(table)!r}), f([{{'heat': 'A', 'y': 950}}]),"
                f" f({str(table)!r}, value=1000)]))"
            ),
        ],
        cwd=folder,
        capture_output=True,
        text=True,
        check=True,
    )
    whole, rows, higher = json.loads(told.stdout.splitlines()[-1])
    assert whole == [{"heat": "B", "count": 2, "mean y": 1051.5, "blanks": 0}]
    assert rows[0]["mean y"] == 950
    assert higher[0]["count"] == 1

    out = folder / "result.csv"
    command = [sys.executable, str(code), str(table), "--value", "1000", "-o", out]
    subprocess.run(command, check=True, capture_output=True)
    with open(out, newline="") as f:
        assert next(csv.DictReader(f))["mean y"] == "1105.0"


def test_the_folder_has_a_page_and_something_to_double_click(table, tmp_path):
    made = analysis(mean_of(table), about="Mean yield.")
    use.write_folder(made, tmp_path / "out", "1.5")
    page = (tmp_path / "out" / "README.md").read_text()
    assert (
        '2. Keep items where…: `keepWhere[field="y", compare=">", value=900]`' in page
    )
    assert str(tmp_path) not in page
    names = {p.name for p in (tmp_path / "out").iterdir()}
    assert {"Strong mean.bat", "Strong mean.command", "Strong mean.sh"} <= names
    start = tmp_path / "out" / "Strong mean.sh"
    assert sys.executable not in start.read_text()
    assert start.stat().st_mode & 0o100
    use.write_folder(made, tmp_path / "mine", "1.5", mine=True)
    assert sys.executable in (tmp_path / "mine" / "Strong mean.sh").read_text()


def test_a_step_of_your_own_goes_with_it(table, tmp_path):
    inner = workflow_from_script("| firstN[n=1]")
    own = tmp_path / "just_one.py"
    own.write_text(write_step("just_one", "One.", list(inner.nodes.values())))
    components.load_modules([str(own)])
    try:
        made = analysis(f'INPUT FROM readTable[path="{table}"] | just_one')
        code = use.write_folder(made, tmp_path / "out", "1.5")
    finally:
        components.load_modules([])
    assert f"from {made.name}_steps.just_one import just_one" in code.read_text()
    told = subprocess.run(
        [sys.executable, code.name, str(table)],
        cwd=code.parent,
        capture_output=True,
        text=True,
        check=True,
    )
    assert told.stdout.split() == ["heat,y", "A,872"]
    # also from inside a package, and beside another version of the same step
    (tmp_path / "__init__.py").write_text("")
    told = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                f"from {tmp_path.name}.out.{made.name} import {made.name} as f\n"
                f"print(len(f({str(table)!r})))"
            ),
        ],
        cwd=tmp_path.parent,
        capture_output=True,
        text=True,
        check=True,
    )
    assert told.stdout.split() == ["1"]


def test_the_folder_can_be_copied_into_a_program(table, tmp_path):
    made = analysis(mean_of(table))
    use.write_folder(made, tmp_path / made.name, "1.5")
    for where in (tmp_path, tmp_path / made.name):  # beside it, and inside it
        told = subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    f"from {made.name} import {made.name}\n"
                    f"print(len({made.name}({str(table)!r})))"
                ),
            ],
            cwd=where,
            capture_output=True,
            text=True,
            check=True,
        )
        assert int(told.stdout) > 0


def test_an_analysis_of_a_folder_asks_for_one(tmp_path):
    (tmp_path / "a.txt").write_text("one")
    made = analysis(f'INPUT FROM readDocuments[path="{tmp_path}"]')
    code = use.write_folder(made, tmp_path / "out", "1.5")
    assert "folder=True" in code.read_text()
    page = (tmp_path / "out" / "README.md").read_text()
    assert "choose your folder" in page
    assert "your_file" not in page


def test_what_was_changed_in_the_folder_is_noticed(table, tmp_path):
    made = analysis(f'INPUT FROM readTable[path="{table}"]')
    code = use.write_folder(made, tmp_path / "out", "1.5")
    assert use.changed_since(code.parent) == []
    code.write_text(code.read_text() + "# mine\n")
    assert use.changed_since(code.parent) == [code.name]
    (code.parent / "README.md").write_text("# Mine\n")
    assert use.changed_since(code.parent) == ["README.md", code.name]


def test_a_workflow_that_starts_with_text_takes_one_text_or_several(tmp_path):
    made = analysis('| toDict[field_list="_:t"]', name="as_row")
    code = use.write_folder(made, tmp_path, "1.5")
    space: dict = {}
    exec(code.read_text(), space)
    assert space["as_row"]("a") == [{"t": "a"}]
    assert len(space["as_row"](["a", "b"])) == 2
    told = subprocess.run(
        [sys.executable, str(code)], input="x\n", capture_output=True, text=True
    )
    assert told.stdout.strip() == "{'t': 'x'}"


def test_a_workflow_that_gets_its_own_data_takes_none(tmp_path):
    made = analysis("INPUT FROM range[lower=0, upper=3]", name="three")
    code = use.write_folder(made, tmp_path, "1.5")
    space: dict = {}
    exec(code.read_text(), space)
    assert space["three"]() == [0, 1, 2]


def test_what_cannot_be_taken_says_why():
    with pytest.raises(use.CannotUse, match="nothing to use"):
        use.parts_of(workflow_from_script("| print").__class__())
    with pytest.raises(use.CannotUse, match="fork"):
        use.parts_of(workflow_from_script("| fork(firstN, firstN)"))
    with pytest.raises(use.CannotUse, match="configuration"):
        use.analysis_code(analysis("| firstN[n=$many]"))


def test_the_model_of_this_computers_settings_is_written_down(monkeypatch):
    monkeypatch.setattr(
        use,
        "get_config",
        lambda: {"default_model_name": "m", "default_model_source": "s"},
    )
    line = list(
        workflow_from_script('| classify[field="t", labels="a,b"]').nodes.values()
    )
    (node,) = use.with_models(line, [line[0].id])
    assert (node.params["model"], node.params["source"]) == ("m", "s")
    assert "model" not in line[0].params
    assert use.Analysis("x", "", [node]).models == ["m (s)"]
    # a step that calls its model something else is given it under that name
    named = {line[0].id: {"model": "chat_model", "source": "chat_source"}}
    (node,) = use.with_models(line, named)
    assert (node.params["chat_model"], node.params["chat_source"]) == ("m", "s")
    assert "model" not in node.params


def test_comparing_the_copy_with_the_composer():
    mine = [{"a": 1}, {"a": 2}]
    assert use.compared(mine, list(mine), False) == (
        True,
        "It gave the same 2 items as here.",
    )
    assert not use.compared(mine, mine[:1], False)[0]
    assert not use.compared(mine, [{"a": 1}, {"a": 3}], False)[0]
    fine, said = use.compared(mine, [{"a": 1}, {"a": 3}], True)
    assert fine
    assert said.startswith("1 of 2 items agree")


@pytest.mark.skipif(sys.platform == "win32", reason="a shell script")
def test_the_launcher_finds_talkpipe_or_says_it_is_not_there(tmp_path):
    use.write_launchers("means", tmp_path)
    (tmp_path / "means.py").write_text("print('window')")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "python3").write_text("#!/bin/sh\nexit 1\n")
    (bin_ / "python3").chmod(0o755)

    def start():
        return subprocess.run(
            ["/bin/sh", str(tmp_path / "Means.sh")],
            env={"PATH": f"{bin_}:/usr/bin:/bin", "HOME": str(tmp_path)},
            input="\n",
            capture_output=True,
            text=True,
            check=False,
        )

    assert "talkpipe is not installed on this computer" in start().stdout
    (bin_ / "chatterlang_composer").write_text(f"#!{sys.executable}\n")
    (bin_ / "chatterlang_composer").chmod(0o755)
    assert start().stdout == "window\n"


def test_an_export_that_gets_its_data_itself_refuses_a_file(tmp_path):
    line = workflow_from_script('INPUT FROM echo[data="a,b"] | firstN[n=1]').chains()
    analysis = use.Analysis("letters", "", line[0])
    file = use.write_folder(analysis, tmp_path / "letters", "1")

    def run(*given):
        return subprocess.run(
            [sys.executable, str(file), *given],
            capture_output=True,
            text=True,
            check=False,
        )

    assert run().stdout.split() == ["result", "a"]
    other = run("other.csv")
    assert other.returncode != 0
    assert "unrecognized arguments: other.csv" in other.stderr
    assert "items = letters()" in (file.parent / "README.md").read_text()


def test_an_export_cannot_have_the_name_of_what_it_calls():
    line = workflow_from_script('INPUT FROM echo[data="a,b"] | firstN[n=1]').chains()
    with pytest.raises(use.CannotUse, match="Give it another name"):
        use.analysis_code(use.Analysis("firstN", "", line[0]))


def test_parameters_of_an_export_written_before(tmp_path):
    file = tmp_path / "x.py"
    file.write_text("def x(data, limit=3):\n    pass\n")
    assert use.parameters_in(file, "x") == ["limit"]
    assert use.parameters_in(tmp_path / "none.py", "x") == []


def test_a_second_table_goes_with_the_export(tmp_path, monkeypatch):
    here, folder = tmp_path / "here", tmp_path / "out"
    here.mkdir()
    (here / "heat.csv").write_text("b,t\n7,T6\n")
    data = tmp_path / "data.csv"
    data.write_text("b,y\n7,1\n")
    monkeypatch.chdir(here)
    line = workflow_from_script(
        f'INPUT FROM readTable[path="{data}"] | lookUp[field="b", path="heat.csv"]'
    ).chains()[0]
    setting = next(
        s
        for s in use.settings_for(line, {})
        if (s.step, s.param) == (line[1].id, "path")
    )
    analysis = use.Analysis("treated", "", line, [setting], str(data))
    file = use.write_folder(analysis, folder, "1")
    done = subprocess.run(
        [sys.executable, str(file), str(data), str(data), "--as-one-table"],
        capture_output=True,
        text=True,
        check=True,
        cwd=tmp_path,
    )
    assert done.stdout.split() == ["file,b,y,t"] + ["data.csv,7,1,T6"] * 2
    assert "It also reads heat.csv" in (folder / "README.md").read_text()
