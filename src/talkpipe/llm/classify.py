"""``classify``: a language model gives each item one of the labels it is allowed, or none."""

import logging
from collections.abc import Iterable, Iterator
from typing import Annotated, Any, Literal

from pydantic import create_model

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
    need,
)
from talkpipe.pipe.values import _names, cell, columns_of, is_blank
from talkpipe.util.constants import TALKPIPE_MODEL_NAME, TALKPIPE_SOURCE
from talkpipe.util.data_manipulation import assign_property

logger = logging.getLogger(__name__)

_NONE = "none of these"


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
            logger.warning(f"classify: items that got none of the labels: {unlabelled}")
