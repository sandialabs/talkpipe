"""What can be put in front of a segment (``catalog.can_precede``)."""

import pytest

from talkpipe import catalog


def before(name, **params):
    return {(c.kind, c.name): c for c in catalog.can_precede(name, **params)}


def test_what_emits_the_paths_a_reader_needs():
    found = before("readFile")
    lister = found[("segment", "listFiles")]
    assert lister.fit == "yes"
    assert lister.specific
    assert lister.to_dict()["kind"] == "segment"
    # a plain string may be a path
    echo = found[("source", "echo")]
    assert (echo.fit, echo.specific, echo.kind) == ("possible", False, "source")
    # numbers and feed entries are not paths: left out
    assert ("source", "range") not in found
    assert ("source", "rss") not in found
    # those that emit what is asked for come first
    names = [c.name for c in catalog.can_precede("readFile")]
    assert names.index("listFiles") < names.index("echo")


def test_the_step_is_pointed_at_the_right_field_unless_it_was_told():
    # a feed entry's link is the web address a download needs
    assert before("downloadURL")[("source", "rss")].specific
    # told to read the title, it is no longer known to get an address
    told = before("downloadURL", field="title")[("source", "rss")]
    assert (told.fit, told.specific) == ("possible", False)
    # a vector search needs the vector an embedding adds
    assert before("searchLanceDB")[("segment", "llmEmbed")].specific
    assert ("source", "echo") not in before("searchLanceDB")


def test_what_cannot_be_judged_is_unknown():
    found = before("readFile")
    # what a pass-through emits depends on what it is given
    assert found[("segment", "print")].fit == "unknown"
    assert "depends on what it is given" in found[("segment", "print")].note
    assert ("segment", "print") not in {
        (c.kind, c.name) for c in catalog.can_precede("readFile", include_unknown=False)
    }
    # a segment that declares nothing rules nothing out
    assert {c.fit for c in catalog.can_precede("lambda", expression="item")} == {
        "unknown"
    }


def test_a_segment_that_takes_anything_is_not_asked_for_anything():
    found = before("print")
    assert found[("source", "echo")].fit == "yes"
    assert not found[("source", "echo")].specific


def test_only_a_registered_segment_has_something_before_it():
    with pytest.raises(KeyError):
        catalog.can_precede("noSuchSegment")
    with pytest.raises(KeyError):
        catalog.can_precede("echo")  # a source


def test_a_source_requires_nothing():
    # a source takes no input; a segment with no requirement takes anything
    assert catalog.signature_of("echo", "source").requires_text() == "nothing"
    assert catalog.signature_of("print").requires_text() == "anything"


def test_a_segment_that_converts_its_input_is_made_for_what_it_converts_to():
    # llmPrompt calls str() on its item: text is what it is for
    prompt = catalog.signature_of("llmPrompt")
    assert prompt.io.requires[0].converts
    assert prompt.requires_text() == "str (anything is converted)"
    assert prompt.to_dict()["input"][0]["converts"] is True
    found = before("llmPrompt")
    assert found[("source", "prompt")].specific
    assert found[("source", "echo")].specific
    assert found[("segment", "readFile")].specific  # pointed at its text
    # numbers are taken too, and nothing is a mismatch
    numbers = found[("source", "range")]
    assert (numbers.fit, numbers.specific) == ("yes", False)
    after_text = {c.name: c for c in catalog.can_follow('INPUT FROM echo[data="x"]')}
    assert after_text["llmPrompt"].specific
    assert after_text["llmEmbed"].specific
    after_numbers = {
        c.name: c for c in catalog.can_follow("INPUT FROM range[lower=0, upper=2]")
    }
    assert (after_numbers["llmPrompt"].fit, after_numbers["llmPrompt"].specific) == (
        "yes",
        False,
    )
    # it is still pointed at the text of a fielded item
    read = 'INPUT FROM echo[data="x"] | listFiles | readFile'
    after_file = {c.name: c for c in catalog.can_follow(read)}
    assert after_file["llmPrompt"].params == {"field": "content"}
