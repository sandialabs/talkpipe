import json
import logging
from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Annotated, Any

from pydantic import BaseModel

from talkpipe.util.config import parse_key_value_str

from .content import UserTurn
from .prompt_adapter_memory import PromptAdapterMemoryMixin

# Keep the historical logger name for compatibility with existing monkeypatches.
logger = logging.getLogger("talkpipe.llm.prompt_adapters")


class AbstractLLMPromptAdapter(PromptAdapterMemoryMixin, ABC):
    """Abstract class for prompting an LLM.

    A descendent of this class should be written for every different type
    of LLM system (e.g. ollama) that TalkPipe can interact with.
    """

    _model_name: str
    _source: str
    _system_message: dict[str, Any] | None
    _summary_message: dict[str, Any] | None
    _messages: list[dict[str, Any]]
    _multi_turn: bool

    def __init__(
        self,
        model: Annotated[str, "The name of the model"],
        source: Annotated[str, "The source of the model"],
        system_prompt: Annotated[
            str | None, "The system prompt for the model"
        ] = "You are a helpful assistant.",
        multi_turn: Annotated[
            bool, "Whether the model supports multi-turn conversations"
        ] = True,
        temperature: Annotated[float | None, "The temperature for the model"] = None,
        output_format: Annotated[
            type[BaseModel] | None, "The output format for the model"
        ] = None,
        role_map: Annotated[
            str | None,
            "The role map for the model in the form 'role:message,role:message'. If the system role is included here, it overrides the system_prompt message",
        ] = None,
        memory_mode: Annotated[
            str,
            "Memory behavior: full, recent_only, summary_llm, summary_deterministic, or summary_truncate",
        ] = "full",
        unsummarized_message_count: Annotated[
            int, "Recent message count kept out of summary compaction"
        ] = 6,
        context_token_trigger: Annotated[
            int | float | None,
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
        """Initialize the chat model.

        ``max_tokens`` caps the model's output per response; prompt tokens do
        not count. On reasoning/thinking models (Anthropic extended thinking,
        OpenAI reasoning models, Ollama thinking models) the thinking tokens
        count against it. A response truncated by the cap is returned as is,
        so with an ``output_format`` it fails schema validation rather than
        yielding a partial result.
        """
        self._model_name = model
        self._source = source
        self._multi_turn = multi_turn
        self._temperature = temperature
        self._temperature_explicit = temperature is not None
        self._max_tokens = max_tokens
        self._output_format = output_format
        self._messages = []
        self._summary_message = None
        self._memory_mode = memory_mode
        self._unsummarized_message_count = unsummarized_message_count
        self._context_token_trigger = context_token_trigger
        self._debug_messages = debug_messages
        self._summary_max_tokens = memory_size
        self._summary_max_chars = 2400
        self._summary_model = None
        self._configure_memory_mode(memory_mode)

        # Initialize system message and prefix messages.
        # Only create system message if system_prompt is not None.
        self._system_message = None
        self._prefix_messages = []

        if role_map:
            role_messages = parse_key_value_str(role_map)
            found_system = False
            for role, message in role_messages.items():
                self._prefix_messages.append({"role": role, "content": message})
                if role.lower() == "system":
                    found_system = True
                    self._system_message = {"role": "system", "content": message}
            if not found_system and system_prompt is not None:
                self._system_message = {"role": "system", "content": system_prompt}
                self._prefix_messages.insert(0, self._system_message)
        elif system_prompt is not None:
            self._system_message = {"role": "system", "content": system_prompt}
            self._prefix_messages = [self._system_message]

    def _request_messages(self) -> list[dict[str, Any]]:
        # Providers consume the same assembled order: static prefix, rolling summary, then live turns.
        summary_messages = [self._summary_message] if self._summary_message else []
        return self._prefix_messages + summary_messages + self._messages

    def _append_user_prompt(self, prompt: str) -> None:
        # Shared by every provider's execute(): record the turn, then let memory
        # compaction update `_summary_message` and trim `_messages` before the
        # request is assembled.
        logger.debug(f"Adding user message to chat history: {prompt}")
        self._messages.append({"role": "user", "content": prompt})
        self._compact_context_if_needed()

    def _append_user_message(self, user_message: dict[str, Any]) -> None:
        # Same as _append_user_prompt, for a provider-shaped multimodal turn
        # that the caller has already built.
        logger.debug("Adding multimodal user message to chat history")
        self._messages.append(user_message)
        self._compact_context_if_needed()

    def _require_dependency(
        self, module_name: str, display_name: str, extra_name: str
    ) -> Any:
        try:
            return __import__(module_name)
        except ModuleNotFoundError as exc:
            if exc.name == module_name:
                raise ImportError(
                    f'{display_name} is not installed. Please install it with: pip install "talkpipe[{extra_name}]"'
                ) from exc
            raise ImportError(
                f"{display_name} is installed but failed to import (package found but failed to load: {exc}). "
                f"Check your environment for dependency conflicts."
            ) from exc
        except ImportError as exc:
            raise ImportError(
                f"{display_name} is installed but failed to import ({exc}). "
                f"Check your environment for dependency conflicts."
            ) from exc

    def _build_client(
        self, factory: Callable[[], Any], display_name: str, api_key_env_var: str
    ) -> Any:
        """Instantiate a provider SDK client with friendly credential errors.

        Cloud SDK clients raise a raw, provider-specific exception when no API
        key is configured (e.g. anthropic's "Could not resolve authentication
        method"). Wrap construction so a TalkPipe user gets an actionable
        message pointing at the environment variable the SDK actually reads.

        Args:
            factory: Zero-argument callable that constructs the SDK client.
            display_name: Human-readable provider name (e.g. "Anthropic").
            api_key_env_var: The env var the SDK reads (e.g. "ANTHROPIC_API_KEY").
        """
        try:
            return factory()
        except Exception as exc:
            raise RuntimeError(
                f"Could not initialize the {display_name} client: {exc} "
                f"This usually means the API key is missing or invalid. Set the "
                f"{api_key_env_var} environment variable to your API key "
                f"(the {display_name} SDK reads it directly, not TALKPIPE_* keys). "
                f"See https://github.com/sandialabs/talkpipe/blob/main/docs/guides/model-and-source-configuration.md."
            ) from exc

    def _apply_temperature_if_explicit(self, request_params: dict[str, Any]) -> None:
        if self._temperature_explicit:
            request_params["temperature"] = self._temperature

    def _record_assistant_response(self, response_text: str) -> None:
        # Single helper keeps history mutation consistent across providers.
        if self._multi_turn:
            logger.debug(
                "Multi-turn enabled, appending assistant response to chat history"
            )
            self._messages.append({"role": "assistant", "content": response_text})
        else:
            logger.debug("Single-turn mode, clearing message and summary history")
            self._messages = []
            self._summary_message = None

    def _log_message_payload(
        self, payload_name: str, messages: list[dict[str, Any]]
    ) -> None:
        if not self._debug_messages:
            return
        sanitized = [self._format_message_for_debug(message) for message in messages]
        logger.debug(
            "LLM outbound payload (%s) for %s (%s): %s",
            payload_name,
            self._model_name,
            self._source,
            json.dumps(sanitized, ensure_ascii=True),
        )

    def _format_message_for_debug(self, message: dict[str, Any]) -> dict[str, Any]:
        role = message.get("role", "unknown")
        if message.get("images"):
            content = str(message.get("content", ""))
            if len(content) > 500:
                content = content[:500] + "...[truncated]"
            return {
                "role": role,
                "content": content,
                "images": [
                    f"<{len(image)} base64 chars>" for image in message["images"]
                ],
            }
        content = message.get("content", "")
        if isinstance(content, list):
            sanitized_parts = []
            for part in content:
                if not isinstance(part, dict):
                    sanitized_parts.append(part)
                    continue
                part_type = part.get("type", "unknown")
                if "image" in part_type or part.get("type") == "image":
                    sanitized_parts.append({"type": part_type, "image": "<redacted>"})
                else:
                    sanitized_parts.append(part)
            return {"role": role, "content": sanitized_parts}
        content = str(content)
        if len(content) > 500:
            content = content[:500] + "...[truncated]"
        return {"role": role, "content": content}

    def _clip_debug_text(self, text: str | None, limit: int = 1200) -> str:
        if text is None:
            return ""
        if len(text) <= limit:
            return text
        return text[:limit] + "...[truncated]"

    def complete_text_without_context(
        self,
        prompt: str,
        *,
        model: str | None = None,
        temperature: float = 0.0,
        max_tokens: int | None = None,
    ) -> str:
        """Return a plain text completion without reading or mutating chat history."""
        raise NotImplementedError(
            f"{self.__class__.__name__} must implement complete_text_without_context() "
            "to support memory_mode='summary_llm'."
        )

    @property
    def model_name(self) -> str:
        """The name of the model."""
        return self._model_name

    @property
    def source(self) -> str:
        return self._source

    def description(self) -> str:
        return f"Chat with {self.model_name} ({self._source})"

    def __str__(self) -> str:
        return f"Chat with {self.model_name} ({self._source})"

    def __repr__(self) -> str:
        return self.__str__()

    @abstractmethod
    def execute(self, prompt: str) -> str | BaseModel:
        """Execute the chat model.

        This method is used to execute the chat model with a given input.
        """

    def execute_turn(self, user_turn: UserTurn) -> str | BaseModel:
        """Execute the chat model with a multimodal user turn."""
        raise NotImplementedError(
            f"{self.__class__.__name__} must implement execute_turn() for multimodal prompts."
        )

    @classmethod
    def list_models(cls) -> list[dict[str, Any]]:
        """The models this provider offers, for ``talkpipe.llm.list_models``.

        Each is ``{"model": name, "capabilities": [...]}``; ``capabilities``
        holds ``"completion"`` and/or ``"embedding"`` (and whatever else the
        provider reports), or is ``None`` when the provider does not say.
        Optional: an adapter that does not override it is a source whose
        models cannot be listed.
        """
        raise NotImplementedError(f"{cls.__name__} cannot list its models.")

    @abstractmethod
    def is_available(self) -> bool:
        """Check if the chat model is available.

        This method should be implemented in each subclass to check if
        the chat model is available.
        Returns:
            bool: True if the model is available, False otherwise.
        """
