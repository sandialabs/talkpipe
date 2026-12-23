"""List the models the registered LLM sources offer.

:func:`list_models` is the API; the ``listModels`` source emits the same
records into a pipeline.
"""

import logging
from collections.abc import Iterator
from typing import Annotated, TypedDict

from talkpipe.chatterlang import registry
from talkpipe.pipe import core
from talkpipe.pipe.category import declare_category
from talkpipe.pipe.signature import Content, Meta, declare_io

from .config import (
    getEmbeddingAdapter,
    getEmbeddingSources,
    getPromptAdapter,
    getPromptSources,
)

logger = logging.getLogger(__name__)

KINDS = ("completion", "embedding")


class ModelInfo(TypedDict):
    """One model of one source, as ``list_models`` and ``listModels`` give it."""

    source: Annotated[str, "The source (provider) that offers the model", Meta()]
    model: Annotated[str, "The model's name", Content(primary=True)]
    capabilities: Annotated[
        list[str] | None,
        "What the model does ('completion', 'embedding', ...), or None when "
        "the provider does not say",
        Meta(),
    ]


def list_models(
    source: str | None = None,
    kind: str | None = None,
    fail_on_error: bool = False,
) -> list[ModelInfo]:
    """Return the models of the registered sources.

    ``source`` restricts the listing to one source; ``None`` walks every
    source registered for chat (``getPromptSources``) or for embeddings
    (``getEmbeddingSources``). ``kind`` is ``"completion"``, ``"embedding"``
    or ``None`` for both. A model whose provider does not report what it does
    (``capabilities`` is ``None``) is kept under each kind its source is
    registered for, so a filter never hides a usable model.

    A source that cannot be listed (its package is not installed, no API key,
    the server is down) is logged as a warning and left out, unless
    ``fail_on_error`` is set, in which case the error is raised. A source
    whose adapter has no ``list_models`` is left out either way.
    """
    if kind is not None and kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS} or None, not {kind!r}.")
    getters = {
        "completion": (getPromptSources, getPromptAdapter),
        "embedding": (getEmbeddingSources, getEmbeddingAdapter),
    }
    kinds = [kind] if kind else list(KINDS)
    if source is not None and not any(source in getters[k][0]() for k in KINDS):
        known = sorted({s for k in KINDS for s in getters[k][0]()})
        raise ValueError(
            f"Source '{source}' is not supported. Supported sources are: {known}"
        )

    found: dict[tuple[str, str], ModelInfo] = {}
    for a_kind in kinds:
        sources, get_adapter = getters[a_kind]
        for name in sources():
            if source is not None and name != source:
                continue
            # An adapter may be any callable, and one written before this
            # hook existed has no list_models at all.
            hook = getattr(get_adapter(name), "list_models", None)
            if hook is None:
                continue
            try:
                models = hook()
            except NotImplementedError:
                continue
            except Exception as e:
                if fail_on_error:
                    raise
                logger.warning(f"Could not list the {a_kind} models of '{name}': {e}")
                continue
            for entry in models:
                capabilities = entry.get("capabilities")
                if capabilities is not None and a_kind not in capabilities:
                    continue
                found.setdefault(
                    (name, entry["model"]),
                    {
                        "source": name,
                        "model": entry["model"],
                        "capabilities": capabilities,
                    },
                )
    return list(found.values())


@registry.register_source("listModels")
@declare_category(
    "model",
    title="List the models there are",
    words="available llm ollama openai anthropic",
)
@declare_io(emits=ModelInfo)
@core.source(source=None, kind=None, fail_on_error=False)
def list_models_source(
    source: Annotated[
        str | None, "List only this source (provider); every source when not given"
    ],
    kind: Annotated[
        str | None,
        "'completion' for chat models, 'embedding' for embedding models; "
        "both when not given",
    ],
    fail_on_error: Annotated[
        bool, "Raise when a source cannot be listed instead of leaving it out"
    ],
) -> Iterator[ModelInfo]:
    """List the models that the LLM sources offer, one record per model.

    Each record names the source, the model and, when the provider reports
    it, what the model does. Use it to find a model name for ``llmPrompt``
    or ``llmEmbed``. A source that cannot be reached is left out with a
    warning.
    """
    yield from list_models(source=source, kind=kind, fail_on_error=fail_on_error)
