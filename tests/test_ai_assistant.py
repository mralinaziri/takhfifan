"""Tests for the self-healing AI assistant, its client and every repair tool."""

from __future__ import annotations

import json

import pytest

from app.ai.assistant import AIAssistant
from app.ai.client import AIClient, AIError
from app.ai.settings import AISettings, mask_api_key, normalize_base_url
from app.ai.tools import HealingTools
from app.sources.base import SourceStatus


# --------------------------------------------------------------------------- #
# fakes
# --------------------------------------------------------------------------- #
class FakeSecrets:
    def __init__(self):
        self.data: dict[str, str] = {}

    def get(self, key: str, default: str = "") -> str:
        return self.data.get(key, default)

    def set(self, key: str, value: str) -> None:
        self.data[key] = value

    def delete(self, key: str) -> None:
        self.data.pop(key, None)


class FakeSettings:
    def __init__(self, **values):
        self.values = dict(values)

    def get(self, key, default=None):
        return self.values.get(key, default)

    def set(self, key, value, persist: bool = True):
        self.values[key] = value

    @property
    def enabled_sources(self):
        return [name for name in ("digikala", "technolife", "torob", "emalls")
                if self.values.get(f"source_{name}", True)]


class FakeAdapter:
    def __init__(self, status: SourceStatus):
        self.status = status

    def health_check(self):
        return self.status


class FakePipeline:
    def __init__(self, adapters):
        self.adapters = adapters


class FakeScheduler:
    def status(self):
        return {"running": True, "paused": False, "failures": 0}


def make_tools(db, *, sources=None, settings=None):
    return HealingTools(
        db=db,
        settings=settings or FakeSettings(),
        pipeline=FakePipeline(sources or {}),
        scheduler=FakeScheduler(),
    )


# --------------------------------------------------------------------------- #
# settings + client
# --------------------------------------------------------------------------- #
def test_base_url_and_key_mask():
    assert normalize_base_url("api.example.com/v1/") == "https://api.example.com/v1"
    assert normalize_base_url("https://x.dev/v1/chat/completions") == "https://x.dev/v1"
    assert mask_api_key("sk-1234567890abcd").endswith("abcd")
    assert "1234567890" not in mask_api_key("sk-1234567890abcd")
    assert mask_api_key("") == ""


def test_ai_settings_keeps_key_out_of_database(db):
    secrets = FakeSecrets()
    settings = AISettings(db, secrets)
    settings.base_url = "https://api.example.com/v1/"
    settings.model = "test-model"
    settings.api_key = "sk-secret-value-1234"

    assert settings.base_url == "https://api.example.com/v1"
    assert settings.is_configured is True
    assert secrets.get("ai_api_key") == "sk-secret-value-1234"
    assert db.get_setting("ai_api_key") is None
    summary = settings.summary()
    assert summary["api_key"] == "set"
    assert "sk-secret" not in json.dumps(summary)


def test_client_endpoint_and_connection(monkeypatch):
    client = AIClient("https://x.dev/v1/", "sk-key", "m")
    assert client.endpoint() == "https://x.dev/v1/chat/completions"

    seen = {}

    def fake_chat(messages, **kwargs):
        seen["messages"] = messages
        return {"choices": [{"message": {"content": "OK"}}]}

    monkeypatch.setattr(client, "chat", fake_chat)
    ok, message = client.test_connection()
    assert ok is True and "m" in message and "OK" in message


def test_client_requires_key():
    with pytest.raises(AIError):
        AIClient("https://x.dev/v1", "", "m").chat([{"role": "user", "content": "hi"}])


# --------------------------------------------------------------------------- #
# tool: stuck scans
# --------------------------------------------------------------------------- #
def test_close_stuck_scans_closes_all_running_rows(db):
    for source in ("digikala", "torob", "emalls"):
        db.start_scan(source)
    assert db.running_scan_count() == 3

    result = make_tools(db).close_stuck_scans()

    assert result["ok"] is True
    assert result["found"] == 3 and result["closed"] == 3
    assert db.running_scan_count() == 0
    assert all(row["status"] == "failed" for row in db.recent_scans(10))


# --------------------------------------------------------------------------- #
# tool: sources
# --------------------------------------------------------------------------- #
def test_test_sources_disables_captcha_source(monkeypatch, db):
    monkeypatch.setattr("app.ai.tools.socket.getaddrinfo", lambda *a, **k: [])
    settings = FakeSettings(source_torob=True, source_digikala=True)
    adapters = {
        "torob": FakeAdapter(SourceStatus(False, 90, "ترب مسدود شد", "arcaptcha 490", 0)),
        "digikala": FakeAdapter(SourceStatus(True, 120, "اتصال برقرار است", "ok", 5)),
    }
    tools = make_tools(db, sources=adapters, settings=settings)

    result = tools.test_sources(disable_broken=True)

    assert result["results"]["torob"]["captcha"] is True
    assert result["results"]["torob"]["ok"] is False
    assert result["results"]["digikala"]["ok"] is True
    assert "torob" in result["disabled"]
    assert settings.get("source_torob") is False
    assert settings.get("source_digikala") is True


def test_test_sources_can_leave_settings_untouched(monkeypatch, db):
    monkeypatch.setattr("app.ai.tools.socket.getaddrinfo", lambda *a, **k: [])
    settings = FakeSettings(source_torob=True)
    tools = make_tools(db, settings=settings,
                       sources={"torob": FakeAdapter(SourceStatus(False, 5, "down", "dns"))})
    result = tools.test_sources(disable_broken=False)
    assert result["disabled"] == []
    assert settings.get("source_torob") is True


def test_test_sources_keeps_source_on_transient_error(monkeypatch, db):
    """DNS, timeout, empty response and rate limits must never auto-disable."""
    monkeypatch.setattr("app.ai.tools.socket.getaddrinfo", lambda *a, **k: [])
    cases = [
        SourceStatus(False, 0, "اتصال برقرار نشد", "Could not resolve host: api.digikala.com", 0),
        SourceStatus(False, 0, "زمان پاسخ تمام شد", "ReadTimeout: 30s", 0),
        SourceStatus(False, 60, "پاسخی دریافت نشد", "empty search", 0),
        SourceStatus(False, 0, "محدودیت نرخ", "HTTP 429 too many requests", 0),
        SourceStatus(False, 0, "خطای سرور", "HTTP 503", 0),
    ]
    for status in cases:
        settings = FakeSettings(source_digikala=True)
        tools = make_tools(db, settings=settings,
                           sources={"digikala": FakeAdapter(status)})
        result = tools.test_sources(disable_broken=True)
        assert result["disabled"] == [], status
        assert result["results"]["digikala"]["definite_block"] is False
        assert result["results"]["digikala"]["auto_disable"] == "skipped_transient"
        assert settings.get("source_digikala") is True


def test_test_sources_disables_definite_403_block(monkeypatch, db):
    monkeypatch.setattr("app.ai.tools.socket.getaddrinfo", lambda *a, **k: [])
    settings = FakeSettings(source_torob=True)
    tools = make_tools(
        db, settings=settings,
        sources={"torob": FakeAdapter(SourceStatus(False, 30, "مسدود شد", "HTTP 403", 0))},
    )
    result = tools.test_sources(disable_broken=True)
    assert result["results"]["torob"]["definite_block"] is True
    assert result["disabled"] == ["torob"]
    assert settings.get("source_torob") is False


# --------------------------------------------------------------------------- #
# chat loop
# --------------------------------------------------------------------------- #
def configured_assistant(db, tools):
    settings = AISettings(db, FakeSecrets())
    settings.base_url = "https://api.example.com/v1"
    settings.model = "m"
    settings.api_key = "sk-test-key"
    return AIAssistant(settings, tools)


class FakeChatClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def chat(self, messages, **kwargs):
        self.calls.append(messages)
        return self.responses.pop(0)


def test_chat_runs_tool_then_answers(db):
    for source in ("digikala", "torob"):
        db.start_scan(source)
    assistant = configured_assistant(db, make_tools(db))
    fake = FakeChatClient([
        {"choices": [{"message": {
            "content": "",
            "tool_calls": [{"id": "call-1", "type": "function",
                            "function": {"name": "close_stuck_scans", "arguments": "{}"}}],
        }}]},
        {"choices": [{"message": {"content": "دو اسکن گیرکرده بسته شد."}}]},
    ])
    assistant._client = lambda: fake
    events = []
    result = assistant.chat("اسکن‌ها گیر کرده", on_event=events.append)

    assert result["ok"] is True
    assert "دو اسکن" in result["message"]
    assert events and events[0]["tool"] == "close_stuck_scans"
    assert db.running_scan_count() == 0
    # the tool result was fed back to the model
    tool_messages = [m for m in fake.calls[-1] if m.get("role") == "tool"]
    assert tool_messages


def test_chat_reports_missing_key(db):
    settings = AISettings(db, FakeSecrets())
    assistant = AIAssistant(settings, make_tools(db))
    result = assistant.chat("سلام")
    assert result["ok"] is False
    assert "کلید" in result["message"]


def test_chat_survives_provider_error(db):
    from app.ai.client import AIError

    assistant = configured_assistant(db, make_tools(db))

    class Broken:
        def chat(self, *a, **k):
            raise AIError("سرویس در دسترس نیست")

    assistant._client = lambda: Broken()
    result = assistant.chat("سلام")
    assert result["ok"] is False
    assert "در دسترس" in result["message"]


def test_system_status_snapshot_has_all_sections(db):
    status = make_tools(db).system_status()
    assert status["ok"] is True
    assert set(status["sources"]) == {"digikala", "technolife", "torob", "emalls"}
    assert status["scans"]["running"] == 0
    assert status["monitor"]["running"] is True
