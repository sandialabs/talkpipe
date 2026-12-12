"""``list_models`` and the ``listModels`` source, without a provider."""

import sys
import types

import pytest

from talkpipe.chatterlang import compile
from talkpipe.llm import _ollama_common, config
from talkpipe.llm.embedding_adapters import AbstractEmbeddingAdapter
from talkpipe.llm.embedding_adapters_model2vec import DEFAULT_MODEL
from talkpipe.llm.model_listing import list_models, list_models_source
from talkpipe.llm.prompt_adapters import AbstractLLMPromptAdapter


class _Lists:
    """An adapter that lists ``models``, or fails with ``error``."""

    def __init__(self, models=None, error=None):
        self.models, self.error = models or [], error

    def list_models(self):
        if self.error:
            raise self.error
        return [{"model": m, "capabilities": c} for m, c in self.models]


@pytest.fixture
def sources(monkeypatch):
    """Replace the registered adapters with the given ones."""

    def install(prompt=None, embedding=None):
        monkeypatch.setattr(config, "_promptAdapter", prompt or {})
        monkeypatch.setattr(config, "_embeddingAdapter", embedding or {})

    return install


def test_models_without_a_provider():
    """eliza and model2vec need no package, key or network."""
    assert list_models(source="eliza") == [
        {"source": "eliza", "model": "Dr. Eliza", "capabilities": ["completion"]}
    ]
    assert list_models(source="model2vec") == [
        {"source": "model2vec", "model": DEFAULT_MODEL, "capabilities": ["embedding"]}
    ]
    assert list_models(source="eliza", kind="embedding") == []


def test_kind_filter_and_merge(sources):
    both = _Lists(
        [("chat", ["completion", "tools"]), ("embed", ["embedding"]), ("any", None)]
    )
    sources(
        prompt={"p": both, "chatonly": _Lists([("x", None)])}, embedding={"p": both}
    )

    def names(**kw):
        return [(m["source"], m["model"]) for m in list_models(**kw)]

    # one row per model although both of p's adapters list it
    assert names() == [("p", "chat"), ("p", "any"), ("chatonly", "x"), ("p", "embed")]
    assert names(kind="completion") == [("p", "chat"), ("p", "any"), ("chatonly", "x")]
    # unknown capabilities pass, but only where the source is registered
    assert names(kind="embedding") == [("p", "embed"), ("p", "any")]
    assert names(source="chatonly") == [("chatonly", "x")]
    with pytest.raises(ValueError, match="kind must be"):
        list_models(kind="vision")
    with pytest.raises(ValueError, match="not supported"):
        list_models(source="nope")


def test_adapters_without_the_hook_are_left_out(sources):
    """An adapter written before ``list_models`` existed keeps working: a
    subclass that does not override it, and a plain factory function."""

    class OldPrompt(AbstractLLMPromptAdapter):
        def execute(self, prompt):
            return prompt

        def is_available(self):
            return True

    class OldEmbedding(AbstractEmbeddingAdapter):
        def execute_one(self, text):
            return [0.0]

    sources(
        prompt={
            "old": OldPrompt,
            "factory": lambda **kw: None,
            "ok": _Lists([("m", None)]),
        },
        embedding={"old": OldEmbedding},
    )
    assert OldPrompt("m", "old").execute("hi") == "hi"
    assert OldEmbedding("m", "old").execute_one("hi") == [0.0]
    expected = [{"source": "ok", "model": "m", "capabilities": None}]
    assert list_models() == expected
    assert list_models(fail_on_error=True) == expected


def test_unreachable_source_is_skipped_or_raised(sources, caplog):
    sources(
        prompt={
            "down": _Lists(error=ConnectionError("no server")),
            "up": _Lists([("m", None)]),
        }
    )
    assert [m["source"] for m in list_models()] == ["up"]
    assert "Could not list the completion models of 'down': no server" in caplog.text
    with pytest.raises(ConnectionError):
        list_models(fail_on_error=True)


def test_ollama_capabilities_come_from_show(monkeypatch):
    class ResponseError(Exception):
        pass

    class Client:
        def __init__(self, host=None, timeout=None):
            pass

        def list(self):
            names = ["chat:latest", "embed:latest", "retired:cloud", "old:latest"]
            return types.SimpleNamespace(
                models=[types.SimpleNamespace(model=n) for n in names]
            )

        def show(self, name):
            if name == "retired:cloud":
                raise ResponseError("retired")
            caps = {"chat:latest": ["completion"], "embed:latest": ["embedding"]}
            return types.SimpleNamespace(capabilities=caps.get(name))

    monkeypatch.setitem(
        sys.modules,
        "ollama",
        types.SimpleNamespace(Client=Client, ResponseError=ResponseError),
    )
    assert _ollama_common.list_ollama_models() == [
        {"model": "chat:latest", "capabilities": ["completion"]},
        {"model": "embed:latest", "capabilities": ["embedding"]},
        {"model": "retired:cloud", "capabilities": None},
        {"model": "old:latest", "capabilities": None},
    ]
    assert [m["model"] for m in list_models(source="ollama", kind="embedding")] == [
        "embed:latest",
        "retired:cloud",
        "old:latest",
    ]


def _sdk(monkeypatch, name, client_class):
    ids = [types.SimpleNamespace(id="a"), types.SimpleNamespace(id="b")]
    client = types.SimpleNamespace(models=types.SimpleNamespace(list=lambda: ids))
    monkeypatch.setitem(
        sys.modules, name, types.SimpleNamespace(**{client_class: lambda **kw: client})
    )


def test_openai_and_anthropic_list_ids(monkeypatch):
    _sdk(monkeypatch, "openai", "OpenAI")
    _sdk(monkeypatch, "anthropic", "Anthropic")
    # OpenAI does not say what a model does: each is listed under both kinds
    assert list_models(source="openai", fail_on_error=True) == [
        {"source": "openai", "model": m, "capabilities": None} for m in "ab"
    ]
    assert list_models(source="anthropic", fail_on_error=True) == [
        {"source": "anthropic", "model": m, "capabilities": ["completion"]}
        for m in "ab"
    ]
    assert list_models(source="anthropic", kind="embedding") == []


def test_source_in_both_dsls():
    expected = list_models(source="eliza")
    assert list(list_models_source(source="eliza")()) == expected
    script = compile('INPUT FROM listModels[source="eliza", kind="completion"]')
    assert list(script()) == expected
