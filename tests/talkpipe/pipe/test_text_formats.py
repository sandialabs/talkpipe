"""Strings that are paths or web addresses, and parameters the
configuration fills in."""

from pathlib import Path
from typing import Annotated, TypedDict

import pytest
from pydantic import BaseModel

from talkpipe import catalog
from talkpipe.app import chatterlang_reference_generator as reference
from talkpipe.chatterlang import compile as compile_script
from talkpipe.chatterlang.compiler import CompileError
from talkpipe.data.extraction import ExtractionResult
from talkpipe.pipe.signature import (
    INT,
    PATH,
    STR,
    URL,
    ConfiguredBy,
    Fit,
    Meta,
    PathStr,
    Record,
    Scalar,
    UrlStr,
    conforms,
    describe,
    fit,
    from_annotation,
    type_to_dict,
)
from talkpipe.util.doc_extraction import extract_function_info

TEXT = 'INPUT FROM echo[data="x"]'
LISTED = TEXT + " | listFiles"
READ = LISTED + " | readFile"
FEED = 'INPUT FROM rss[url="https://example.com/feed"]'


def suggestion(upstream, name):
    """The candidate ``name`` after ``upstream``; None when it cannot follow."""
    found = [c for c in catalog.can_follow(upstream) if c.name == name]
    assert len(found) <= 1
    return found[0] if found else None


def test_a_path_string_is_a_str_with_a_format():
    assert from_annotation(PathStr) == PATH == Scalar(str, "path")
    assert from_annotation(UrlStr) == URL
    assert from_annotation(Annotated[PathStr, "Where the file is"]) == PATH
    assert from_annotation(str) == STR != PATH
    assert describe(PATH) == "path"
    assert describe(URL) == "url"
    assert type_to_dict(PATH) == {
        "text": "path",
        "kind": "scalar",
        "type": "str",
        "format": "path",
    }
    assert "format" not in type_to_dict(STR)


def test_a_format_never_makes_a_fit_fail():
    # a path is a string; a string may be a path, which is not known
    assert fit(STR, PATH) is Fit.MAYBE
    assert fit(STR, URL) is Fit.MAYBE
    assert fit(PATH, STR) is Fit.YES
    assert fit(PATH, PATH) is Fit.YES
    # a path where a web address is wanted is only doubtful
    assert fit(PATH, URL) is Fit.MAYBE
    assert fit(URL, PATH) is Fit.MAYBE
    # the values are ordinary strings
    # a number or a record is never a path, though a str may be made into one
    as_path = from_annotation(PathStr | Path)
    assert fit(INT, as_path) is Fit.NO
    assert fit(from_annotation(ExtractionResult), from_annotation(Path)) is Fit.NO
    assert fit(STR, from_annotation(Path)) is Fit.MAYBE
    assert conforms("docs/a.md", PATH)
    assert not conforms(3, PATH)


def test_models_and_typed_dicts_carry_the_format():
    class Page(BaseModel):
        file: Annotated[PathStr, "Where it was saved", Meta()]
        address: UrlStr
        text: str

    class Row(TypedDict):
        file: PathStr

    page = from_annotation(Page)
    assert isinstance(page, Record)
    assert page.fields["file"].type == PATH
    assert page.fields["file"].description == "Where it was saved"
    assert page.fields["address"].type == URL
    assert page.fields["text"].type == STR
    assert from_annotation(Row).fields["file"].type == PATH
    # pydantic treats it as the str it is
    made = Page(file="a.txt", address="https://example.com", text="t")
    assert type(made.file) is str
    assert Page.model_json_schema()["properties"]["file"]["type"] == "string"


def test_the_built_in_file_components_say_path(tmp_path):
    assert catalog.emitted_type(LISTED) == PATH
    assert catalog.emitted_type(READ).fields["source"].type == PATH
    assert catalog.emitted_type(FEED).fields["link"].type == URL
    for name in ("readFile", "readtxt", "readcsv", "readpdf", "readJsonl"):
        assert "path" in catalog.signature_of(name).requires_text(), name
    assert "url" in catalog.signature_of("downloadURL").requires_text()

    # what is emitted is still a plain str, and so is the field
    (tmp_path / "a.txt").write_text("hello")
    script = f'INPUT FROM echo[data="{tmp_path}/*.txt"] | listFiles'
    paths = compile_script(script).as_function()()
    assert [type(p) for p in paths] == [str]
    read = compile_script(script + " | readFile").as_function()()
    assert isinstance(read[0], ExtractionResult)
    assert type(read[0].source) is str


def test_a_reader_is_pointed_at_the_path_field_not_the_text():
    assert suggestion(READ, "readcsv").params == {"field": "source"}
    assert suggestion(READ, "readFile").params == {"field": "source"}
    # prose is still what a model is given
    assert suggestion(READ, "llmPrompt").params == {"field": "content"}
    assert suggestion(FEED, "downloadURL").params == {"field": "link"}
    assert suggestion(FEED, "llmPrompt").params == {"field": "summary"}
    # nothing in a feed entry is a path: no guess is made, so a file
    # reader does not follow a feed
    assert suggestion(FEED, "readcsv") is None
    assert suggestion(FEED, "readFile") is None
    # a path on its own needs no pointing at
    assert suggestion(LISTED, "readFile").params == {}
    assert suggestion(LISTED, "readFile").fit == "yes"
    assert suggestion(LISTED, "downloadURL").fit == "possible"
    # a string that is not known to be a path may be one
    assert suggestion(TEXT, "readFile").fit == "possible"
    assert suggestion(TEXT, "downloadURL").fit == "possible"
    assert suggestion(TEXT, "loadImage").fit == "possible"
    # ...and that is never reported when a script is compiled
    assert not [
        d for d in _diagnostics(TEXT + " | readFile") if d.severity == "mismatch"
    ]


def test_cast_says_a_string_is_a_path_or_a_web_address():
    for name, kind in (("path", PATH), ("url", URL), ("link", URL)):
        cast = f'{TEXT} | cast[cast_type="{name}"]'
        assert catalog.emitted_type(cast) == kind
        assert compile_script(cast).as_function()() == ["x"]
    # the value becomes a string, whatever it was
    assert compile_script(
        'INPUT FROM echo[data="7"] | cast[cast_type="int"] | cast[cast_type="path"]'
    ).as_function()() == ["7"]
    as_path = TEXT + ' | cast[cast_type="path"]'
    assert suggestion(as_path, "readFile").fit == "yes"
    assert suggestion(as_path, "readFile").specific
    assert suggestion(as_path, "downloadURL").fit == "possible"
    as_link = TEXT + ' | cast[cast_type="link"]'
    assert suggestion(as_link, "downloadURL").specific
    assert not _diagnostics(as_path + " | readFile")
    with pytest.raises(CompileError, match="did you mean 'path'"):
        compile_script(TEXT + ' | cast[cast_type="pathh"]')


def test_a_candidate_says_whether_it_asks_for_what_arrives():
    after_text = {c.name: c for c in catalog.can_follow(TEXT)}
    # asks for a string
    assert after_text["splitText"].specific
    assert after_text["regexReplace"].specific
    # takes anything
    assert after_text["print"].fit == "yes"
    assert not after_text["print"].specific
    assert not after_text["firstN"].specific
    # doubtful ones are not "made for this"
    assert not after_text["readFile"].specific
    assert after_text["splitText"].to_dict()["specific"] is True
    # those that ask for it are listed first
    names = [c.name for c in catalog.can_follow(TEXT) if c.fit == "yes"]
    assert names.index("splitText") < names.index("print")
    after_file = {c.name: c for c in catalog.can_follow(READ)}
    assert after_file["splitText"].specific  # pointed at the content field
    assert after_file["deleteFile"].specific


def test_segments_that_read_a_path_field_say_so():
    assert suggestion(READ, "deleteFile").fit == "yes"
    assert suggestion(READ, "deleteFile").params == {}  # "source" is its default
    # a str has no field to look in
    assert suggestion(LISTED, "deleteFile") is None
    assert suggestion(LISTED, "fileExistsFilter") is None
    signature = catalog.signature_of("fileExistsFilter", path_field="source")
    assert not [d for d in _check(READ, signature) if d.severity == "mismatch"]


def _diagnostics(script):
    """What the type check says of the last step of ``script``."""
    upstream, name = script.rsplit(" | ", 1)
    return _check(upstream, catalog.signature_of(name))


def _check(upstream, signature):
    from talkpipe.pipe.signature import check

    return check(catalog.emitted_type(upstream), signature.io, signature.name)


def parameters(name):
    for item in reference.analyze_registered_items():
        if name in [n.strip() for n in item.chatterlang_name.split(",")]:
            return {p.name: p for p in item.parameters}
    raise AssertionError(name)


def test_a_parameter_says_which_setting_fills_it_in():
    def plain(
        items,
        model: Annotated[str | None, "The model", ConfiguredBy("default_model_name")],
        other: Annotated[str, "Something else"] = "x",
        bare: int = 1,
    ):
        pass

    found = {p.name: p for p in extract_function_info(plain)["parameters"]}
    assert found["model"].configured_by == "default_model_name"
    assert found["model"].description == "The model"
    assert found["model"].annotation == "str | None"
    assert found["other"].configured_by == ""
    assert found["bare"].configured_by == ""


def test_the_built_in_components_name_their_settings():
    prompt = parameters("llmPrompt")
    assert prompt["model"].configured_by == "default_model_name"
    assert prompt["source"].configured_by == "default_model_source"
    assert prompt["system_prompt"].configured_by == ""
    embed = parameters("llmEmbed")
    assert embed["model"].configured_by == "default_embedding_model_name"
    rag = parameters("ragToText")
    assert rag["completion_model"].configured_by == "default_model_name"
    assert rag["embedding_source"].configured_by == "default_embedding_model_source"
    # a module with string annotations
    assert parameters("llmVisionPrompt")["model"].configured_by == "default_model_name"
    assert parameters("readEmail")["password"].configured_by == "email_password"
    assert prompt["timeout"].configured_by == "llm_timeout"
    assert prompt["timeout"].configured_default == "120.0"
    assert prompt["model"].configured_default == ""
    assert parameters("mongoInsert")["timeout"].configured_default == "30.0"
    assert parameters("readEmail")["timeout"].configured_by == "email_timeout"
    send = parameters("sendEmail")
    assert send["sender_email"].configured_by == "sender_email"
    assert send["recipient_email"].configured_by == "recipient_email"
    assert send["timeout"].configured_by == "email_timeout"
    assert parameters("rss")["url"].configured_by == "rss_url"
    # only a parameter that may be left out: a required one is not filled in
    for item in reference.analyze_registered_items():
        for p in item.parameters:
            assert not (p.required and p.configured_by), (item.chatterlang_name, p.name)
