"""Discovery: signatures of registered components and what can follow what."""

import json

import pytest

from talkpipe import catalog
from talkpipe.data.extraction import ExtractionResult
from talkpipe.pipe.io import echo
from talkpipe.pipe.signature import FLOAT, STR, UNKNOWN, ListOf, describe

READ_FILE = 'INPUT FROM echo[data="a.pdf"] | readFile'
SEARCH = (
    'INPUT FROM echo[data="q"] | llmEmbed | searchLanceDB[path="x", table_name="t"]'
)


def by_name(candidates):
    return {c.name: c for c in candidates}


class TestSignatureOf:
    def test_default_parameters(self):
        sig = catalog.signature_of("llmPrompt")
        assert (sig.kind, sig.declared) == ("segment", True)
        assert sig.io.emits == STR
        assert {"field", "set_as", "output_format"} <= set(sig.shape_params)

    def test_parameters_change_the_shape(self):
        stored = catalog.signature_of("llmPrompt", field="q", set_as="a")
        assert describe(stored.io.emits) == "the input item with 'a': str"

    def test_source(self):
        assert catalog.signature_of("echo").kind == "source"
        assert catalog.signature_of("echo", kind="source").io.emits == STR

    def test_undeclared_component(self):
        assert catalog.signature_of("lambda").declared is False

    def test_unknown_name(self):
        with pytest.raises(KeyError, match="nope"):
            catalog.signature_of("nope")

    def test_a_misspelt_name_gets_the_closest_ones(self):
        with pytest.raises(KeyError, match="Did you mean 'llmPrompt'"):
            catalog.signature_of("llmPromt")
        with pytest.raises(KeyError, match="Did you mean 'llmPrompt'"):
            catalog.parameters_of("llmPromt")
        with pytest.raises(KeyError, match="Did you mean 'readFile'"):
            catalog.can_precede("readFiel")

    def test_text_without_a_field_names_the_item(self):
        assert catalog.signature_of("slice").emits_text() == "the input item"
        assert "None" not in catalog.signature_of("extractProperty").emits_text()
        assert (
            catalog.signature_of("slice", field="title").emits_text()
            == "'title' of the input item"
        )

    def test_segments_that_change_what_they_pass_on(self):
        assert catalog.signature_of("writeString").emits_text() == "the input item"
        assert (
            catalog.signature_of("writeCsv", fields="a,b").emits_text()
            == "the input item"
        )
        assert (
            catalog.signature_of("writeString", field="title").emits_text()
            == "'title' of the input item"
        )
        assert (
            catalog.signature_of("fillNull", lang="en").emits_text()
            == "the input item with 'lang': unknown"
        )

    def test_to_dict_is_json_and_carries_field_roles(self):
        described = catalog.signature_of("readFile").to_dict()
        json.dumps(described)
        fields = {f["name"]: f for f in described["output"]["fields"]}
        assert fields["content"]["role"] == "content"
        assert fields["content"]["primary"] is True
        assert fields["source"]["role"] == "metadata"
        assert described["input"][0]["param"] == "field"

    def test_listings(self):
        assert "echo" in {s.name for s in catalog.sources()}
        assert "llmPrompt" in {s.name for s in catalog.segments()}


class TestEmittedType:
    def test_script(self):
        assert describe(catalog.emitted_type(READ_FILE)).startswith("ExtractionResult")

    def test_annotation_instance_and_type(self):
        assert catalog.emitted_type(str) == STR
        assert catalog.emitted_type(echo(data="a")) == STR
        assert catalog.emitted_type(ListOf(FLOAT)) == ListOf(FLOAT)
        assert catalog.emitted_type(catalog.signature_of("echo")) == STR

    def test_script_with_an_unconfigured_key(self):
        script = 'INPUT FROM echo[data=$catalog_no_such_key] | toDict[field_list="_:t"]'
        assert catalog.emitted_type(script) != UNKNOWN
        assert "print" in by_name(catalog.can_follow(script))

    def test_unparseable_script_is_reported(self):
        from talkpipe.chatterlang.compiler import CompileError

        with pytest.raises(CompileError, match="line 1, column 12"):
            catalog.emitted_type("INPUT FROM [")


class TestCanFollow:
    def test_points_a_segment_at_the_primary_content(self):
        prompt = by_name(catalog.can_follow(READ_FILE))["llmPrompt"]
        assert prompt.params == {"field": "content"}
        assert prompt.chatterlang() == 'llmPrompt[field="content"]'
        assert (prompt.fit, prompt.emits) == ("yes", STR)

    def test_same_answer_from_an_annotation(self):
        prompt = by_name(catalog.can_follow(ExtractionResult))["llmPrompt"]
        assert prompt.params == {"field": "content"}

    def test_excludes_what_cannot_take_the_items(self):
        after_text = by_name(catalog.can_follow('INPUT FROM echo[data="a"]'))
        assert "addToLanceDB" not in after_text
        assert "scale" not in after_text
        assert after_text["llmPrompt"].params == {}

    def test_filters_are_left_unparameterised(self):
        candidates = by_name(catalog.can_follow(READ_FILE))
        assert candidates["firstN"].params == {}
        assert candidates["isTrue"].params == {}
        assert describe(candidates["firstN"].emits).startswith("ExtractionResult")

    def test_picks_the_field_of_the_right_type(self):
        script = (
            'INPUT FROM echo[data="a"] | toDict[field_list="_:text"] '
            '| llmEmbed[field="text", set_as="vector"]'
        )
        search = by_name(catalog.can_follow(script))["searchLanceDB"]
        assert search.params == {"field": "vector"}
        assert search.aliases == ()  # the deprecated spelling is not offered

    def test_a_metadata_field_is_not_offered_as_the_text_to_work_on(self):
        """A search hit's id is text, but not text to split or to ask a
        model about: a step that wants text is not pointed at it."""
        after = by_name(catalog.can_follow(SEARCH))
        assert "shingleText" not in after  # it wants text, and there is none
        assert (after["llmPrompt"].fit, after["llmPrompt"].params) == ("yes", {})
        assert not [c.name for c in after.values() if "worked out" in c.note]
        # a path is what was asked for, wherever it is kept
        listed = by_name(catalog.can_follow('INPUT FROM echo[data="d"] | listFiles'))
        assert "readFile" in listed

    def test_a_plain_dictionary_is_not_made_for_a_declared_model(self):
        # rows of a CSV, say: loadImage takes an ImageResult, which such a
        # dictionary might be, but it is not what loadImage is made for
        load = by_name(catalog.can_follow(dict))["loadImage"]
        assert load.fit == "yes"
        assert not load.specific

    def test_undeclared_segments_are_marked_and_can_be_left_out(self):
        assert by_name(catalog.can_follow(READ_FILE))["lambda"].fit == "unknown"
        declared = catalog.can_follow(READ_FILE, include_unknown=False)
        assert "lambda" not in by_name(declared)

    def test_unknown_upstream_excludes_nothing(self):
        candidates = catalog.can_follow(UNKNOWN)
        assert {c.fit for c in candidates} == {"unknown"}
        assert "addToLanceDB" in by_name(candidates)

    def test_ordered_by_fit(self):
        fits = [c.fit for c in catalog.can_follow(SEARCH)]
        order = {"yes": 0, "possible": 1, "unknown": 2}
        assert fits == sorted(fits, key=order.__getitem__)

    def test_names_limits_the_answer(self):
        only = catalog.can_follow(READ_FILE, names=["llmPrompt", "scale"])
        assert [c.name for c in only] == ["llmPrompt"]

    def test_serialisable(self):
        json.dumps([c.to_dict() for c in catalog.can_follow(READ_FILE)])
        text = catalog.describe_candidates(catalog.can_follow(READ_FILE))
        assert 'llmPrompt[field="content"] -> str' in text


def test_an_unknown_fit_that_waits_on_a_required_parameter_says_so():
    found = {c.name: c for c in catalog.can_follow('INPUT FROM echo[data="1"]')}
    assert found["cast"].fit == "unknown"
    assert found["cast"].note == "what it emits depends on cast_type, not set yet"
    assert found["lambda"].note == "declares no input or output types"


def test_a_faulty_declaration_does_not_take_the_other_candidates_with_it(caplog):
    """A declaration that names no field (a plugin's mistake) is listed as
    unknown and logged; every other segment is still offered."""
    from talkpipe import register_segment, segment
    from talkpipe.chatterlang import registry
    from talkpipe.pipe.signature import INPUT, IO, STR, With, declare_io

    @register_segment("faultyDeclared")
    @declare_io(lambda p: IO((), With(INPUT, None, STR)))  # type: ignore[arg-type]
    @segment()
    def faulty(items):
        yield from items

    try:
        after = by_name(catalog.can_follow(READ_FILE))
        before = by_name(catalog.can_precede("print"))
    finally:
        registry.segment_registry.all.pop("faultyDeclared", None)
    assert after["faultyDeclared"].fit == before["faultyDeclared"].fit == "unknown"
    assert after["faultyDeclared"].note == "its declared types could not be worked out"
    assert after["llmPrompt"].fit == "yes"
    assert "'faultyDeclared' could not be worked out" in caplog.text


def test_a_candidate_names_the_required_parameters_still_to_set():
    found = by_name(catalog.can_follow(READ_FILE, include_unknown=False))
    assert found["llmExtractTerms"].required == ("system_prompt",)
    assert found["llmPrompt"].required == ()
    assert "field" not in found["splitText"].required  # suggested, so set
    assert found["llmExtractTerms"].to_dict()["required"] == ["system_prompt"]
    text = catalog.describe_candidates([found["llmExtractTerms"]])
    assert text.endswith("[also needs system_prompt]")


def test_a_candidate_carries_its_description_on_request():
    found = by_name(catalog.can_follow(READ_FILE, include_unknown=False))
    assert found["llmPrompt"].description
    plain = catalog.describe_candidates([found["llmPrompt"]])
    described = catalog.describe_candidates([found["llmPrompt"]], descriptions=True)
    assert "#" not in plain
    assert described == f"{plain}  # {found['llmPrompt'].description}"


def test_parameters_of_lists_every_parameter_with_its_description():
    params = {p["name"]: p for p in catalog.parameters_of("splitText")}
    assert params["criteria"]["required"] is True
    assert params["criteria"]["description"]
    assert params["field"]["required"] is False
    # a field segment's field and set_as: optional texts, as a class reports them
    for name in ("field", "set_as"):
        assert params[name]["annotation"] == "str | None"
        assert params[name]["default"] == "None"
    llm = {p["name"]: p for p in catalog.parameters_of("llmPrompt")}
    assert llm["system_prompt"]["default"] == "You are a helpful assistant."
    assert llm["model"]["configured_by"] == "default_model_name"
    assert json.dumps(catalog.parameters_of("echo", kind="source"))
    with pytest.raises(KeyError):
        catalog.parameters_of("noSuchSegment")


def test_a_script_naming_an_unknown_component_is_reported():
    from talkpipe.chatterlang import CompileError

    with pytest.raises(CompileError) as excinfo:
        catalog.can_follow('INPUT FROM echo[data="x"] | readFiel')
    assert "readFile" in str(excinfo.value)
    assert (excinfo.value.kind, excinfo.value.bad_name) == ("unknown_name", "readFiel")
    assert (excinfo.value.line, excinfo.value.column) == (1, 29)
    with pytest.raises(CompileError, match="Source 'eccho' not found"):
        catalog.emitted_type('INPUT FROM eccho[data="x"] | print')
    # a variable, a quoted source and a fork are not components to look up
    assert catalog.emitted_type('INPUT FROM "a" | fork(print, firstN)') == STR


def test_can_precede_names_the_required_parameters_of_an_upstream():
    found = by_name(catalog.can_precede("llmPrompt", include_unknown=False))
    assert found["echo"].required == ("data",)


def test_a_script_that_does_not_parse_is_reported():
    from talkpipe.chatterlang.compiler import CompileError

    with pytest.raises(CompileError) as caught:
        catalog.can_follow('INPUT FROM echo[data="a" | print')
    assert caught.value.kind == "syntax"
    assert (caught.value.line, caught.value.column) == (1, 26)


def test_a_signature_carries_its_description():
    signature = catalog.signature_of("readFile")
    assert signature.description.startswith("A segment for extracting text")
    assert signature.to_dict()["description"] == signature.description


def test_a_description_is_the_whole_first_sentence():
    # llmScore's first sentence wraps onto a second docstring line
    description = catalog.signature_of("llmScore").description
    assert description.endswith("for each prompt using an LLM.")
    assert "\n" not in description


class TestChecks:
    def test_the_model_segments_declare_one(self):
        for name in (
            "llmPrompt",
            "llmScore",
            "llmExtractTerms",
            "llmBinaryAnswer",
            "llmVisionPrompt",
            "llmEmbed",
        ):
            assert catalog.check_params(name) == ("model", "source"), name

    def test_a_component_without_one_is_not_testable(self):
        assert catalog.check_params("echo", "source") is None
        with pytest.raises(LookupError):
            catalog.check_component("print")
        with pytest.raises(KeyError, match="llmPrompt"):
            catalog.check_params("llmPromt")

    def test_a_step_is_checked_as_written(self):
        result = catalog.check_step('llmPrompt[model="Dr. Eliza", source="eliza"]')
        assert result.ok
        assert "Dr. Eliza" in result.message
        assert catalog.check_component("llmPrompt", model="m", source="eliza").ok

    def test_a_configuration_key_stands_for_its_value(self, monkeypatch):
        from talkpipe.util.config import reset_config

        step = 'llmPrompt[model="m", source=$my_check_source]'
        missing = catalog.check_step(step)
        assert not missing.ok
        assert "my_check_source" in missing.message
        monkeypatch.setenv("TALKPIPE_my_check_source", "eliza")
        reset_config()
        try:
            assert catalog.check_step(step).ok
        finally:
            monkeypatch.undo()
            reset_config()

    def test_a_step_that_does_not_parse_is_a_failed_result(self):
        result = catalog.check_step("llmPrompt[model=")
        assert not result.ok
        assert "cannot be tested on its own" in result.message

    def test_every_parameter_matters_when_none_is_named(self):
        from talkpipe import register_segment, segment
        from talkpipe.chatterlang import registry
        from talkpipe.pipe.check import declare_check

        @register_segment("checkedForCatalogTest")
        @declare_check(lambda params: None)
        @segment()
        def checked(items, url: str = "", retries: int = 1):
            yield from items

        try:
            assert catalog.check_params("checkedForCatalogTest") == ("url", "retries")
        finally:
            registry.segment_registry.all.pop("checkedForCatalogTest", None)
