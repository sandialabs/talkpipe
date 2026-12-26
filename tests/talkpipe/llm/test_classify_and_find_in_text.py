"""classify and findInText: each answer can be checked."""

from types import SimpleNamespace
from typing import ClassVar

import pytest

from talkpipe import catalog
from talkpipe.chatterlang import compile
from talkpipe.data.extraction import ExtractionResult
from talkpipe.llm.classify import Classify
from talkpipe.llm.config import registerPromptAdapter
from talkpipe.llm.find_in_text import FindInText, doubts
from talkpipe.util.data_manipulation import extract_property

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
    assert "items that got none of the labels: 1" in caplog.text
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


def test_what_is_found_can_be_put_on_the_document(scripted):
    scripted.replies = [SimpleNamespace(item_1=found("316L", "We tested 316L."))]
    document = {"content": TEXT, "source": "p.txt"}
    (out,) = FindInText(find="alloy", set_as="facts", **MODEL)([document])
    assert (out["content"], out["source"]) == (TEXT, "p.txt")
    assert out["facts"] == {
        "alloy": "316L",
        "alloy: sentence": "We tested 316L.",
        "check": "",
    }


def test_each_finding_can_be_an_item_of_its_own(scripted, caplog):
    several = SimpleNamespace(
        item_1=[found("316L", "We tested 316L."), found("304", "We tested 316L.")],
        item_2=[found("ductile", "It is ductile."), found()],
    )
    nothing = SimpleNamespace(item_1=[], item_2=[])
    scripted.replies = [several, nothing]
    documents = [{"content": TEXT, "source": s} for s in ("p.txt", "q.txt")]
    step = FindInText(find="alloy,property", multi_emit=True, **MODEL)
    out = list(step(documents))
    assert [(r["source"], r["find"], r["answer"]) for r in out] == [
        ("p.txt", "alloy", "316L"),
        ("p.txt", "alloy", "304"),
        ("p.txt", "property", "ductile"),
    ]
    assert [r["check"] for r in out] == ["", "304 is not in the text", ""]
    assert "items in which nothing was found: 1" in caplog.text
    schema = scripted.made["output_format"].model_json_schema()
    assert schema["properties"]["item_1"]["type"] == "array"


@pytest.mark.parametrize("extracted", [True, False])
def test_each_finding_comes_with_its_own_copy_of_the_document(scripted, extracted):
    scripted.replies = [SimpleNamespace(item_1=[found("tested"), found("ductile")])]
    document = {"content": TEXT, "source": "p.txt"}
    if extracted:
        document = ExtractionResult(**document, id="1", title="p")
    step = FindInText(find="word", set_as="found", multi_emit=True, **MODEL)
    one, two = step([document])
    assert extract_property(one, "found.answer") == "tested"
    assert extract_property(two, "found.answer") == "ductile"
    assert extract_property(two, "content") == TEXT


def test_the_script_form_and_the_declared_types(scripted):
    scripted.replies = [SimpleNamespace(item_1=[found("tested"), found("ductile")])]
    script = (
        '| findInText[find="word", field="_", multi_emit=true, model="m", '
        'source="scripted"] | extractProperty[property="answer"]'
    )
    assert compile(script).as_function()([TEXT]) == ["tested", "ductile"]
    declared = catalog.can_follow('| findInText[find="a", set_as="facts"]')
    assert "keepWhere" in {c.name for c in declared}


@pytest.mark.parametrize(
    ("answer", "sentence", "doubt"),
    [
        ("1250 MPa", "The yield  strength reached 1,250 MPa", ""),
        ("304", "We tested 316L.", "304 is not in the text"),
        ("25", "The yield strength reached 1,250 MPa.", "25 is not in the text"),
        ("ductile", "It is brittle.", "the sentence given is not in the text"),
        ("ductile", "", "no sentence given for it"),
        ("alloy", "We tested 316L.", "the answer is not in the text"),
    ],
)
def test_doubts(answer, sentence, doubt):
    assert doubts(answer, sentence, TEXT) == doubt


def test_nothing_is_asked_about_an_empty_text(scripted):
    scripted.replies = []  # a call would fail
    [row] = FindInText(find="company", field="text", **MODEL)([{"text": " \n"}])
    assert row["company"] is None
    assert not scripted.asked


def test_a_figure_written_without_its_comma_is_in_the_text():
    said = "The yield strength reached 1,250 MPa."
    assert doubts("1250", said, TEXT) == ""
    assert doubts("1260", said, TEXT) == "1260 is not in the text"
