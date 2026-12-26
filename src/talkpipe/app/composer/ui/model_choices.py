"""What a source or model parameter can be set to without typing it.

The sources are the ones registered with talkpipe. The models are asked of
the provider (``talkpipe.llm.model_listing.list_models``), which can take a
while or fail, so that happens on a thread of its own and the answer, a
list or the reason there is none, is kept for the session.
"""

from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Signal

from talkpipe.util.constants import (
    TALKPIPE_EMBEDDING_MODEL_NAME,
    TALKPIPE_EMBEDDING_MODEL_SOURCE,
    TALKPIPE_MODEL_NAME,
    TALKPIPE_SOURCE,
)

#: A parameter that falls back to one of these settings names a source or a
#: model: what it names, of which kind, and the setting of the parameter it
#: goes with (a model's source, a source's model).
ROLES: dict[str, tuple[str, str, str]] = {
    TALKPIPE_SOURCE: ("source", "completion", TALKPIPE_MODEL_NAME),
    TALKPIPE_MODEL_NAME: ("model", "completion", TALKPIPE_SOURCE),
    TALKPIPE_EMBEDDING_MODEL_SOURCE: (
        "source",
        "embedding",
        TALKPIPE_EMBEDDING_MODEL_NAME,
    ),
    TALKPIPE_EMBEDDING_MODEL_NAME: (
        "model",
        "embedding",
        TALKPIPE_EMBEDDING_MODEL_SOURCE,
    ),
}


def sources(kind: str) -> list[str]:
    """The registered sources for chat (``completion``) or ``embedding``."""
    from talkpipe.llm import config

    if kind == "embedding":
        return sorted(config.getEmbeddingSources())
    return sorted(config.getPromptSources())


class ModelLists(QObject):
    """The models of each source, looked up once and off the window's thread."""

    #: The models of (source, kind) are known now, or known to be unavailable.
    listed = Signal(str, str)

    def __init__(self) -> None:
        super().__init__()
        #: (source, kind) to its (source, model) pairs, or to why there are none.
        self._found: dict[tuple[str, str], list[tuple[str, str]] | str] = {}
        self.looking: set[tuple[str, str]] = set()

    def get(self, source: str, kind: str) -> list[tuple[str, str]] | str | None:
        """The models of ``source`` (of every source when it is empty) as
        (source, model) pairs, or a sentence on why they cannot be listed.
        None while they are being looked up: ``listed`` says when to ask again.
        """
        key = (source, kind)
        if key in self._found:
            return self._found[key]
        if key not in self.looking:
            self.looking.add(key)
            threading.Thread(target=self._look, args=key, daemon=True).start()
        return None

    def forget(self, source: str, kind: str) -> None:
        """Look again at the next ``get``."""
        self._found.pop((source, kind), None)

    def forget_all(self) -> None:
        """Look again at every list: the settings may have changed."""
        self._found.clear()

    def _look(self, source: str, kind: str) -> None:
        found: list[tuple[str, str]] | str
        try:
            from talkpipe.llm.model_listing import list_models

            # one source: say why it failed. Every source: list those that answer
            models = list_models(source or None, kind, fail_on_error=bool(source))
            found = sorted((m["source"], m["model"]) for m in models)
            if (
                not source
                and kind == "completion"
                and {s for s, _ in found} <= {"eliza"}
            ):
                # none answered: say what the usual one on this computer said
                list_models("ollama", kind, fail_on_error=True)
        except Exception as e:
            found = str(e) or type(e).__name__
        self._found[(source, kind)] = found
        self.looking.discard((source, kind))
        self.listed.emit(source, kind)


MODEL_LISTS = ModelLists()
