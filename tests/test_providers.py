from types import SimpleNamespace

import pytest

from instructional_assistant.config import Settings
from instructional_assistant.providers import (
    PROVIDERS,
    ChatClient,
    ChatError,
    friendly_error,
    privacy_summary,
)


def test_every_provider_is_complete():
    for p in PROVIDERS.values():
        assert p.label and p.where
        if not p.editable_url:
            assert p.default_model, p.id
        if p.needs_key:
            assert p.key_env


def test_missing_key_gives_plain_message():
    with pytest.raises(ChatError, match="API key"):
        ChatClient(PROVIDERS["openai"], api_key="")


def test_local_needs_no_key_but_needs_address():
    ChatClient(PROVIDERS["local"], api_key="", base_url="http://localhost:8080/v1")
    with pytest.raises(ChatError, match="model name"):
        ChatClient(PROVIDERS["custom"], api_key="k", base_url="https://example.invalid/v1")


class FakeStream:
    def __init__(self, pieces):
        self.pieces = pieces

    def __iter__(self):
        for p in self.pieces:
            yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=p))])


def test_openai_compatible_stream_and_request_shape():
    sent = {}

    class FakeCompletions:
        def create(self, **kw):
            sent.update(kw)
            return FakeStream(["A data block ", "stores values [1]."])

    client = ChatClient(PROVIDERS["local"], "", base_url="http://localhost:8080/v1")
    client._client = SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions()))
    out = "".join(client.stream("system text", [{"role": "user", "content": "q"}]))
    assert out == "A data block stores values [1]."
    assert sent["messages"][0] == {"role": "system", "content": "system text"}
    assert sent["model"] == "local" and "max_tokens" in sent


def test_errors_become_readable():
    msg = friendly_error(Exception("Error code: 401 - invalid api key"), PROVIDERS["gemini"])
    assert "did not accept the API key" in msg
    msg = friendly_error(Exception("Connection error."), PROVIDERS["local"])
    assert "local server" in msg


def test_privacy_summary_cloud_and_local():
    s = Settings()
    s.documents_folder = "C:/docs"
    live = privacy_summary(s)  # default: live voice with OpenAI, listening to the class
    assert live["cloud"] and any(l["what"] == "Class speech" for l in live["lines"])
    assert live["lines"][0]["where"].startswith("this computer")
    s.engine = "pipeline"
    cloud = privacy_summary(s)
    assert cloud["cloud"] and "OpenAI" in cloud["badge"]
    assert any("matching passages go to OpenAI" in l["where"] for l in cloud["lines"])

    s.provider, s.base_url = "local", "http://localhost:8080/v1"
    local = privacy_summary(s)
    assert not local["cloud"] and local["badge"].startswith("Local: nothing leaves")

    s.speech_to_text = "cloud"  # local provider has no cloud transcription, so audio stays local
    assert not privacy_summary(s)["cloud"]

    s.engine, s.realtime_url = "realtime", "ws://teaching-server.local:8765/v1"
    net = privacy_summary(s)
    assert not net["cloud"] and "network" in net["badge"]
