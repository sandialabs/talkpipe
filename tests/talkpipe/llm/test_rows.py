"""classify and findInText: each answer can be checked."""

from types import SimpleNamespace
from typing import ClassVar

import pytest

from talkpipe.data.extraction import ExtractionResult
from talkpipe.llm.config import registerPromptAdapter
from talkpipe.llm.rows import Classify, FindInText, doubts

TEXT = "We tested 316L. The yield strength reached 1,250 MPa. It is ductile."


class Scripted:
    """Answers from a list, and keeps what it was made with and asked."""

    replies: ClassVar[list] = []
    made: ClassVar[dict] = {}
    asked: ClassVar[list] = []

    def __init__(self, model, **options):
        Scripted.made = options

    def execute(self, prompt):
        Scripted.asked.append(prompt)
        return Scripted.replies.pop(0)


@pytest.fixture
def scripted():
    registerPromptAdapter("scripted", Scripted)
    Scripted.asked = []
    return Scripted


MODEL = {"model": "m", "source": "scripted"}


def test_a_label_is_one_of_those_given_or_none(scripted, caplog):
    scripted.replies = [
        SimpleNamespace(label="Bug"),
        SimpleNamespace(label="none of these"),
        "billing.",
    ]
    rows = [{"text": t, "answer": "secret"} for t in ("a", "b", "c")]
    out = list(Classify(field="text", labels="billing, bug", **MODEL)(rows))
    assert [r["label"] for r in out] == ["bug", None, "billing"]
    assert "1 items got none of the labels" in caplog.text
    # only the column named is sent, and nothing is remembered between rows
    assert scripted.asked == ["a", "b", "c"]
    assert scripted.made["multi_turn"] is False
    assert scripted.made["temperature"] == 0.0


def test_the_model_can_only_reply_with_a_label(scripted):
    Classify(field="text", labels="billing,bug", **MODEL)
    schema = scripted.made["output_format"].model_json_schema()
    assert schema["properties"]["label"]["enum"] == ["billing", "bug", "none of these"]


def test_an_empty_cell_is_not_sent_to_the_model(scripted):
    out = list(Classify(field="t", labels="a,b", set_as="x", **MODEL)([{"t": " "}]))
    assert out == [{"t": " ", "x": None}]
    assert scripted.asked == []


def test_one_label_is_not_a_choice():
    with pytest.raises(ValueError, match="two labels"):
        Classify(field="t", labels="a", **MODEL)


def test_a_missing_column_stops_the_run(scripted):
    with pytest.raises(ValueError, match="no field 'body'"):
        list(Classify(field="body", labels="a,b", **MODEL)([{"t": "x"}]))


def found(answer="", sentence=""):
    return SimpleNamespace(answer=answer, sentence=sentence)


def test_facts_come_with_their_sentence_and_what_does_not_hold_up(scripted):
    scripted.replies = [
        SimpleNamespace(
            item_1=found("316L", "We tested 316L."),
            item_2=found("310 MPa", "The yield strength reached 1,250 MPa."),
            item_3=found(),
        )
    ]
    document = ExtractionResult(content=TEXT, source="p.txt", id="1", title="p")
    (row,) = FindInText(find="alloy,yield strength,hardness", **MODEL)([document])
    assert row == {
        "source": "p.txt",
        "alloy": "316L",
        "alloy: sentence": "We tested 316L.",
        "yield strength": "310 MPa",
        "yield strength: sentence": "The yield strength reached 1,250 MPa.",
        "hardness": None,
        "hardness: sentence": None,
        "check": "yield strength: 310 is not in the text",
    }


@pytest.mark.parametrize(
    ("answer", "sentence", "doubt"),
    [
        ("1250 MPa", "The yield  strength reached 1,250 MPa", ""),
        ("304", "We tested 316L.", "304 is not in the text"),
        ("25", "The yield strength reached 1,250 MPa.", "25 is not in the text"),
        ("ductile", "It is brittle.", "the sentence given is not in the text"),
        ("ductile", "", "no sentence given for it"),
    ],
)
def test_doubts(answer, sentence, doubt):
    assert doubts(answer, sentence, TEXT) == doubt
