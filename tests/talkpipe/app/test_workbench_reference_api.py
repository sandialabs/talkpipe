"""Tests for the workbench /api/reference and /api/lint endpoints."""

import pytest
from fastapi.testclient import TestClient

from talkpipe.app import chatterlang_workbench
from talkpipe.app.workbench import reference_api
from talkpipe.chatterlang.compiler import CompileError
from talkpipe.chatterlang.compiler import compile as chatterlang_compile


@pytest.fixture
def client():
    return TestClient(chatterlang_workbench.app)


@pytest.fixture(autouse=True)
def fresh_reference_cache():
    reference_api.invalidate_reference_cache()
    yield
    reference_api.invalidate_reference_cache()


# --- /api/reference ---------------------------------------------------------


def test_reference_contains_known_components(client):
    response = client.get("/api/reference")
    assert response.status_code == 200
    components = {c["name"]: c for c in response.json()["components"]}

    assert "echo" in components
    assert components["echo"]["type"] == "source"

    assert "print" in components
    assert components["print"]["type"] in ("segment", "field_segment")

    llm_prompt = components["llmPrompt"]
    assert llm_prompt["type"] == "segment"
    param_names = [p["name"] for p in llm_prompt["params"]]
    assert "model" in param_names
    assert llm_prompt["summary"]

    # A parameter is required only when the component cannot do without it.
    required = {p["name"]: p["required"] for p in components["echo"]["params"]}
    assert required["data"] is True
    assert required["delimiter"] is False
    assert not any(p["required"] for p in components["readJsonl"]["params"])

    # **kwargs is a flag on the component, not a parameter, and a string
    # Annotated[...] annotation is shown as its type and description.
    fill_null = components["fillNull"]
    assert [p["name"] for p in fill_null["params"]] == ["default"]
    assert fill_null["accepts_extra"] is True
    assert components["echo"]["accepts_extra"] is False
    vision = {p["name"]: p for p in components["llmVisionPrompt"]["params"]}
    assert vision["model"]["type"] == "str | None"
    assert vision["model"]["description"] == "The name of the model to chat with"


def test_reference_describes_input_and_output(client):
    components = {
        c["name"]: c for c in client.get("/api/reference").json()["components"]
    }
    read_file = components["readFile"]
    assert read_file["declared"] is True
    assert read_file["output"]["kind"] == "record"
    fields = {f["name"]: f for f in read_file["output"]["fields"]}
    assert fields["content"]["role"] == "content"
    assert fields["content"]["primary"] is True
    assert fields["source"]["role"] == "metadata"
    assert read_file["input"][0]["param"] == "field"
    assert "set_as" in components["llmPrompt"]["shape_params"]
    assert components["echo"]["output"]["text"] == "str"
    assert components["lambda"]["declared"] is False


def test_lint_reports_a_type_mismatch_where_it_is(client):
    script = 'INPUT FROM echo[data="a"]\n| llmPrompt[set_as="answer"]'
    for mode in ("parse", "full"):
        response = client.post("/api/lint", json={"script": script, "mode": mode})
        typed = [d for d in response.json()["diagnostics"] if d["kind"] == "type"]
        if mode == "parse":
            assert len(typed) == 1
        assert typed, mode
        assert (typed[0]["line"], typed[0]["column"]) == (2, 3)
        assert typed[0]["severity"] == "warning"
        assert "set_as" in typed[0]["message"]


def test_lint_says_nothing_about_undeclared_components(client):
    script = 'INPUT FROM echo[data="a"] | lambda[expression="item"] | scale'
    response = client.post("/api/lint", json={"script": script, "mode": "parse"})
    assert [d for d in response.json()["diagnostics"] if d["kind"] == "type"] == []


def test_reference_is_cached(client, monkeypatch):
    client.get("/api/reference")

    def boom():
        raise AssertionError("reference rebuilt despite cache")

    monkeypatch.setattr(
        reference_api.chatterlang_reference_generator, "analyze_registered_items", boom
    )
    response = client.get("/api/reference")
    assert response.status_code == 200


# --- /api/lint: parse mode ----------------------------------------------------


def test_lint_clean_script(client):
    response = client.post(
        "/api/lint", json={"script": 'INPUT FROM echo[data="hi"] | print'}
    )
    assert response.status_code == 200
    assert response.json()["diagnostics"] == []


def test_lint_empty_script(client):
    response = client.post("/api/lint", json={"script": "   "})
    assert response.json()["diagnostics"] == []


def test_lint_syntax_error_has_position(client, caplog):
    script = 'INPUT FROM echo[data="hi"] |\n| print'
    with caplog.at_level("INFO", logger=reference_api.logger.name):
        response = client.post("/api/lint", json={"script": script})
    # The server log has the one-based position and the named tokens.
    assert "at line 2, column 1. Expected one of: @, a segment name" in caplog.text
    diagnostics = response.json()["diagnostics"]
    assert len(diagnostics) == 1
    d = diagnostics[0]
    assert d["kind"] == "syntax"
    assert d["severity"] == "error"
    assert d["line"] >= 1
    assert d["column"] >= 1


def test_lint_unquoted_string_hint(client):
    response = client.post("/api/lint", json={"script": "| llmPrompt[model=llama3.2]"})
    diagnostics = response.json()["diagnostics"]
    assert len(diagnostics) == 1
    assert "quoted" in diagnostics[0]["message"]


def test_lint_unknown_config_key_is_a_diagnostic(client):
    script = 'INPUT FROM echo[data="a"] | print;\nINPUT FROM echo[data=$no_such_key]'
    for mode in ("parse", "full"):
        response = client.post("/api/lint", json={"script": script, "mode": mode})
        diagnostics = response.json()["diagnostics"]
        assert len(diagnostics) == 1
        assert "$key" in diagnostics[0]["message"]
        assert (diagnostics[0]["line"], diagnostics[0]["column"]) == (2, 22)


def test_lint_checks_the_rest_of_a_script_with_an_unknown_config_key(client):
    script = (
        "INPUT FROM echo[data=$no_such_key]\n"
        '| llmPrompt[set_as="answer", model=$no_such_key] | prnt'
    )
    diagnostics = client.post("/api/lint", json={"script": script}).json()[
        "diagnostics"
    ]
    assert [d["kind"] for d in diagnostics] == ["syntax", "unknown_name", "type"]
    assert (diagnostics[2]["line"], diagnostics[2]["column"]) == (2, 3)


def test_lint_unknown_segment_did_you_mean(client):
    response = client.post(
        "/api/lint", json={"script": 'INPUT FROM echo[data="x"] | prnt'}
    )
    diagnostics = response.json()["diagnostics"]
    assert len(diagnostics) == 1
    d = diagnostics[0]
    assert d["kind"] == "unknown_name"
    assert "'prnt' not found" in d["message"]
    assert "print" in d["message"]  # did-you-mean suggestion
    assert d["line"] == 1
    assert d["column"] == 29


def test_lint_unknown_source(client):
    response = client.post(
        "/api/lint", json={"script": "INPUT FROM nosuchsource | print"}
    )
    diagnostics = response.json()["diagnostics"]
    assert len(diagnostics) == 1
    assert diagnostics[0]["kind"] == "unknown_name"
    assert "nosuchsource" in diagnostics[0]["message"]


def test_lint_bad_param_name(client):
    # llmPrompt is class-based, so its __init__ signature is introspectable.
    response = client.post(
        "/api/lint", json={"script": '| llmPrompt[nonsense_param="x"]'}
    )
    diagnostics = response.json()["diagnostics"]
    assert len(diagnostics) == 1
    d = diagnostics[0]
    assert d["kind"] == "bad_param"
    assert d["severity"] == "warning"
    assert "nonsense_param" in d["message"]


def test_lint_valid_params_on_function_component_pass(client):
    # Function-based components hide their signature behind a *args/**kwargs
    # wrapper; the param check sees through it via _original_func, so valid
    # parameters must produce no false positives.
    response = client.post(
        "/api/lint", json={"script": 'INPUT FROM echo[data="x", delimiter=","] | print'}
    )
    assert response.json()["diagnostics"] == []


def test_lint_bad_param_on_function_source_did_you_mean(client):
    # echo is function-based; a misspelled parameter must be caught with a
    # close-match hint (previously only a runtime error surfaced this).
    response = client.post(
        "/api/lint",
        json={"script": 'INPUT FROM echo[data="hi", delimeter=","] | print'},
    )
    diagnostics = response.json()["diagnostics"]
    assert len(diagnostics) == 1
    d = diagnostics[0]
    assert d["kind"] == "bad_param"
    assert d["severity"] == "warning"
    assert "delimeter" in d["message"]
    assert "Did you mean 'delimiter'?" in d["message"]


def test_lint_function_segment_stream_arg_is_not_a_param(client):
    # firstN is a function segment: firstN(items, n=1). 'n' is configuration;
    # 'items' is the input stream and must not be accepted as a parameter.
    ok = client.post("/api/lint", json={"script": "| firstN[n=2]"})
    assert ok.json()["diagnostics"] == []
    bad = client.post("/api/lint", json={"script": '| firstN[items="x"]'})
    diagnostics = bad.json()["diagnostics"]
    assert len(diagnostics) == 1
    assert diagnostics[0]["kind"] == "bad_param"


def test_lint_checks_inside_loops(client):
    script = 'INPUT FROM echo[data="1"] | @x;\nLOOP 2 TIMES { INPUT FROM @x | bogusSegment | @x };\nINPUT FROM @x | print'
    response = client.post("/api/lint", json={"script": script})
    diagnostics = response.json()["diagnostics"]
    assert any(
        d["kind"] == "unknown_name" and "bogusSegment" in d["message"]
        for d in diagnostics
    )
    bogus = next(d for d in diagnostics if "bogusSegment" in d["message"])
    assert bogus["line"] == 2


# --- /api/lint: full mode -----------------------------------------------------


def test_lint_full_mode_regenerates_compile_error_diagnostics(client, monkeypatch):
    # A CompileError's own text is never echoed to the client (information
    # exposure through an exception); the diagnostics are regenerated by the
    # static parse-mode pass instead.
    def fake_compile(script):
        raise CompileError(
            "secret /internal/path leaked", kind="unknown_name", bad_name="something"
        )

    monkeypatch.setattr(reference_api.chatterlang_compiler, "compile", fake_compile)
    response = client.post("/api/lint", json={"script": "| something", "mode": "full"})
    diagnostics = response.json()["diagnostics"]
    assert len(diagnostics) == 1
    assert "secret" not in diagnostics[0]["message"]
    assert "'something' not found" in diagnostics[0]["message"]
    assert diagnostics[0]["kind"] == "unknown_name"


def test_lint_full_mode_opaque_compile_error_gets_located_pointer(client, monkeypatch):
    # A compile failure the static pass can't reproduce (e.g. a constructor
    # rejecting a parameter value) still yields a located diagnostic, without
    # the exception text.
    def fake_compile(script):
        raise CompileError(
            "constructor blew up at /some/path", line=1, column=3, kind="bad_param"
        )

    monkeypatch.setattr(reference_api.chatterlang_compiler, "compile", fake_compile)
    response = client.post(
        "/api/lint",
        json={"script": 'INPUT FROM echo[data="x"] | print', "mode": "full"},
    )
    diagnostics = response.json()["diagnostics"]
    assert len(diagnostics) == 1
    d = diagnostics[0]
    assert "/some/path" not in d["message"]
    assert "Compilation failed" in d["message"]
    assert (d["line"], d["column"]) == (1, 3)
    assert d["kind"] == "bad_param"


def test_lint_full_mode_internal_error_is_not_echoed(client, monkeypatch):
    def fake_compile(script):
        raise RuntimeError("KeyError at /home/user/.secrets/config")

    monkeypatch.setattr(reference_api.chatterlang_compiler, "compile", fake_compile)
    response = client.post(
        "/api/lint",
        json={"script": 'INPUT FROM echo[data="x"] | print', "mode": "full"},
    )
    diagnostics = response.json()["diagnostics"]
    assert len(diagnostics) == 1
    assert ".secrets" not in diagnostics[0]["message"]
    assert "internal error" in diagnostics[0]["message"]


def test_lint_full_mode_clean(client):
    response = client.post(
        "/api/lint",
        json={"script": 'INPUT FROM echo[data="hi"] | print', "mode": "full"},
    )
    assert response.json()["diagnostics"] == []


def test_lint_full_mode_catches_bad_param_on_function_component(client):
    # The compiler alone can't see these (function components bind kwargs at
    # run time), so the Check button's full mode must include the static
    # parameter-name check.
    response = client.post(
        "/api/lint",
        json={
            "script": 'INPUT FROM echo[data="hi", delimeter=","] | print',
            "mode": "full",
        },
    )
    diagnostics = response.json()["diagnostics"]
    assert any(
        d["kind"] == "bad_param" and "delimeter" in d["message"] for d in diagnostics
    )


# --- CompileError backward compatibility ---------------------------------------


def test_compile_error_message_format_unchanged():
    """The formatted messages existing callers rely on must not change."""
    with pytest.raises(CompileError) as excinfo:
        chatterlang_compile('INPUT FROM echo[data="x"] | prnt')
    message = str(excinfo.value)
    assert "Segment 'prnt' not found." in message
    assert "Did you mean" in message
    assert excinfo.value.kind == "unknown_name"
    assert excinfo.value.bad_name == "prnt"


def test_compile_error_syntax_attributes():
    with pytest.raises(CompileError) as excinfo:
        chatterlang_compile("| llmPrompt[model=llama3.2]")
    assert excinfo.value.kind == "syntax"
    assert excinfo.value.line == 1
    assert excinfo.value.column is not None
    assert "quoted" in str(excinfo.value)


def test_compile_error_plain_construction_still_works():
    err = CompileError("boom")
    assert str(err) == "boom"
    assert err.line is None
    assert err.kind is None


# --- /api/lint: deprecated syntax ---------------------------------------------


def test_lint_flags_the_missing_pipe_after_a_source(client):
    response = client.post(
        "/api/lint", json={"script": 'INPUT FROM echo[data="hi"] print'}
    )
    diagnostics = response.json()["diagnostics"]
    assert len(diagnostics) == 1
    d = diagnostics[0]
    assert d["kind"] == "deprecated"
    assert d["severity"] == "warning"
    assert (d["line"], d["column"]) == (1, 28)
    assert "TalkPipe 2.0" in d["message"]


def test_lint_deprecation_location_survives_comments(client):
    script = '# heading\nINPUT FROM echo[data="hi"] print  # tail\n'
    response = client.post("/api/lint", json={"script": script})
    diagnostics = response.json()["diagnostics"]
    assert (diagnostics[0]["line"], diagnostics[0]["column"]) == (2, 28)
