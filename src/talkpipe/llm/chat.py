"""Classes for chatting with models from different sources.

Contains an abstract class for a chat model plus the segments built on it.
The concrete provider adapters (Ollama, OpenAI, Anthropic, and the scripted
eliza fallback) live in talkpipe.llm.prompt_adapters and are selected by the
``source`` parameter; see talkpipe.llm.config for the registry.
"""

import inspect
import logging
from abc import abstractmethod
from collections.abc import Callable, Iterable, Iterator
from typing import Annotated, Any

from pydantic import BaseModel

from talkpipe.chatterlang.registry import register_segment
from talkpipe.pipe.category import declare_category
from talkpipe.pipe.check import declare_check
from talkpipe.pipe.core import AbstractSegment
from talkpipe.pipe.signature import (
    INPUT,
    IO,
    STR,
    ConfiguredBy,
    Content,
    Params,
    PathOf,
    field_io,
    from_annotation,
)
from talkpipe.util.constants import (
    DEFAULT_LLM_TIMEOUT,
    LLM_TIMEOUT,
    TALKPIPE_MODEL_NAME,
    TALKPIPE_SOURCE,
)
from talkpipe.util.data_manipulation import assign_property, extract_property

from .config import (
    check_prompt_model,
    getPromptAdapter,
    getPromptSources,
    resolve_source_and_model,
)
from .prompt_adapter_base import AbstractLLMPromptAdapter

logger = logging.getLogger(__name__)

#: What a field the item does not have reads as, to tell it from None.
_MISSING = object()

PROMPT_ADAPTER_COMPAT_KWARG_DEFAULTS = {
    "memory_mode": "full",
    "unsummarized_message_count": 6,
    # Controls memory token-budget compaction; not a credential.
    "context_token_trigger": None,  # nosec B105
    "memory_size": 512,
    "debug_messages": False,
}


@register_segment("llmPrompt")
@declare_category(
    "model",
    title="Ask a model",
    words="summarize translate explain rewrite prompt chat gpt llm ai question",
)
@declare_check(check_prompt_model, depends_on=("model", "source"))
class LLMPrompt(AbstractSegment[Any, Any]):
    """Send each item to a language model as a prompt and emit its reply.

    The chat is optionally multi-turn. system_prompt holds the instructions
    for the model (what to do with each item: summarize it, translate it, ...).
    Reads prompts from the input stream and emits responses from the llm.
    The model name and source can be specified in three different ways.  If
    explicitly included in the constructor, those values will be used.  If not,
    the values will be loaded from environment variables (TALKPIPE_default_model_name
    and TALKPIPE_default_model_source) or the configuration file (~/.talkpipe.toml).
    If none of those are set, an error will be raised.

    Sources are pluggable.  The "ollama," "openai," and "anthropic" adapters
    ship with TalkPipe, and additional sources can be registered at runtime
    via talkpipe.llm.config.registerPromptAdapter.  (An "eliza" source also
    exists, intended for testing only.)  If you specify "ollama," you can
    optionally set the TALKPIPE_OLLAMA_SERVER_URL environment variable (or
    OLLAMA_SERVER_URL in ~/.talkpipe.toml) to point to a different server.
    By default, ollama assumes localhost.

    Memory controls:
    - context_token_trigger controls when compaction triggers.
      - If context_token_trigger >= 1, it is treated as an approximate absolute token budget.
      - Values < 1 are ignored.
    - memory_mode controls how compaction is performed once it triggers.
      - full: no compaction
      - recent_only: keep only recent messages
      - summary_llm / summary_deterministic / summary_truncate: summarize older messages
    - unsummarized_message_count controls how many recent messages are kept verbatim during compaction.
      This is a message count, not a user+assistant turn-pair count.
    - memory_size controls the target max tokens for summaries created during compaction.

    Output cap:
    - max_tokens caps the tokens the model may generate per response. It is an
      output cap only: prompt tokens do not count. None (the default) leaves the
      backend default, so a model that never emits a stop token generates until
      its context window fills.
    - On reasoning/thinking models (Anthropic extended thinking, OpenAI reasoning
      models, Ollama thinking models) the thinking tokens count against it, so
      leave room for them.
    - A response cut off by the cap is returned truncated. In a guided-generation
      segment such as llmScore the truncated response fails schema validation
      rather than returning a partial result.
    - Adapters that generate nothing (eliza) or that predate the option ignore it.
    """

    _path_params = ("field",)  # may be given as CONTENT in the pipe API

    def __init__(
        self,
        model: Annotated[
            str | None,
            "The name of the model to chat with",
            ConfiguredBy(TALKPIPE_MODEL_NAME),
        ] = None,
        source: Annotated[
            str | None,
            "The source of the model (e.g. ollama, openai, or anthropic; pluggable via registerPromptAdapter)",
            ConfiguredBy(TALKPIPE_SOURCE),
        ] = None,
        system_prompt: Annotated[
            str | None, "The system prompt for the model"
        ] = "You are a helpful assistant.",
        multi_turn: Annotated[bool, "Whether the chat is multi-turn"] = True,
        pass_prompts: Annotated[
            bool, "Whether to pass the prompts through to the output"
        ] = False,
        field: Annotated[
            str | None, "The field in the input item containing the prompt"
        ] = None,
        set_as: Annotated[str | None, "The field to append the response to"] = None,
        temperature: Annotated[
            float | None, "The temperature to use for the model"
        ] = None,
        output_format: Annotated[
            type[BaseModel] | None, "A class used for guided generation"
        ] = None,
        role_map: Annotated[
            str | None, "Initial conversation context as 'role:message,role:message'"
        ] = None,
        memory_mode: Annotated[
            str,
            "Memory behavior: full, recent_only, summary_llm, summary_deterministic, or summary_truncate",
        ] = "full",
        unsummarized_message_count: Annotated[
            int, "Recent message count kept out of summary compaction"
        ] = 6,
        context_token_trigger: Annotated[
            float | None,
            "Approximate context-token trigger for rolling memory compaction (values < 1 are ignored)",
        ] = None,
        memory_size: Annotated[
            int, "Target max tokens for generated summary memory"
        ] = 512,
        debug_messages: Annotated[
            bool, "Whether to log outbound LLM request messages"
        ] = False,
        timeout: Annotated[
            float | None,
            "Request timeout in seconds for the model server; defaults to the llm_timeout config value (120 if unset)",
            ConfiguredBy(LLM_TIMEOUT, DEFAULT_LLM_TIMEOUT),
        ] = None,
        max_tokens: Annotated[
            int | None,
            "Maximum tokens the model may generate per response (output only; prompt tokens do not count). None leaves the backend default.",
        ] = None,
    ):
        super().__init__()
        logger.debug(f"Initializing LLMPrompt with name={model}, source={source}")
        # Neither failure logs: the message is carried by the exception, which
        # the CLI and the workbench both surface, so logging it as well only
        # prints it twice.
        source, model = resolve_source_and_model(source, model)
        logger.debug(f"Resolved model name={model}, source={source}")

        if source not in getPromptSources():
            raise ValueError(
                f"Source '{source}' is not supported. "
                f"Supported sources are: {sorted(getPromptSources())}"
            )

        logger.debug(f"Creating chat model with name: {model}")
        adapter_kwargs = {
            "model": model,
            # Always pass system_prompt, even if None, so the adapter can handle it correctly.
            "system_prompt": system_prompt,
            "multi_turn": multi_turn,
            "temperature": temperature,
            "output_format": output_format,
            "role_map": role_map,
            "memory_mode": memory_mode,
            "unsummarized_message_count": unsummarized_message_count,
            "context_token_trigger": context_token_trigger,
            "memory_size": memory_size,
            "debug_messages": debug_messages,
            "timeout": timeout,
            "max_tokens": max_tokens,
        }
        self.chat = self._create_prompt_adapter(
            getPromptAdapter(source), source, adapter_kwargs
        )

        self.pass_prompts = pass_prompts
        self.field = field
        self.set_as = set_as

    def _create_prompt_adapter(
        self,
        adapter_cls: Callable[..., AbstractLLMPromptAdapter],
        source: str,
        adapter_kwargs: dict[str, Any],
    ) -> AbstractLLMPromptAdapter:
        accepted_kwargs = self._supported_adapter_kwargs(adapter_cls, adapter_kwargs)
        # Adapters with no network call (eliza) or third-party adapters that
        # predate the option take no ``timeout``: drop it when unset, refuse
        # loudly when the user asked for one so it is never silently ignored.
        if "timeout" in adapter_kwargs and "timeout" not in accepted_kwargs:
            if adapter_kwargs["timeout"] is not None:
                raise ValueError(
                    f"Prompt adapter '{source}' does not accept a timeout; "
                    "remove the timeout option or update the adapter."
                )
            adapter_kwargs = {k: v for k, v in adapter_kwargs.items() if k != "timeout"}
        # ``max_tokens`` is dropped for such adapters even when set: eliza
        # generates nothing to cap, so the option is harmless there.
        if "max_tokens" in adapter_kwargs and "max_tokens" not in accepted_kwargs:
            adapter_kwargs = {
                k: v for k, v in adapter_kwargs.items() if k != "max_tokens"
            }
        unsupported_compat_kwargs = (
            set(PROMPT_ADAPTER_COMPAT_KWARG_DEFAULTS) - accepted_kwargs
        )

        if unsupported_compat_kwargs:
            non_default_kwargs = {
                name: adapter_kwargs[name]
                for name in unsupported_compat_kwargs
                if adapter_kwargs[name] != PROMPT_ADAPTER_COMPAT_KWARG_DEFAULTS[name]
            }
            if non_default_kwargs:
                unsupported = ", ".join(sorted(non_default_kwargs))
                raise ValueError(
                    f"Prompt adapter '{source}' does not support memory controls: {unsupported}. "
                    "Update the adapter to accept the current prompt-adapter constructor options."
                )

            logger.warning(
                "Prompt adapter '%s' does not support memory summarization; memory controls are disabled.",
                source,
            )
            adapter_kwargs = {
                name: value
                for name, value in adapter_kwargs.items()
                if name not in unsupported_compat_kwargs
            }

        return adapter_cls(**adapter_kwargs)

    def _supported_adapter_kwargs(
        self, adapter_cls: Callable[..., Any], adapter_kwargs: dict[str, Any]
    ) -> set[str]:
        signature = inspect.signature(adapter_cls)
        parameters = signature.parameters.values()
        if any(
            parameter.kind == inspect.Parameter.VAR_KEYWORD for parameter in parameters
        ):
            return set(adapter_kwargs)
        return {name for name in adapter_kwargs if name in signature.parameters}

    @classmethod
    def _answer_type(cls, params: Params) -> Any:
        """The type of one answer: text, or the requested output format."""
        output_format = params["output_format"]
        return output_format if isinstance(output_format, type) else STR

    @classmethod
    def io_signature(cls, params: Params) -> IO:
        """The prompt is the item or its ``field``; the answer is emitted, or
        stored under ``set_as``. ``pass_prompts`` emits each prompt as well."""
        # the prompt is str(item): text is what it is for, anything is taken
        signature = field_io(
            params, STR, from_annotation(cls._answer_type(params)), converts=True
        )
        if params["pass_prompts"]:
            return signature.also_emits(PathOf(INPUT, params["field"]))
        return signature

    def transform(self, input_iter: Iterable[Any]) -> Iterator[Any]:
        for item in input_iter:
            logger.debug(f"Processing input item: {item}")
            if self.field is not None:
                prompt = extract_property(item, self.field, default=_MISSING)
                if prompt is _MISSING:
                    # kept as None for compatibility, but never silently: the
                    # model would otherwise be sent the text "None"
                    logger.warning(
                        f"{type(self).__name__}: the item has no field "
                        f"'{self.field}' (its type is {type(item).__name__}), so the "
                        "model is sent 'None'. Check field=."
                    )
                    prompt = None
                logger.debug(f"Extracted prompt from field {self.field}: {prompt}")
            else:
                prompt = item
                logger.debug(f"Using item as prompt: {prompt}")

            if self.pass_prompts:
                logger.debug("Passing prompt through")
                yield prompt

            logger.debug(f"Executing chat with prompt: {prompt}")
            ans = self.chat.execute(str(prompt))
            logger.debug(f"Received response: {ans}")

            if self.set_as is not None:
                logger.debug(f"Appending response to field {self.set_as}")
                assign_property(item, self.set_as, ans)
                yield item
            else:
                logger.debug("Yielding response directly")
                yield ans


class AbstractLLMGuidedGeneration(LLMPrompt):
    """Abstract class for LLM-guided generation segments.
    This class is used to create segments that generate output based on LLM responses.
    It is an abstract class and should not be used directly.
    Subclasses must implement the get_output_format method to specify the output format.

    max_tokens caps the model's output per response (prompt tokens do not count;
    on reasoning/thinking models the thinking tokens do). A response truncated by
    the cap is not valid for the output format, so it fails schema validation
    rather than returning a partial result -- size the cap for the whole
    structured answer, explanation included.
    """

    @staticmethod
    @abstractmethod
    def get_output_format() -> type[BaseModel]:
        """Returns the output format for the segment. Must be implemented by subclasses."""

    @classmethod
    def _answer_type(cls, params: Params) -> Any:
        return cls.get_output_format()

    def __init__(
        self,
        system_prompt: Annotated[str, "The system prompt for the LLM"],
        model: Annotated[
            str | None,
            "The name of the model to chat with",
            ConfiguredBy(TALKPIPE_MODEL_NAME),
        ] = None,
        source: Annotated[
            str | None,
            "The source of the model (e.g. ollama, openai, or anthropic; pluggable via registerPromptAdapter)",
            ConfiguredBy(TALKPIPE_SOURCE),
        ] = None,
        multi_turn: Annotated[bool, "Whether the chat is multi-turn"] = False,
        pass_prompts: Annotated[
            bool, "Whether to pass the prompts through to the output"
        ] = False,
        field: Annotated[
            str | None, "The field in the input item containing the prompt"
        ] = None,
        temperature: Annotated[
            float | None, "The temperature to use for the model"
        ] = None,
        set_as: Annotated[str | None, "The field to append the response to"] = None,
        role_map: Annotated[
            str | None, "Initial conversation context as 'role:message,role:message'"
        ] = None,
        memory_mode: Annotated[
            str,
            "Memory behavior: full, recent_only, summary_llm, summary_deterministic, or summary_truncate",
        ] = "full",
        unsummarized_message_count: Annotated[
            int, "Recent message count kept out of summary compaction"
        ] = 6,
        context_token_trigger: Annotated[
            float | None,
            "Approximate context-token trigger for rolling memory compaction (values < 1 are ignored)",
        ] = None,
        memory_size: Annotated[
            int, "Target max tokens for generated summary memory"
        ] = 512,
        debug_messages: Annotated[
            bool, "Whether to log outbound LLM request messages"
        ] = False,
        max_tokens: Annotated[
            int | None,
            "Maximum tokens the model may generate per response (output only; prompt tokens do not count). None leaves the backend default.",
        ] = None,
    ):

        super().__init__(
            model,
            source=source,
            system_prompt=system_prompt,
            multi_turn=multi_turn,
            pass_prompts=pass_prompts,
            field=field,
            set_as=set_as,
            temperature=temperature,
            output_format=self.__class__.get_output_format(),
            role_map=role_map,
            memory_mode=memory_mode,
            unsummarized_message_count=unsummarized_message_count,
            context_token_trigger=context_token_trigger,
            memory_size=memory_size,
            debug_messages=debug_messages,
            max_tokens=max_tokens,
        )


@register_segment("llmScore")
@declare_category(
    "model", title="Have a model score it", words="rate rank grade judge ai"
)
class LlmScore(AbstractLLMGuidedGeneration):
    """
    Compute an integer relevance (or quality) score and a natural-language explanation
    for each prompt using an LLM.
    Overview
    --------
    LlmScore is a thin specialization of AbstractLLMGuidedGeneration that:
    1. Accepts arbitrary text segments (e.g., from a streaming source or an iterator).
    2. For each segment, asks the LLM (guided by your system prompt) to produce:
        - score: An integer within a range you define in the system prompt.
        - explanation: A short justification describing why that score was assigned.
    3. Validates / structures the model response into an instance of LlmScore.Score
        (a pydantic model with fields `score: int`, `explanation: str`).
    You MUST supply a system prompt that clearly defines:
    - The scoring scale (integer range, e.g., 0-10 or 1-5).
    - The semantics of low / high values.
    - Any domain-specific evaluation criteria.

    Intended Use Cases
    ------------------
    - Content relevance scoring (e.g., "How related is this passage to canines?").
    - Quality, safety, or policy compliance triage.
    - Lightweight ranking signals ahead of deeper analysis.
    - Real-time streaming evaluation of incoming documents or chat messages.

    Parameters (inherited / expected)
    ---------------------------------
    While this class adds no new constructor arguments beyond those of
    AbstractLLMGuidedGeneration, the following parameters of the base class are
    especially relevant here:
    - system_prompt (str, required):
         A carefully crafted instruction that:
            * Defines the integer scoring range (e.g., 0-10).
            * Explains the meaning of endpoints and (optionally) intermediate values.
            * Requests a JSON (or structured) output containing fields:
                 - "score": integer
                 - "explanation": brief textual rationale
         Example:
            "You are a scoring assistant. Score the supplied text for how
             relevant it is to canines on a 0-10 scale (0 = unrelated, 10 = highly
             specific and directly about canines). Return JSON with keys
             'score' (int) and 'explanation' (string). Be concise."
    - model:
         Name of the LLM model to use.
    - source:
         The model provider: "ollama", "openai" or "anthropic".
    - pass_prompts (bool, optional):
         Whether to include the original prompts in the output.
    - multi_turn (bool, optional):
         Whether the interaction is part of a multi-turn dialogue.
    - field (str, optional):
         The specific field serve as the prompt (e.g., "content", "style").
    - temperature (float, optional):
         Sampling temperature; often set low (e.g., 0.0-0.3) to encourage
         deterministic, reproducible scoring.
    - set_as (str, optional):
         If specified, the output will be appended as this field in the
         final response.
    - max_tokens (int, optional):
         Cap on the tokens generated per response (output only; on
         reasoning/thinking models the thinking tokens count against it).
         A response truncated by the cap fails schema validation rather than
         returning a partial score, so leave room for the explanation.

    Data Model
    ----------
    class Score:
         score (int):
              The integer score within the scale you defined in the system prompt.
              Always validate that returned values fall in-range; if not, consider
              clamping, rejecting, or re-prompting.
         explanation (str):
              Concise justification of why the score was chosen. Encourage the model
              (via the prompt) to reference explicit criteria, avoid hallucinated
              facts, and keep it short (e.g., <= 2 sentences) for efficiency.

    Method Notes
    ------------
    get_output_format():
         Returns the Pydantic model (LlmScore.Score) that defines the expected
         structure of each LLM response. This is used by the base class to coerce
         raw model output into typed objects.

    Prompt Engineering Tips
    -----------------------
    - Explicitly enumerate the allowed integer values (e.g., "Allowed scores: 0,1,2,...,10").
    - Require a single JSON object with only the two keys to reduce parsing failures.
    - Instruct the model NOT to include extra commentary outside JSON (or use a
      structured output feature if the provider supports it).
    - For consistency, set temperature close to 0 when subjective diversity is
      not desired.

    Performance Considerations
    --------------------------
    - Batch scoring: If your base class supports batching, you can group multiple
      text segments per request to reduce overhead (ensure the prompt clarifies
      batched output format).
    - Streaming input: Feed contiguous chunks; consider normalizing whitespace
      and truncating overlong inputs to control token costs.
    """

    class Score(BaseModel):
        explanation: Annotated[str, "Why the score was given", Content()]
        score: Annotated[int, "The score", Content(primary=True)]

    @staticmethod
    def get_output_format() -> type[BaseModel]:
        return LlmScore.Score


@register_segment("llmExtractTerms")
@declare_category(
    "model", title="Have a model list terms", words="keywords topics tags ai"
)
class LlmExtractTerms(AbstractLLMGuidedGeneration):
    """For each piece of text read from the input stream, extract terms from the text.

    The system prompt must be provided and should explain the nature of the terms. For
    example, a system_prompt might be:

    <pre>Extract keywords from the following text.</pre>

    See the LLMPrompt segment for more information on the other arguments.
    """

    class Terms(BaseModel):
        terms: Annotated[list[str], "The extracted terms", Content(primary=True)]

    @staticmethod
    def get_output_format() -> type[BaseModel]:
        return LlmExtractTerms.Terms


@register_segment("llmBinaryAnswer")
@declare_category("model", title="Have a model say yes or no", words="decide check ai")
class LlmBinaryAnswer(AbstractLLMGuidedGeneration):
    """For each piece of text read from the input stream, generate a binary answer (yes/no).
    The system prompt must be provided and should explain the nature of the question.

    For example, the system prompt might be:

    <pre>Is the following text positive or negative?</pre>

    See the LLMPrompt segment for more information on the other arguments.
    """

    class Answer(BaseModel):
        explanation: Annotated[str, "Why the answer was given", Content()]
        answer: Annotated[bool, "The yes/no answer", Content(primary=True)]

        def __str__(self) -> str:
            return f"{'Yes' if self.answer else 'No'}: {self.explanation}"

    @staticmethod
    def get_output_format() -> type[BaseModel]:
        return LlmBinaryAnswer.Answer
