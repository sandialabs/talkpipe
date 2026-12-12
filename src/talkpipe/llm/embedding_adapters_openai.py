from collections.abc import Sequence
from typing import Any

from talkpipe.util.config import resolve_timeout
from talkpipe.util.constants import DEFAULT_LLM_TIMEOUT, LLM_TIMEOUT

from .embedding_adapters import AbstractEmbeddingAdapter, require_embedding_model


def _require_openai() -> Any:
    try:
        import openai
    except ImportError as exc:
        raise ImportError(
            'OpenAI is not installed. Please install it with: pip install "talkpipe[openai]"'
        ) from exc
    return openai


def list_openai_models() -> list[dict[str, Any]]:
    """The models the OpenAI account can use, for the adapters' ``list_models``.

    OpenAI does not say which are chat models and which embed, so every
    ``capabilities`` is ``None``.
    """
    client = _require_openai().OpenAI(
        timeout=resolve_timeout(None, LLM_TIMEOUT, DEFAULT_LLM_TIMEOUT)
    )
    return [{"model": m.id, "capabilities": None} for m in client.models.list()]


class OpenAIEmbeddingAdapter(AbstractEmbeddingAdapter):
    """Embedding adapter for OpenAI."""

    @classmethod
    def list_models(cls) -> list[dict[str, Any]]:
        return list_openai_models()

    def __init__(self, model: str, timeout: float | None = None):
        super().__init__(require_embedding_model(model, "openai"), "openai")
        openai = _require_openai()
        self._timeout = resolve_timeout(timeout, LLM_TIMEOUT, DEFAULT_LLM_TIMEOUT)
        self.client = openai.OpenAI(timeout=self._timeout)

    def execute_batch(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        response = self.client.embeddings.create(
            model=self.model_name,
            input=list(texts),
        )
        return [list(d.embedding) for d in response.data]

    def execute_one(self, text: str) -> list[float]:
        response = self.client.embeddings.create(
            model=self.model_name,
            input=text,
        )
        return list(response.data[0].embedding)
