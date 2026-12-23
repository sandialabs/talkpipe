"""Vision LLM segment for multimodal prompts."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Iterator
from typing import Annotated, Any

from talkpipe.chatterlang.registry import register_segment
from talkpipe.pipe.category import declare_category
from talkpipe.pipe.check import declare_check
from talkpipe.pipe.core import AbstractSegment
from talkpipe.pipe.signature import (
    INPUT,
    IO,
    STR,
    Assigns,
    ConfiguredBy,
    Params,
    With,
    also_reads,
    declare_io,
    need,
)
from talkpipe.util.constants import TALKPIPE_MODEL_NAME, TALKPIPE_SOURCE
from talkpipe.util.data_manipulation import assign_property, extract_property

from .config import (
    check_prompt_model,
    getPromptAdapter,
    getPromptSources,
    resolve_source_and_model,
)
from .content import DEFAULT_VISION_PROMPT, user_turn_from_fields

logger = logging.getLogger(__name__)


def _vision_io(p: Params) -> IO:
    """Reads the image from ``image_field``; emits the answer or stores it."""
    image = need(p, "image_field")
    target = p["set_as"]
    if target:
        return IO((image, Assigns(target, "set_as")), With(INPUT, target, STR))
    return IO((image,), STR)


@register_segment("llmVisionPrompt")
@declare_category("model", title="Ask a model about a picture", words="image photo ai")
@declare_check(check_prompt_model, depends_on=("model", "source"))
@declare_io(also_reads(_vision_io, "context_field", "prompt_field", lenient=True))
class LLMVisionPrompt(AbstractSegment[Any, Any]):
    """Send a multimodal prompt (text plus image) to a vision-capable LLM.

    Reads context, prompt, and image fields from each input item and returns the
    model response. By default each item is handled independently (single-turn).
    """

    _path_params = ("image_field",)  # may be given as CONTENT in the pipe API

    def __init__(
        self,
        image_field: Annotated[
            str, "Item field containing the image path, URL, bytes, or ImageResult"
        ],
        model: Annotated[
            str | None,
            "The name of the model to chat with",
            ConfiguredBy(TALKPIPE_MODEL_NAME),
        ] = None,
        source: Annotated[
            str | None,
            "The source of the model (ollama, openai, or anthropic)",
            ConfiguredBy(TALKPIPE_SOURCE),
        ] = None,
        system_prompt: Annotated[
            str | None, "The system prompt for the model"
        ] = "You are a helpful assistant.",
        context_field: Annotated[
            str | None, "Optional item field for text context"
        ] = "",
        prompt: Annotated[
            str, "Fixed prompt when prompt_field is not used"
        ] = DEFAULT_VISION_PROMPT,
        prompt_field: Annotated[
            str | None, "Optional item field overriding the fixed prompt"
        ] = None,
        set_as: Annotated[
            str | None, "Field to store the response on the input item"
        ] = None,
        multi_turn: Annotated[
            bool, "Whether to retain conversation history between items"
        ] = False,
        temperature: Annotated[
            float | None, "The temperature to use for the model"
        ] = None,
        debug_messages: Annotated[
            bool, "Whether to log outbound LLM request messages"
        ] = False,
    ):
        super().__init__()
        source, model = resolve_source_and_model(source, model)
        if source not in getPromptSources():
            raise ValueError(
                f"Source '{source}' is not supported. "
                f"Supported sources are: {sorted(getPromptSources())}"
            )

        adapter_kwargs: dict[str, Any] = {
            "model": model,
            "system_prompt": system_prompt,
            "multi_turn": multi_turn,
            "temperature": temperature,
            "debug_messages": debug_messages,
        }
        self.chat = getPromptAdapter(source)(**adapter_kwargs)

        self.image_field = image_field
        self.context_field = context_field or ""
        self.prompt = prompt
        self.prompt_field = prompt_field
        self.set_as = set_as

    def _resolve_prompt(self, item: Any) -> str:
        if self.prompt_field:
            value = extract_property(item, self.prompt_field)
            if value is not None and str(value).strip():
                return str(value)
        return self.prompt

    def _resolve_context(self, item: Any) -> str | None:
        if not self.context_field:
            return None
        value = extract_property(item, self.context_field)
        if value is None or not str(value).strip():
            return None
        return str(value)

    def _resolve_image(self, item: Any) -> Any:
        value = extract_property(item, self.image_field)
        if value is None:
            raise ValueError(
                f"Image field '{self.image_field}' is missing or empty on item: {item!r}"
            )
        return value

    def transform(self, input_iter: Iterable[Any]) -> Iterator[Any]:
        for item in input_iter:
            user_turn = user_turn_from_fields(
                prompt=self._resolve_prompt(item),
                context=self._resolve_context(item),
                images=self._resolve_image(item),
            )
            response = self.chat.execute_turn(user_turn)
            if self.set_as is not None:
                assign_property(item, self.set_as, response)
                yield item
            else:
                yield response
