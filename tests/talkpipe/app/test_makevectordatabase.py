import sys
from pathlib import Path

import pytest

from talkpipe.app import makevectordatabase
from talkpipe.pipelines import vector_databases as vdb
from talkpipe.pipelines.vector_databases import RagIngestResult


def _run_cli(monkeypatch, argv):
    monkeypatch.setattr(sys, "argv", ["makevectordatabase", *argv])
    makevectordatabase.main()


def test_cli_reports_result_counts(tmp_path, monkeypatch, capsys):
    (tmp_path / "a.txt").write_text("alpha " * 40)
    captured_kwargs = {}

    def fake_build(source_pattern, **kwargs):
        captured_kwargs.update(kwargs, source_pattern=source_pattern)
        return RagIngestResult(
            chunks_indexed=4,
            chunks_skipped=1,
            files_indexed=1,
            embedding_source="fake-source",
            embedding_model="fake-model",
            dimension=3,
        )

    monkeypatch.setattr(makevectordatabase, "build_rag_database", fake_build)

    _run_cli(
        monkeypatch,
        [
            str(tmp_path / "*.txt"),
            "--path",
            str(tmp_path / "db"),
            "--embedding_model",
            "fake-model",
            "--embedding_source",
            "fake-source",
        ],
    )

    out = capsys.readouterr()
    assert "Indexed 4 chunk(s) from 1 file(s)" in out.out
    assert "skipped 1 chunk(s)" in out.err
    assert captured_kwargs["on_token_overflow"] == "truncate"
    assert captured_kwargs["fail_on_error"] is False


def test_cli_exits_nonzero_on_ingest_error(tmp_path, monkeypatch, capsys):
    (tmp_path / "a.txt").write_text("alpha " * 40)

    def fake_build(source_pattern, **kwargs):
        raise vdb.EmbedderPreflightError("a test embedding failed; provider down")

    monkeypatch.setattr(makevectordatabase, "build_rag_database", fake_build)

    with pytest.raises(SystemExit) as excinfo:
        _run_cli(
            monkeypatch,
            [
                str(tmp_path / "*.txt"),
                "--path",
                str(tmp_path / "db"),
                "--embedding_model",
                "fake-model",
                "--embedding_source",
                "fake-source",
            ],
        )

    assert excinfo.value.code == 1
    assert "provider down" in capsys.readouterr().err


def test_cli_exits_nonzero_when_pattern_matches_nothing(tmp_path, monkeypatch, capsys):
    with pytest.raises(SystemExit) as excinfo:
        _run_cli(
            monkeypatch,
            [
                str(tmp_path / "nothing" / "*.txt"),
                "--path",
                str(tmp_path / "db"),
                "--embedding_model",
                "fake-model",
                "--embedding_source",
                "fake-source",
            ],
        )

    assert excinfo.value.code == 1
    assert "matched no files" in capsys.readouterr().err


def _fake_build(seen):
    def fake_build(source_pattern, **kwargs):
        seen["source_pattern"] = source_pattern
        return RagIngestResult(
            chunks_indexed=3,
            chunks_skipped=0,
            files_indexed=3,
            embedding_source="fake-source",
            embedding_model="fake-model",
            dimension=3,
        )

    return fake_build


def test_cli_indexes_every_path_it_is_given(tmp_path, monkeypatch, capsys):
    paths = [str(tmp_path / name) for name in ("a.txt", "b.txt", "c.txt")]
    for path in paths:
        Path(path).write_text("alpha " * 40)
    seen = {}
    monkeypatch.setattr(makevectordatabase, "build_rag_database", _fake_build(seen))
    # what a shell makes of an unquoted *.txt, with a --key value pair after it
    _run_cli(
        monkeypatch,
        [
            *paths,
            "--path",
            str(tmp_path / "db"),
            "--embedding_model",
            "fake-model",
            "--embedding_source",
            "fake-source",
            "--my_key",
            "value",
        ],
    )

    # the three files, and not the value of --my_key
    assert seen["source_pattern"] == paths
    assert capsys.readouterr().err == ""


def test_cli_takes_paths_on_both_sides_of_the_options(tmp_path, monkeypatch):
    paths = [str(tmp_path / name) for name in ("a.txt", "b.txt", "c.txt")]
    for path in paths:
        Path(path).write_text("alpha " * 40)
    seen = {}
    monkeypatch.setattr(makevectordatabase, "build_rag_database", _fake_build(seen))
    _run_cli(
        monkeypatch,
        [
            paths[0],
            "--path",
            str(tmp_path / "db"),
            "--embedding_model=fake-model",
            "--embedding_source",
            "fake-source",
            "--other=1",
            paths[1],
            paths[2],
        ],
    )

    assert seen["source_pattern"] == paths


def test_cli_exits_nonzero_when_one_of_several_paths_matches_nothing(
    tmp_path, monkeypatch, capsys
):
    (tmp_path / "a.txt").write_text("alpha " * 40)
    with pytest.raises(SystemExit) as excinfo:
        _run_cli(
            monkeypatch,
            [
                str(tmp_path / "a.txt"),
                str(tmp_path / "missing.txt"),
                "--path",
                str(tmp_path / "db"),
                "--embedding_model",
                "fake-model",
                "--embedding_source",
                "fake-source",
            ],
        )

    assert excinfo.value.code == 1
    assert "missing.txt' matched no files" in capsys.readouterr().err


def test_cli_does_not_read_configuration_arguments_as_paths(
    tmp_path, monkeypatch, capsys
):
    (tmp_path / "a.txt").write_text("alpha " * 40)
    monkeypatch.setattr(
        makevectordatabase,
        "build_rag_database",
        _fake_build(seen := {}),
    )
    _run_cli(
        monkeypatch,
        [
            str(tmp_path / "*.txt"),
            "--path",
            str(tmp_path / "db"),
            "--embedding_model",
            "fake-model",
            "--embedding_source",
            "fake-source",
            "--my_key",
            "value",
            "--other=1",
            "--flag",
        ],
    )

    assert seen["source_pattern"] == str(tmp_path / "*.txt")


@pytest.mark.parametrize("wrong", [ValueError("no such source"), FileExistsError("f")])
def test_cli_gives_one_line_for_a_wrong_setting(tmp_path, monkeypatch, capsys, wrong):
    (tmp_path / "a.txt").write_text("alpha")

    def fake_build(source_pattern, **kwargs):
        raise wrong

    monkeypatch.setattr(makevectordatabase, "build_rag_database", fake_build)
    options = ["--embedding_model", "m", "--embedding_source", "s"]
    with pytest.raises(SystemExit) as stopped:
        _run_cli(monkeypatch, [str(tmp_path), "--path", str(tmp_path / "db"), *options])
    assert stopped.value.code == 1
    assert f"error: {wrong}" in capsys.readouterr().err
