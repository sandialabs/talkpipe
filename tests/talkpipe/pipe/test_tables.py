"""Steps for tables: a result that looks right is right, or the run stops."""

import io
import subprocess
import sys

import pytest

from talkpipe import compile
from talkpipe.app.items_app import items_command, write_rows
from talkpipe.pipe import tables
from talkpipe.pipe.read_table import (
    guess_header_row,
    header_name,
    pattern_of,
    read_table,
    readTable,
    units_under,
)
from talkpipe.pipe.tables import (
    answers_agree,
    as_rows,
    asNumbers,
    compareAnswers,
    dropRepeats,
    keepWhere,
    sameSpelling,
    sortBy,
    summarizeBy,
)
from talkpipe.pipe.values import to_number

TENSILE = """Instron 5985
Method: ASTM E8
Operator: JK

Specimen,Heat treatment,Yield MPa
T1,annealed,872
T2,annealed,880
T3,STA,1105
T4,STA,
T5,STA,998
"""


@pytest.fixture
def tensile(tmp_path):
    path = tmp_path / "tensile.csv"
    path.write_text(TENSILE)
    return path


def rows_of(tensile):
    return list(readTable(path=str(tensile), header_row=5)())


def test_a_column_of_numbers_is_read_as_numbers_and_a_blank_as_none(tensile):
    assert [r["Yield MPa"] for r in rows_of(tensile)] == [872, 880, 1105, None, 998]


def test_the_header_row_is_found_under_the_instruments_own_lines(tensile):
    assert guess_header_row(tensile) == 5


def test_the_header_row_of_a_plain_table_is_the_first(tmp_path):
    path = tmp_path / "t.csv"
    path.write_text("a,b\nx,1\ny,2\n")
    assert guess_header_row(path) == 1


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("872", 872),
        (" -1.5e3 ", -1500.0),
        ("0.5", 0.5),
        ("0", 0),
        ("007", None),
        ("1,250", None),
        ("872 MPa", None),
        ("nan", None),
        (True, None),
        (None, None),
        (3, 3),
    ],
)
def test_to_number(text, number):
    assert to_number(text) == number


def test_one_entry_with_a_unit_leaves_the_whole_column_as_text(tmp_path):
    path = tmp_path / "t.csv"
    path.write_text("id,mpa\n007,872\n008,880 MPa\n")
    assert read_table(path) == [
        {"id": "007", "mpa": "872"},
        {"id": "008", "mpa": "880 MPa"},
    ]


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("semi.csv", "a;b\nx, y;1\n"),
        ("tab.tsv", "a\tb\nx, y\t1\n"),
        ("rows.jsonl", '{"a": "x, y", "b": 1}\n\n'),
        ("rows.json", '[{"a": "x, y", "b": 1}]'),
    ],
)
def test_the_kinds_of_file_read(tmp_path, name, text):
    path = tmp_path / name
    path.write_text(text)
    assert read_table(path) == [{"a": "x, y", "b": 1}]


def test_a_file_written_by_a_windows_program_is_read(tmp_path):
    path = tmp_path / "t.csv"
    path.write_bytes("T °C,a\n20,x\n".encode("cp1252"))
    assert read_table(path) == [{"T °C": 20, "a": "x"}]


def test_columns_without_a_name_or_with_the_same_one_are_told_apart(tmp_path):
    path = tmp_path / "t.csv"
    path.write_text("a,,a\n1,2,3,4\n")
    assert list(read_table(path)[0]) == ["a", "column 2", "a (2)", "column 4"]


def test_what_cannot_be_read_says_why(tmp_path, tensile):
    with pytest.raises(FileNotFoundError, match="no file"):
        read_table(tmp_path / "none.csv")
    with pytest.raises(ValueError, match="cannot hold the column names"):
        read_table(tensile, header_row=99)
    with pytest.raises(ValueError, match="from 1"):
        read_table(tensile, header_row=0)


def test_excel(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    book = openpyxl.Workbook()
    for line in (["heat", "mpa"], ["A", 872], ["B", None]):
        book.active.append(line)
    path = tmp_path / "t.xlsx"
    book.save(path)
    assert read_table(path) == [
        {"heat": "A", "mpa": 872},
        {"heat": "B", "mpa": None},
    ]
    with pytest.raises(ValueError, match="no sheet 'x'"):
        read_table(path, sheet="x")


def test_excel_without_openpyxl_says_what_to_do(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "openpyxl", None)
    path = tmp_path / "t.xlsx"
    path.write_bytes(b"")
    with pytest.raises(ImportError, match="save the sheet as CSV"):
        read_table(path)


# -- keeping rows


def kept(rows, **how):
    return [r["y"] for r in keepWhere(field="y", **how)(rows)]


def test_numbers_are_compared_as_numbers_even_when_the_value_is_typed(tensile):
    keep = keepWhere(field="Yield MPa", compare=">", value="1000")
    assert [r["Specimen"] for r in keep(rows_of(tensile))] == ["T3"]


def test_text_is_never_ordered_against_a_number():
    with pytest.raises(ValueError, match="asNumbers") as told:
        kept([{"y": "872"}], compare=">", value=1000)
    assert "'872' comes after '1000'" in str(told.value)
    with pytest.raises(ValueError, match="set skip"):
        kept([{"y": "MPa"}], compare=">", value=1000)
    with pytest.raises(ValueError, match="holds numbers"):
        kept([{"y": 872}], compare=">", value="high")


@pytest.mark.parametrize(
    ("compare", "value", "expected"),
    [
        ("is", "sta", ["STA", " sta"]),
        ("=", "STA", ["STA", " sta"]),
        ("is not", "STA", ["annealed", None]),
        ("contains", "NEAL", ["annealed"]),
        ("does not contain", "neal", ["STA", " sta", None]),
        ("is blank", None, [None]),
        ("is not blank", None, ["STA", " sta", "annealed"]),
        (">", "STA", ["annealed"]),
    ],
)
def test_comparisons_of_text(compare, value, expected):
    rows = [{"y": v} for v in ("STA", " sta", "annealed", None)]
    if compare == ">":
        rows = [r for r in rows if r["y"] != " sta"]
    assert kept(rows, compare=compare, value=value) == expected


def test_dates_written_year_first_compare_as_dates():
    rows = [{"y": "2025-12-31"}, {"y": "2026-01-02"}]
    assert kept(rows, compare=">=", value="2026-01-01") == ["2026-01-02"]


def test_blanks_left_out_of_a_comparison_are_counted(caplog):
    assert kept([{"y": None}, {"y": 2}], compare=">", value=1) == [2]
    assert "1 item with no 'y' left out" in caplog.text


def test_a_column_that_is_not_there_names_the_ones_that_are():
    with pytest.raises(ValueError, match=r"no field 'z'.*fields are: y"):
        list(keepWhere(field="z", value=1)([{"y": 1}]))


def test_what_cannot_be_compared_is_refused():
    with pytest.raises(ValueError, match="can be one of"):
        kept([{"y": 1}], compare="near", value=1)
    with pytest.raises(ValueError, match="needs a value"):
        kept([{"y": 1}], compare=">")


# -- numbers, order, summaries


def test_as_numbers_stops_at_what_is_not_one_or_leaves_it_empty(caplog):
    rows = [{"y": "872"}, {"y": ""}, {"y": "n/a"}]
    with pytest.raises(ValueError, match="'n/a', which is not a number"):
        list(asNumbers(fields="y")([dict(r) for r in rows]))
    out = list(asNumbers(fields="y", otherwise="blank")(rows))
    assert [r["y"] for r in out] == [872, None, None]
    assert "'y': 1 not a number and left empty: 'n/a'" in caplog.text


def test_sorting_puts_blanks_last_either_way():
    rows = [{"y": v} for v in (2, None, 10, 1)]
    assert [r["y"] for r in sortBy(field="y")(rows)] == [1, 2, 10, None]
    down = sortBy(field="y", descending=True)(rows)
    assert [r["y"] for r in down] == [10, 2, 1, None]
    with pytest.raises(ValueError, match="not a number"):
        list(sortBy(field="y")([{"y": 1}, {"y": "x"}]))


def test_an_average_leaves_blanks_out_and_says_how_many(tensile):
    summed = summarizeBy(by="Heat treatment", value="Yield MPa", stats="count,mean")
    assert list(summed(rows_of(tensile))) == [
        {
            "Heat treatment": "annealed",
            "count": 2,
            "mean Yield MPa": 876.0,
            "blanks": 0,
        },
        {"Heat treatment": "STA", "count": 2, "mean Yield MPa": 1051.5, "blanks": 1},
    ]


def test_every_statistic():
    rows = [{"y": n} for n in range(1, 21)]
    (found,) = summarizeBy(value="y", stats="count,sum,mean,median,min,max,sd,p95")(
        rows
    )
    assert round(found.pop("sd y"), 3) == 5.916
    assert found == {
        "count": 20,
        "sum y": 210,
        "mean y": 10.5,
        "median y": 10.5,
        "min y": 1,
        "max y": 20,
        "p95 y": 19,
        "blanks": 0,
    }


def test_nothing_to_average_is_no_average():
    (found,) = summarizeBy(value="y", stats="count,mean,sd")([{"y": None}])
    assert found == {"count": 0, "mean y": None, "sd y": None, "blanks": 1}


def test_counting_rows_of_each_group():
    rows = [{"a": 1, "b": "x"}, {"a": 1, "b": "x"}, {"a": 2, "b": "x"}]
    assert list(summarizeBy(by="a,b")(rows)) == [
        {"a": 1, "b": "x", "count": 2},
        {"a": 2, "b": "x", "count": 1},
    ]


def test_text_is_not_averaged_and_an_unknown_statistic_is_named():
    with pytest.raises(ValueError, match="calculated with"):
        list(summarizeBy(value="y")([{"y": "872"}]))
    with pytest.raises(ValueError, match="'avg'"):
        list(summarizeBy(value="y", stats="avg")([{"y": 1}]))


# -- known answers


def test_answers_are_compared_with_what_plain_guessing_gets():
    rows = [
        {"label": "bug", "model": "Bug", "rule": "bug"},
        {"label": "bug", "model": None, "rule": "bug"},
        {"label": "billing", "model": "billing", "rule": "bug"},
        {"label": None, "model": "bug", "rule": "bug"},
    ]
    out = list(compareAnswers(known="label", check="model,rule")(rows))
    assert [(r["checked"], r["right"], r["of"]) for r in out] == [
        ("model", 2, 3),
        ("rule", 2, 3),
        ("always 'bug'", 2, 3),
    ]
    assert out[0]["percent"] == 66.7
    assert out[0]["left_out"] == sum(r["label"] in (None, "") for r in rows)
    assert list(compareAnswers(known="a", check="b")([{"a": None, "b": 1}])) == []


def test_answers_agree():
    assert answers_agree("12", 12.0)
    assert answers_agree(" Yes ", "yes")
    assert not answers_agree(None, None)


# -- outside a workflow


def test_as_rows_takes_a_file_rows_or_a_dataframe(tensile):
    pandas = pytest.importorskip("pandas")
    assert len(list(as_rows(tensile, header_row=5))) == 5
    own = {"y": 1}
    (copy,) = as_rows([own])
    copy["z"] = 2
    assert own == {"y": 1}
    assert list(as_rows({"y": 1})) == [{"y": 1}]
    frame = pandas.DataFrame({"y": [1.0, None]})
    assert list(as_rows(frame)) == [{"y": 1.0}, {"y": None}]


def test_in_chatterlang(tensile):
    script = (
        f'INPUT FROM readTable[path="{tensile}", header_row=5] '
        '| keepWhere[field="Yield MPa", compare=">=", value=998] '
        '| sortBy[field="Yield MPa"]'
    )
    assert [r["Specimen"] for r in compile(script)()] == ["T5", "T3"]


def above(data, limit: float = 1000, header_row: int = 1):
    """Rows above a limit."""
    yield from keepWhere(field="Yield MPa", compare=">", value=limit)(
        as_rows(data, header_row)
    )


def test_a_function_of_a_table_as_a_command(tensile, tmp_path, monkeypatch, capsys):
    out = tmp_path / "out.csv"
    command = ["above.py", str(tensile), "--header-row", "5", "--limit", "990"]
    monkeypatch.setattr(sys, "argv", [*command, "-o", str(out)])
    items_command(above)
    assert out.read_text().splitlines()[1:] == ["T3,STA,1105", "T5,STA,998"]
    assert "2 items written" in capsys.readouterr().out

    monkeypatch.setattr(sys, "argv", ["above.py", str(tensile)])
    with pytest.raises(SystemExit) as stopped:
        items_command(above)
    assert stopped.value.code == 1
    assert "Stopped: There is no field 'Yield MPa'" in capsys.readouterr().err


def test_a_result_that_is_no_row_is_one_column():
    out = io.StringIO()
    write_rows(["a", {"b": 1}], out)
    assert out.getvalue().splitlines() == ["result,b", "a,", ",1"]


def test_a_number_with_a_comma_is_never_emptied():
    rows = [{"y": "1,012"}]
    with pytest.raises(ValueError, match="Set comma to thousands"):
        list(asNumbers(fields="y", otherwise="blank")(rows))
    assert list(asNumbers(fields="y", comma="thousands")([{"y": "1,012"}])) == [
        {"y": 1012}
    ]
    assert list(asNumbers(fields="y", comma="decimal")([{"y": "1,012"}])) == [
        {"y": 1.012}
    ]


def test_a_line_of_units_is_noticed_and_can_be_left_out(tmp_path):
    path = tmp_path / "t.csv"
    path.write_text("Machine 7\nheat,yield\n,MPa\nA,872\n")
    assert units_under(path, 2)
    assert not units_under(path, 3)
    assert read_table(path, 2, skip=1) == [{"heat": "A", "yield": 872}]


def test_the_header_is_found_by_a_column_name(tmp_path):
    path = tmp_path / "t.csv"
    path.write_text("Machine 7\nheat,yield\nA,872\n")
    assert header_name(path, 2) == "heat"
    path.write_text("Machine 7\noperator,yield\nheat,yield\nA,872\n")
    assert read_table(path, "heat") == [{"heat": "A", "yield": 872}]
    with pytest.raises(ValueError, match="No line has 'cast' on it"):
        read_table(path, "cast")


def test_the_usual_names_of_a_statistic_are_known():
    rows = [{"y": 1}, {"y": 3}]
    (found,) = summarizeBy(value="y", stats="average,std")(rows)
    assert found == {"mean y": 2, "sd y": pytest.approx(2**0.5), "blanks": 0}


def test_repeats_are_dropped_exactly_however_many_there_are():
    rows = [{"id": n, "x": n % 2} for n in range(5000)]
    assert len(list(dropRepeats()([*rows, *rows]))) == 5000
    assert list(dropRepeats(fields="x")(rows)) == rows[:2]
    assert list(dropRepeats()(["a", "b", "a"])) == ["a", "b"]
    # the order of the fields is no difference, the type of a value is
    assert len(list(dropRepeats()([{"a": 1, "b": 2}, {"b": 2, "a": 1}]))) == 1
    assert len(list(dropRepeats()([{"a": 1}, {"a": "1"}]))) == 2
    with pytest.raises(ValueError, match="There is no field 'z'"):
        list(dropRepeats(fields="z")(rows))


def test_spellings_become_the_first_one_seen():
    rows = [{"h": h} for h in ("T6", "T6 ", "t6", "As  cast", "as cast", None, 6)]
    found = [r["h"] for r in sameSpelling(fields="h")(rows)]
    assert found == ["T6", "T6", "T6", "As cast", "As cast", None, 6]


def test_groups_that_differ_only_in_case_or_spaces_are_warned_of(caplog):
    rows = [{"h": "T6", "y": 1}, {"h": "t6 ", "y": 2}]
    assert len(list(summarizeBy(by="h", value="y")(rows))) == 2
    assert "'T6' and 't6 '" in caplog.text


def test_a_spelling_that_is_the_same_in_every_file():
    for spelling, name in (("lower", "auth"), ("upper", "AUTH")):
        step = sameSpelling(fields="h", spelling=spelling)
        assert [r["h"] for r in step([{"h": "Auth "}, {"h": "AUTH"}])] == [name] * 2
    with pytest.raises(ValueError, match="spelling is 'title'"):
        list(sameSpelling(fields="h", spelling="title")([]))


def test_a_point_where_the_comma_is_decimal_separates_thousands(caplog):
    rows = [{"y": y} for y in ("900,0", "1.300,5", "1.300", "12.5")]
    found = list(asNumbers(fields="y", comma="decimal")(rows))
    assert [r["y"] for r in found] == [900, 1300.5, 1300, 12.5]
    assert "'y': the point in '1.300' was read as separating thousands" in caplog.text


def test_only_different_entries_are_named(caplog):
    rows = [{"y": "n/a"} for _ in range(9)]
    list(asNumbers(fields="y", otherwise="blank")(rows))
    assert "9 not a number and left empty: 'n/a'\n" in caplog.text


def test_the_wrong_answers_can_be_seen():
    rows = [{"k": "a", "m": "a"}, {"k": "a", "m": "b"}, {"k": None, "m": "b"}]
    step = compareAnswers(known="k", check="m", show="wrong")
    assert list(step(rows)) == [rows[1]]


def test_names_for_the_same_thing_become_one():
    rows = [{"h": h} for h in ("Stress relieved", "stress-relieved", "SR", "as_cast")]
    step = sameSpelling(fields="h", names="sr=stress relieved")
    assert [r["h"] for r in step(rows)] == ["Stress relieved"] * 3 + ["as_cast"]
    with pytest.raises(ValueError, match="other name=name"):
        list(sameSpelling(fields="h", names="SR")([]))


def test_a_condition_says_how_many_it_left_out_when_asked(caplog):
    caplog.set_level("INFO", tables.left_out.name)
    list(keepWhere(field="y", compare=">", value=2)([{"y": 1}, {"y": 2}, {"y": 3}]))
    assert "2 items left out: only where 'y' > 2 is kept" in caplog.text


def test_several_tables_are_read_as_one(tmp_path):
    for month, y in (("01", "1"), ("02", "n/a"), ("03", "3")):
        (tmp_path / f"t_{month}.csv").write_text(f"about\n\nk,y\na,{y}\n")
    (tmp_path / "notes.txt").write_text("no table")
    rows = read_table(tmp_path, "k")
    assert rows == read_table(tmp_path / "t_*.csv", "k")
    # read as text in all of them, as one entry in one is no number
    assert [(r["file"], r["y"]) for r in rows] == [
        ("t_01.csv", "1"),
        ("t_02.csv", "n/a"),
        ("t_03.csv", "3"),
    ]
    with pytest.raises(FileNotFoundError, match="no tables in"):
        read_table(tmp_path / "*.xlsx")
    (tmp_path / "t_04.csv").write_text("other\n1\n")
    with pytest.raises(ValueError, match=r"t_04\.csv"):
        read_table(tmp_path, "k")


def test_a_pattern_stands_for_exactly_the_tables_chosen(tmp_path):
    files = [tmp_path / f"{n}.csv" for n in ("a_1", "a_2", "b_1", "c_1")]
    for file in files:
        file.write_text("x\n1\n")
    assert pattern_of(files) == str(tmp_path)
    assert pattern_of(files[:2]) == str(tmp_path / "a_*.csv")
    assert pattern_of([files[0], files[2]]) == ""


def test_drop_repeats_says_when_there_were_none(caplog):
    caplog.set_level("INFO", tables.left_out.name)
    list(dropRepeats()([{"id": 1, "x": 1}, {"id": 2, "x": 1}]))
    assert "no repeats: no two items are the same in every field" in caplog.text
    assert len(list(dropRepeats(fields="x")([{"x": 1}, {"x": 1}]))) == 1
    assert "1 repeat left out" in caplog.text


def test_basic_config_alone_shows_what_was_left_out():
    code = (
        "import logging; logging.basicConfig()\n"
        "from talkpipe.pipe.tables import keepWhere\n"
        "list(keepWhere(field='y', compare='>', value=2)([{'y': 1}]))"
    )
    done = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert "1 item left out" in done.stderr


def test_look_up_adds_the_columns_of_a_second_table(tmp_path, caplog):
    second = tmp_path / "heat.csv"
    second.write_text("Batch,Treatment,Lab\n7,T6,X\n8,O,Y\n8,O,Y\n")
    rows = [{"b": "7"}, {"b": 8}, {"b": 9}, {"b": None}]
    found = list(
        tables.lookUp(field="b", path=str(second), column="Batch", add="Treatment")(
            rows
        )
    )
    assert [r["Treatment"] for r in found] == ["T6", "O", None, None]
    assert "Lab" not in found[0]
    assert "2 items not found in heat.csv" in caplog.text
    assert "9, (empty)" in caplog.text


def test_look_up_does_not_guess(tmp_path):
    second = tmp_path / "heat.csv"
    second.write_text("b,t\n7,T6\n7,O\n")
    step = tables.lookUp(field="b", path=str(second))
    with pytest.raises(ValueError, match="more than once"):
        list(step([{"b": 7}]))
    second.write_text("b,t\n7,T6\n")
    with pytest.raises(ValueError, match="'t' already"):
        list(step([{"b": 7, "t": 1}]))
    with pytest.raises(ValueError, match="has no column 'z'"):
        list(tables.lookUp(field="b", path=str(second), add="z")([{"b": 7}]))


def test_a_list_of_files_is_one_table(tmp_path):
    files = [tmp_path / "a.csv", tmp_path / "b.csv"]
    for file in files:
        file.write_text("y\n1\n")
    rows = list(tables.as_rows([str(f) for f in files]))
    assert rows == [{"file": "a.csv", "y": 1}, {"file": "b.csv", "y": 1}]


def test_sort_by_says_when_amounts_are_sorted_as_text(caplog):
    rows = [{"w": "12 kg"}, {"w": "9 kg"}, {"w": "100 kg"}]
    list(tables.sortBy(field="w")(rows))
    assert "sorted letter by letter" in caplog.text
    caplog.clear()
    for texts in (["pear", "apple"], ["2026-10-02", "2025-11-01"], ["1 kg", "2 kg"]):
        list(tables.sortBy(field="w")([{"w": t} for t in texts]))
    assert "letter by letter" not in caplog.text


def test_look_up_says_when_the_second_table_lacks_the_column(tmp_path):
    (tmp_path / "products.csv").write_text("product\nx\n")
    with pytest.raises(ValueError, match=r"products.csv has no column 'region'"):
        list(
            tables.lookUp(field="region", path=str(tmp_path / "products.csv"))(
                [{"region": "North"}]
            )
        )


def test_a_file_that_is_no_table_is_refused(tmp_path, caplog):
    picture = tmp_path / "a.csv"
    picture.write_bytes(b"\x89PNG\x00\x01\n\x00")
    with pytest.raises(ValueError, match="not a table"):
        read_table(picture)
    with pytest.raises(ValueError, match="Set path"):
        read_table("")
    broken = tmp_path / "a.json"
    broken.write_text('[{"a": 1}')
    with pytest.raises(ValueError, match=r"a.json is not valid JSON"):
        read_table(broken)


def test_the_window_without_qt_is_an_import_error():
    """Tools that import every module of the package must get past it."""
    code = (
        "import sys; sys.modules['PySide6'] = None\n"
        "try:\n    import talkpipe.app.items_window\n"
        "except ImportError as e:\n    print(e)"
    )
    done = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert "composer extra" in done.stdout


def test_points_between_thousands_are_not_decimal_points(tmp_path, caplog):
    file = tmp_path / "de.csv"
    file.write_text("when;visits;rate\nmon;1.234;0.125\ntue;987;1.5\n")
    rows = list(compile(f'INPUT FROM readTable[path="{file}"]')())
    assert [(r["visits"], r["rate"]) for r in rows] == [("1.234", 0.125), ("987", 1.5)]
    assert "'visits' was left as text" in caplog.text
    [total] = compile(
        '| asNumbers[fields="visits", comma="decimal"] '
        '| summarizeBy[value="visits", stats="sum"]'
    )(rows)
    assert total["sum visits"] == 2221


def test_a_bad_json_line_is_counted_in_the_file(tmp_path):
    (tmp_path / "b.jsonl").write_text('{"a": 1}\n\n{"a": oops}\n')
    with pytest.raises(ValueError, match=r"line 3 of b\.jsonl is not valid JSON"):
        list(compile(f'INPUT FROM readTable[path="{tmp_path / "b.jsonl"}"]')())


def test_an_old_excel_file_says_how_to_save_it(tmp_path):
    (tmp_path / "old.xls").write_bytes(b"\xd0\xcf\x11\xe0\x00\x00")
    with pytest.raises(ValueError, match=r"Save it as \.xlsx"):
        list(compile(f'INPUT FROM readTable[path="{tmp_path / "old.xls"}"]')())


def test_a_line_left_out_that_holds_numbers_is_named(tmp_path, caplog):
    file = tmp_path / "t.csv"
    file.write_text("id,y\nS-1,287.7\nS-2,250\n")
    rows = list(compile(f'INPUT FROM readTable[path="{file}", skip=1]')())
    assert [r["id"] for r in rows] == ["S-2"]
    assert "line 2 of t.csv was left out" in caplog.text
    caplog.clear()
    file.write_text("id,y\n,MPa\nS-1,287.7\n")
    assert len(list(compile(f'INPUT FROM readTable[path="{file}", skip=1]')())) == 1
    assert "left out" not in caplog.text


def test_a_key_some_json_rows_lack_is_an_empty_field(tmp_path):
    file = tmp_path / "e.jsonl"
    file.write_text('{"id": 1}\n{"id": 2, "meta": {"a": 1}}\n')
    script = '| keepWhere[field="meta", compare="is not blank"]'
    rows = compile(f'INPUT FROM readTable[path="{file}"] {script}')()
    assert [r["id"] for r in rows] == [2]


def test_the_result_to_beat_ignores_case_as_the_comparison_does():
    known, guess = ["yes", "Yes", "YES", "no", "no", "yes"], ["no"] * 5 + ["yes"]
    items = [{"k": k, "g": g} for k, g in zip(known, guess, strict=True)]
    score, always = compile('| compareAnswers[known="k", check="g"]')(items)
    assert score["right"] == 3
    assert (always["checked"], always["right"]) == ("always 'yes'", 4)
