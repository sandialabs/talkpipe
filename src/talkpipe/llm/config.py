import logging
from collections.abc import Callable
from typing import Any, TypeVar

from talkpipe.pipe.check import CheckFailed
from talkpipe.util.config import get_config
from talkpipe.util.constants import (
    OLLAMA_SERVER_URL,
    TALKPIPE_MODEL_NAME,
    TALKPIPE_SOURCE,
)

from .embedding_adapters import AbstractEmbeddingAdapter, OllamaEmbedderAdapter
from .embedding_adapters_model2vec import Model2VecEmbeddingAdapter
from .embedding_adapters_openai import OpenAIEmbeddingAdapter
from .prompt_adapters import (
    AbstractLLMPromptAdapter,
    AnthropicPromptAdapter,
    ElizaPromptAdapter,
    OllamaPromptAdapter,
    OpenAIPromptAdapter,
)

# Kept for backwards compatibility with code that imports these names.
T_PROMPTADAPTER = TypeVar("T_PROMPTADAPTER", bound=AbstractLLMPromptAdapter)
T_EMBEDDINGADAPTER = TypeVar("T_EMBEDDINGADAPTER", bound=AbstractEmbeddingAdapter)

# Values are adapter classes; typed as callables because each subclass has its
# own constructor signature (the abstract base's signature is not shared).
_promptAdapter: dict[str, Callable[..., AbstractLLMPromptAdapter]] = {
    "ollama": OllamaPromptAdapter,
    "openai": OpenAIPromptAdapter,
    "anthropic": AnthropicPromptAdapter,
    "eliza": ElizaPromptAdapter,
}


def registerPromptAdapter(
    name: str, promptAdapter: type[AbstractLLMPromptAdapter]
) -> None:
    _promptAdapter[name] = promptAdapter


def getPromptAdapter(name: str) -> Callable[..., AbstractLLMPromptAdapter]:
    return _promptAdapter[name]


def getPromptSources() -> list[str]:
    return list(_promptAdapter.keys())


def resolve_source_and_model(source: str | None, model: str | None) -> tuple[str, str]:
    """Return the (source, model) a chat/vision segment should use.

    Each argument is used as passed when given; a missing one is read from
    ``get_config()`` (``default_model_source`` / ``default_model_name``, i.e.
    ``TALKPIPE_DEFAULT_MODEL_SOURCE`` / ``TALKPIPE_DEFAULT_MODEL_NAME`` or
    ``~/.talkpipe.toml``). Raises ``ValueError`` if either is still missing.

    The source is not checked against the registered prompt adapters; callers
    do that with :func:`getPromptSources` (external consumers keep their own
    registries), so only the naming step is shared here.
    """
    if not source or not model:
        cfg = get_config()
        source = source or cfg.get(TALKPIPE_SOURCE, None)
        model = model or cfg.get(TALKPIPE_MODEL_NAME, None)
    if source is None or model is None:
        missing = []
        if model is None:
            missing.append(
                f"the model name (model=..., or {TALKPIPE_MODEL_NAME} in "
                f"~/.talkpipe.toml / TALKPIPE_{TALKPIPE_MODEL_NAME} in the environment)"
            )
        if source is None:
            missing.append(
                f'the source, i.e. the provider (source="ollama", "openai", ..., or '
                f"{TALKPIPE_SOURCE} in ~/.talkpipe.toml / "
                f"TALKPIPE_{TALKPIPE_SOURCE} in the environment)"
            )
        raise ValueError(
            "Model name and source must be provided, specified in the configuration file, or in environment variables."
            f" Missing: {' and '.join(missing)}."
        )
    return source, model


_embeddingAdapter: dict[str, Callable[..., AbstractEmbeddingAdapter]] = {
    "ollama": OllamaEmbedderAdapter,
    "openai": OpenAIEmbeddingAdapter,
    "model2vec": Model2VecEmbeddingAdapter,
}


def registerEmbeddingAdapter(
    name: str, embeddingAdapter: type[AbstractEmbeddingAdapter]
) -> None:
    _embeddingAdapter[name] = embeddingAdapter


def getEmbeddingAdapter(name: str) -> Callable[..., AbstractEmbeddingAdapter]:
    return _embeddingAdapter[name]


def getEmbeddingSources() -> list[str]:
    return list(_embeddingAdapter.keys())


class _Errors(logging.Handler):
    """Keeps the errors logged while it is attached."""

    def __init__(self) -> None:
        super().__init__(logging.ERROR)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


def check_prompt_model(params: dict[str, Any]) -> str:
    """The check of the chat and vision segments (``declare_check``): ask the
    model named by ``source`` and ``model`` (or the configuration) whether it
    is there, with its adapter's ``is_available``.

    That sends the provider one very small request.
    """
    source, model = resolve_source_and_model(params.get("source"), params.get("model"))
    if source not in getPromptSources():
        raise CheckFailed(
            f"Source '{source}' is not supported. "
            f"Supported sources are: {sorted(getPromptSources())}"
        )
    # is_available answers yes or no and logs why not: keep the reason
    errors = _Errors()
    root = logging.getLogger()
    root.addHandler(errors)
    try:
        available = getPromptAdapter(source)(model=model).is_available()
    except ImportError as e:
        raise CheckFailed(
            f"the '{source}' provider's package is not installed "
            f'(pip install "talkpipe[{source}]"): {e}'
        ) from None
    finally:
        root.removeHandler(errors)
    if not available:
        if errors.messages:
            raise CheckFailed(errors.messages[-1])
        where = ""
        if source == "ollama":
            url = get_config().get(OLLAMA_SERVER_URL) or "http://localhost:11434"
            where = (
                f" at {url} (for a server on another machine set "
                "TALKPIPE_OLLAMA_SERVER_URL)"
            )
        raise CheckFailed(f"model '{model}' did not answer via {source}{where}")
    return f"model '{model}' answered via {source}"
