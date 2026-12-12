from __future__ import annotations

import warnings
from collections.abc import Sequence
from typing import Any, overload

import numpy as np

from talkpipe.util.config import resolve_timeout
from talkpipe.util.constants import (
    DEFAULT_LLM_TIMEOUT,
    LLM_TIMEOUT,
    TALKPIPE_EMBEDDING_MODEL_NAME,
)

from ._ollama_common import (
    list_ollama_models,
    ollama_connection_error,
    resolve_ollama_server_url,
)


def require_embedding_model(model: str | None, source: str) -> str:
    """Return ``model``, or raise a ``ValueError`` saying how to name one.

    For providers that cannot pick a model themselves: without this check a
    missing model surfaces only on the first item, as the provider client's
    own validation error.
    """
    if not model:
        raise ValueError(
            f"No embedding model given for source '{source}'. Set model=... on the "
            f"segment (embedding_model=... on the RAG and vector database segments), "
            f"or {TALKPIPE_EMBEDDING_MODEL_NAME} in ~/.talkpipe.toml / "
            f"TALKPIPE_{TALKPIPE_EMBEDDING_MODEL_NAME} in the environment."
        )
    return model


def _vector_to_list(vec: Any) -> list[float]:
    values: list[float] = np.asarray(vec, dtype=float).tolist()
    return values


def _vectors_to_lists(arr: Any) -> list[list[float]]:
    a = np.asarray(arr, dtype=float)
    if a.size == 0:
        return []
    if a.ndim == 1:
        return [_vector_to_list(a)]
    return [_vector_to_list(row) for row in a]


class AbstractEmbeddingAdapter:
    """Abstract class for embedding text.

    This class represents an abstract adapter to embedding models.
    It defines the API and a common way to interact with different embedding models.  The
    specifics for embedding the text themselves are implemented in subclasses.
    """

    _model_name: str
    _source: str

    def __init__(self, model: str, source: str):
        self._model_name = model
        self._source = source

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def source(self) -> str:
        return self._source

    def description(self) -> str:
        """Return a description of the embedding model, including the name and source."""
        return f"Embedding using {self.model_name} ({self._source})"

    def __str__(self) -> str:
        return self.description()

    def __repr__(self) -> str:
        return self.__str__()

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

    def execute_one(self, text: str) -> list[float]:
        raise NotImplementedError("Subclasses must implement execute_one.")

    def execute_batch(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        return [self.execute_one(t) for t in texts]

    def execute(self, text: str) -> list[float]:
        """Embed a single string (deprecated).

        .. deprecated::
            Use :meth:`execute_one` or :meth:`execute_batch` instead.
            ``execute`` will be removed in TalkPipe 2.0.
        """
        warnings.warn(
            "EmbeddingAdapter.execute() is deprecated and will be removed in "
            "TalkPipe 2.0. Use execute_one() or execute_batch() instead.",
            DeprecationWarning,
            stacklevel=2,
        )
        return self.execute_one(text)

    @overload
    def __call__(self, text: str) -> list[float]: ...  # type: ignore[overload-overlap]  # str is itself a Sequence[str]; runtime dispatches on isinstance

    @overload
    def __call__(self, text: Sequence[str]) -> list[list[float]]: ...

    def __call__(self, text: str | Sequence[str]) -> list[float] | list[list[float]]:
        if isinstance(text, str):
            return self.execute_one(text)
        return self.execute_batch(list(text))


class OllamaEmbedderAdapter(AbstractEmbeddingAdapter):
    """Embedding adapter for Ollama"""

    def __init__(
        self,
        model: str,
        server_url: str | None = None,
        timeout: float | None = None,
    ):
        super().__init__(require_embedding_model(model, "ollama"), "ollama")
        self._server_url = server_url
        self._timeout = resolve_timeout(timeout, LLM_TIMEOUT, DEFAULT_LLM_TIMEOUT)

    @classmethod
    def list_models(cls) -> list[dict[str, Any]]:
        return list_ollama_models()

    def _resolve_server_url(self) -> str | None:
        return resolve_ollama_server_url(self._server_url)

    def _import_ollama(self) -> Any:
        try:
            import ollama
        except ImportError as e:
            raise ImportError(
                'Ollama is not installed. Please install it with: pip install "talkpipe[ollama]"'
            ) from e
        return ollama

    def _client(self) -> Any:
        ollama = self._import_ollama()
        server_url = self._resolve_server_url()
        # Always a Client (never the module default) so the timeout applies.
        return ollama.Client(host=server_url or None, timeout=self._timeout)

    def execute_batch(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        client = self._client()
        try:
            response = client.embed(model=self.model_name, input=list(texts))
        except ConnectionError as exc:
            raise ollama_connection_error(self._resolve_server_url(), exc) from exc
        return _vectors_to_lists(response["embeddings"])

    def execute_one(self, text: str) -> list[float]:
        return self.execute_batch([text])[0]
