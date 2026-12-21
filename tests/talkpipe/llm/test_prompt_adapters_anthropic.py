import logging
from typing import ClassVar

import pytest

from prompt_adapter_contract_suite import (
    PromptAdapterSpec,
    run_shared_live_contract_checks,
    run_shared_offline_contract_checks,
)
from talkpipe.llm.prompt_adapters import AnthropicPromptAdapter


def _patch_anthropic_constructor(monkeypatch):
    class DummyMessages:
        @staticmethod
        def create(**_kwargs):
            return None

    class DummyClient:
        messages = DummyMessages()

    class DummyAnthropic:
        class Anthropic:
            def __new__(cls, **_kwargs):
                return DummyClient()

    monkeypatch.setattr(
        AnthropicPromptAdapter,
        "_require_dependency",
        lambda *_args, **_kwargs: DummyAnthropic,
    )


def _patch_anthropic_execute(monkeypatch, adapter, response_text: str):
    class TextBlock:
        text = response_text

    class DummyResponse:
        content: ClassVar[list] = [TextBlock()]

    monkeypatch.setattr(adapter, "_messages_create", lambda **_kwargs: DummyResponse())


ANTHROPIC_SPEC = PromptAdapterSpec(
    name="anthropic",
    adapter_cls=AnthropicPromptAdapter,
    model="claude-3-5-haiku-latest",
    source="anthropic",
    availability_fixture="requires_anthropic",
    constructor_patch=_patch_anthropic_constructor,
    execute_patch=_patch_anthropic_execute,
)


def test_anthropic_shared_offline_contract(monkeypatch):
    run_shared_offline_contract_checks(ANTHROPIC_SPEC, monkeypatch)


def test_anthropic_shared_live_contract(request):
    run_shared_live_contract_checks(ANTHROPIC_SPEC, request)


def test_anthropic_execute_includes_summary_in_system_and_messages(monkeypatch):
    _patch_anthropic_constructor(monkeypatch)
    adapter = AnthropicPromptAdapter(
        "claude-3-5-haiku-latest", memory_mode="summary_deterministic"
    )
    adapter._summary_message = {"role": "system", "content": "Older summary"}
    adapter._messages = [{"role": "assistant", "content": "recent"}]
    captured = {}

    class TextBlock:
        text = "ok"

    class DummyResponse:
        content: ClassVar[list] = [TextBlock()]

    def fake_messages_create(**kwargs):
        captured.update(kwargs)
        return DummyResponse()

    monkeypatch.setattr(adapter, "_compact_context_if_needed", lambda: None)
    monkeypatch.setattr(adapter, "_messages_create", fake_messages_create)
    result = adapter.execute("new prompt")

    assert result == "ok"
    assert "Conversation memory:\nOlder summary" in captured["system"]
    assert any(
        msg["role"] == "assistant"
        and "Conversation memory:\nOlder summary" in msg["content"]
        for msg in captured["messages"]
    )


def _capture_messages_create(monkeypatch, adapter, response_text: str) -> dict:
    class TextBlock:
        text = response_text

    class DummyResponse:
        content: ClassVar[list] = [TextBlock()]

    captured = {}

    def fake_messages_create(**kwargs):
        captured.update(kwargs)
        return DummyResponse()

    monkeypatch.setattr(adapter, "_messages_create", fake_messages_create)
    return captured


def test_anthropic_execute_drops_explicit_temperature_with_warning(monkeypatch, caplog):
    # anthropic SDK 1.x removed temperature from Messages.create(); sending
    # it raises TypeError. A configured temperature must be dropped, loudly.
    _patch_anthropic_constructor(monkeypatch)
    adapter = AnthropicPromptAdapter("claude-3-5-haiku-latest", temperature=0.7)
    captured = _capture_messages_create(monkeypatch, adapter, "ok")

    with caplog.at_level(logging.WARNING):
        assert adapter.execute("prompt") == "ok"

    assert "temperature" not in captured
    assert "no longer supports the temperature parameter" in caplog.text


def test_anthropic_complete_text_without_context_drops_temperature(monkeypatch, caplog):
    _patch_anthropic_constructor(monkeypatch)
    adapter = AnthropicPromptAdapter("claude-3-5-haiku-latest")
    captured = _capture_messages_create(monkeypatch, adapter, "ok")

    with caplog.at_level(logging.WARNING):
        result = adapter.complete_text_without_context(
            "summarize", temperature=0.2, max_tokens=8
        )

    assert result == "ok"
    assert "temperature" not in captured
    assert "no longer supports the temperature parameter" in caplog.text


def test_anthropic_no_temperature_warning_when_none_requested(monkeypatch, caplog):
    _patch_anthropic_constructor(monkeypatch)
    adapter = AnthropicPromptAdapter("claude-3-5-haiku-latest")
    captured = _capture_messages_create(monkeypatch, adapter, "ok")

    with caplog.at_level(logging.WARNING):
        assert adapter.execute("prompt") == "ok"
        assert adapter.complete_text_without_context("summarize", max_tokens=8) == "ok"

    assert "temperature" not in captured
    assert "temperature" not in caplog.text


def test_anthropic_execute_without_max_tokens_keeps_4096(monkeypatch):
    _patch_anthropic_constructor(monkeypatch)
    adapter = AnthropicPromptAdapter("claude-3-5-haiku-latest")
    captured = _capture_messages_create(monkeypatch, adapter, "ok")

    assert adapter.execute("prompt") == "ok"
    assert captured["max_tokens"] == 4096
    assert set(captured) == {"model", "messages", "max_tokens", "system"}


def test_anthropic_execute_max_tokens_replaces_4096(monkeypatch):
    _patch_anthropic_constructor(monkeypatch)
    adapter = AnthropicPromptAdapter("claude-3-5-haiku-latest", max_tokens=1024)
    captured = _capture_messages_create(monkeypatch, adapter, "ok")

    assert adapter.execute("prompt") == "ok"
    assert captured["max_tokens"] == 1024


def _adapter_whose_api_raises(monkeypatch, error):
    _patch_anthropic_constructor(monkeypatch)
    adapter = AnthropicPromptAdapter("claude-3-5-haiku-latest")

    def create(**_kwargs):
        raise error

    monkeypatch.setattr(adapter.client.messages, "create", create)
    return adapter


@pytest.mark.parametrize(
    "message",
    [
        "Could not resolve authentication method. Expected one of api_key",
        "Error code: 401 - {'type': 'authentication_error'}",
    ],
)
def test_anthropic_authentication_failure_names_the_api_key(monkeypatch, message):
    error = TypeError(message)
    adapter = _adapter_whose_api_raises(monkeypatch, error)

    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY") as raised:
        adapter.execute("hello")
    assert raised.value.__cause__ is error


def test_anthropic_other_api_errors_are_not_rewritten(monkeypatch):
    error = ValueError("Error code: 529 - overloaded")
    adapter = _adapter_whose_api_raises(monkeypatch, error)

    with pytest.raises(ValueError, match="overloaded") as raised:
        adapter.execute("hello")
    assert raised.value is error
