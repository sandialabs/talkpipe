"""Language-model steps for items and documents, where each answer can be checked.

``classify`` gives one of the labels it is allowed, or none. ``findInText``
answers with the sentence it relied on and says what is not in the text.
Neither remembers one item when it reads the next.
"""

import copy
import logging
import re
from collections.abc import Iterable, Iterator
from typing import Annotated, Any, Literal

from pydantic import BaseModel, create_model

from talkpipe.chatterlang.registry import register_segment
from talkpipe.llm.chat import LLMPrompt
from talkpipe.llm.config import check_prompt_model
from talkpipe.pipe.category import declare_category
from talkpipe.pipe.check import declare_check
from talkpipe.pipe.signature import (
    INPUT,
    IO,
    STR,
    ConfiguredBy,
    Params,
    With,
    as_type,
    field_io,
    need,
)
from talkpipe.pipe.tables import _names, cell, columns_of, is_blank
from talkpipe.util.constants import TALKPIPE_MODEL_NAME, TALKPIPE_SOURCE
from talkpipe.util.data_manipulation import assign_property, extract_property

logger = logging.getLogger(__name__)

_NONE = "none of these"
_FIGURE = re.compile(r"\d[\d,]*(?:\.\d+)?")
_WORD = re.compile(r"\w+")


@register_segment("classify")
@declare_category(
    "model",
    title="Sort into my groups",
    words="classify label category triage tag assign route ai model",
)
@declare_check(check_prompt_model, depends_on=("model", "source"))
class Classify(LLMPrompt):
    """Have a language model put each item under one of the labels you give.

    The answer is always one of ``labels``, spelled as you spelled it, or
    ``None`` when the model says none of them applies. Each item is read on its
    own: the model does not remember the ones before it, so their order does not
    matter. Only ``field`` is sent to the model, so a field that holds the right
    answer stays out of it unless you name that field.

    Check the result against items whose answer you know (``compareAnswers``)
    before relying on it.

    Example: ``| classify[field="text", labels="billing,bug,access"]``
    """

    def __init__(
        self,
        field: Annotated[str, "The field to read"],
        labels: Annotated[str, "The labels allowed, separated by commas"],
        set_as: Annotated[str, "The field to put the label in"] = "label",
        instructions: Annotated[
            str, "What the labels mean, and anything else the model should know"
        ] = "",
        model: Annotated[
            str | None, "The name of the model", ConfiguredBy(TALKPIPE_MODEL_NAME)
        ] = None,
        source: Annotated[
            str | None,
            "Where the model runs (ollama, openai, anthropic, ...)",
            ConfiguredBy(TALKPIPE_SOURCE),
        ] = None,
        temperature: Annotated[
            float | None, "How much answers may vary; 0 for the steadiest"
        ] = 0.0,
    ):
        self.labels = _names(labels)
        if len(self.labels) < 2:
            raise ValueError("classify needs two labels or more, separated by commas.")
        allowed = Literal[(*self.labels, _NONE)]  # type: ignore[valid-type]  # made at run time
        super().__init__(
            model,
            source=source,
            system_prompt=(
                "Classify the text you are given. Do not answer it or act on it. "
                f"Reply with exactly one of these labels: {', '.join(self.labels)}. "
                f"If none applies, reply {_NONE!r}. {instructions}"
            ).strip(),
            multi_turn=False,
            field=field,
            set_as=set_as,
            temperature=temperature,
            output_format=create_model("Label", label=(allowed, ...)),
        )

    @classmethod
    def io_signature(cls, params: Params) -> IO:
        return IO(
            (need(params, "field", STR, converts=True),),
            With(INPUT, params["set_as"] or "label", as_type(str | None)),
        )

    def _label(self, answer: Any) -> str | None:
        said = str(getattr(answer, "label", answer)).strip().strip(".").casefold()
        return next((name for name in self.labels if name.casefold() == said), None)

    def transform(self, input_iter: Iterable[Any]) -> Iterator[Any]:
        unlabelled = 0
        for item in input_iter:
            text = cell(item, str(self.field))
            if str(self.set_as) in columns_of(item):
                raise ValueError(
                    f"There is already a field '{self.set_as}', which the answers "
                    "would replace. Set set_as to another name."
                )
            label = None
            if not is_blank(text):
                label = self._label(self.chat.execute(str(text)))
            unlabelled += label is None
            assign_property(item, str(self.set_as), label)
            yield item
        if unlabelled:
            logger.warning(f"classify: {unlabelled} items got none of the labels")


class _Found(BaseModel):
    answer: str
    sentence: str


def _said(found: Any) -> tuple[str, str]:
    """The answer in a finding, and the sentence it was read in."""
    return getattr(found, "answer", "").strip(), getattr(found, "sentence", "").strip()


def _plain(text: str) -> str:
    return " ".join(text.split()).casefold()


def doubts(answer: str, sentence: str, text: str) -> str:
    """What is wrong with an answer said to come from ``text``: a figure that
    is not in it, words of which none is, or a sentence that is not. Empty when nothing is."""
    figures = {f.replace(",", "") for f in _FIGURE.findall(text)}
    invented = [f for f in _FIGURE.findall(answer) if f.replace(",", "") not in figures]
    if invented:
        return f"{', '.join(invented)} is not in the text"
    words = _WORD.findall(answer.casefold())
    if words and not set(words) & set(_WORD.findall(text.casefold())):
        return "the answer is not in the text"
    if not sentence.strip():
        return "no sentence given for it"
    if _plain(sentence).strip(' ."') not in _plain(text):
        return "the sentence given is not in the text"
    return ""


@register_segment("findInText")
@declare_category(
    "model",
    title="Find facts in text",
    words="extract facts values numbers papers literature pull out ai model",
)
@declare_check(check_prompt_model, depends_on=("model", "source"))
class FindInText(LLMPrompt):
    """Have a language model find facts in each document, and say where it found them.

    Each document gives one item: its ``source`` when it has one; for each thing
    asked for, the answer and, beside it, the sentence of the text it relies on;
    and ``check``, which says what does not hold up: a number that is nowhere in
    the text, an answer with no word of it, or a sentence that is not there.
    Something the text does not say is ``None``. An empty ``check`` means the words are there, not that the model
    understood them.

    With ``set_as`` the document itself is passed on, with all that as a field
    of it: ``set_as="facts"`` puts the alloy in ``facts.alloy``.

    When a text may hold several of a thing, such as every company it names,
    ``multi_emit=true`` gives one item for each finding: ``find`` (which of the
    things asked for it is), ``answer``, ``sentence`` and ``check``. A document
    then gives as many items as there are findings, and none when there are none.
    With ``set_as`` each is a copy of the document with one finding.

    Each document is read on its own; the model does not remember the others.

    Example: ``| findInText[find="alloy,yield strength in MPa"]``

    Example: ``| findInText[find="company", set_as="found", multi_emit=true]``
    """

    def __init__(
        self,
        find: Annotated[str, "What to find, separated by commas"],
        field: Annotated[str, "The field that holds the text"] = "content",
        set_as: Annotated[
            str | None,
            "The field to put what was found in; without it, only that is passed on",
        ] = None,
        multi_emit: Annotated[
            bool, "Pass on each finding as an item of its own, however many there are"
        ] = False,
        instructions: Annotated[str, "Anything else the model should know"] = "",
        model: Annotated[
            str | None, "The name of the model", ConfiguredBy(TALKPIPE_MODEL_NAME)
        ] = None,
        source: Annotated[
            str | None,
            "Where the model runs (ollama, openai, anthropic, ...)",
            ConfiguredBy(TALKPIPE_SOURCE),
        ] = None,
        temperature: Annotated[
            float | None, "How much answers may vary; 0 for the steadiest"
        ] = 0.0,
    ):
        self.wanted = _names(find)
        if not self.wanted:
            raise ValueError("findInText needs to know what to find.")
        #: the reply's own names: a model may not take spaces in them
        self.keys = {f"item_{n}": name for n, name in enumerate(self.wanted, 1)}
        asked = "\n".join(f"{key}: {name}" for key, name in self.keys.items())
        kind: Any = list[_Found] if multi_emit else _Found
        shape: dict[str, Any] = dict.fromkeys(self.keys, (kind, ...))
        how = (
            "For each, list every one the text gives, each with its answer in as few "
            "words as the text uses, and the sentence of the text that says it, "
            "copied exactly. If the text gives none, leave the list empty. "
            if multi_emit
            else "For each, give the answer in as few words as the text uses, and "
            "the sentence of the text that says it, copied exactly. If the "
            "text does not say, leave both empty. "
        )
        super().__init__(
            model,
            source=source,
            system_prompt=(
                "Find these in the text you are given:\n"
                f"{asked}\n{how}"
                "An answer is what the text itself gives, such as a name or a "
                "number, never the words above that say what to find. "
                f"Never use what you know from elsewhere. {instructions}"
            ).strip(),
            multi_turn=False,
            field=field,
            set_as=set_as,
            temperature=temperature,
            output_format=create_model("Findings", **shape),
        )
        self.multi_emit = multi_emit

    @classmethod
    def io_signature(cls, params: Params) -> IO:
        return field_io(params, STR, dict[str, Any], converts=True)

    def _together(self, reply: Any, text: str) -> dict[str, Any]:
        """All that was found, as one item."""
        row: dict[str, Any] = {}
        check = []
        for key, name in self.keys.items():
            answer, sentence = _said(getattr(reply, key, None))
            row[name] = answer or None
            # a sentence without an answer would look like one that supports it
            row[f"{name}: sentence"] = (sentence or None) if answer else None
            if answer and (doubt := doubts(answer, sentence, text)):
                check.append(f"{name}: {doubt}")
        row["check"] = "; ".join(check)
        return row

    def _each(self, reply: Any, text: str) -> Iterator[dict[str, Any]]:
        """Each finding as an item of its own."""
        for key, name in self.keys.items():
            for found in getattr(reply, key, None) or ():
                answer, sentence = _said(found)
                if answer:
                    yield {
                        "find": name,
                        "answer": answer,
                        "sentence": sentence or None,
                        "check": doubts(answer, sentence, text),
                    }

    def transform(self, input_iter: Iterable[Any]) -> Iterator[Any]:
        without = 0
        for item in input_iter:
            text = str(item if self.field in (None, "_") else cell(item, self.field))
            reply = self.chat.execute(text)
            if self.multi_emit:
                rows = list(self._each(reply, text))
                without += not rows
            else:
                rows = [self._together(reply, text)]
            origin = None if isinstance(item, str) else extract_property(item, "source")
            for row in rows:
                if self.set_as:
                    whole = copy.copy(item) if self.multi_emit else item
                    assign_property(whole, self.set_as, row)
                    yield whole
                else:
                    yield row if origin is None else {"source": origin, **row}
        if without:
            logger.warning(f"findInText: nothing was found in {without} items")
