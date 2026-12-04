"""Environment configuration: .env parsing, precedence and clear errors."""

from __future__ import annotations

import pytest

from app import env


@pytest.fixture()
def fresh_env(monkeypatch, tmp_path):
    """Isolate the module from the developer's real .env and environment."""
    monkeypatch.setattr(env, "_LOADED", False, raising=False)
    monkeypatch.setattr(env, "_VALUES", {}, raising=False)
    for name in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "AI_API_KEY",
                 "ENABLED_SOURCES", "TAKHFIFAN_DATA_DIR", "TAKHFIFAN_ENV_FILE"):
        monkeypatch.delenv(name, raising=False)
    return tmp_path


def test_parses_keys_comments_quotes_and_export(fresh_env):
    path = fresh_env / ".env"
    path.write_text(
        "# a comment\n"
        "\n"
        "PLAIN=value\n"
        "export QUOTED=\"with spaces\"\n"
        "SINGLE='single'\n"
        "EMPTY=\n"
        "BROKEN LINE WITHOUT EQUALS\n",
        encoding="utf-8",
    )
    values = env.parse_env_file(path)
    assert values["PLAIN"] == "value"
    assert values["QUOTED"] == "with spaces"
    assert values["SINGLE"] == "single"
    assert values["EMPTY"] == ""
    assert "BROKEN LINE WITHOUT EQUALS" not in values


def test_process_environment_wins_over_file(fresh_env, monkeypatch):
    path = fresh_env / ".env"
    path.write_text("TELEGRAM_CHAT_ID=from-file\n", encoding="utf-8")
    monkeypatch.setattr(env, "_LOADED", False, raising=False)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "from-process")
    env.load(path)
    assert env.value("TELEGRAM_CHAT_ID") == "from-process"


def test_missing_file_is_not_an_error(fresh_env):
    env.load(fresh_env / "does-not-exist.env")
    assert env.value("ANYTHING", "fallback") == "fallback"


def test_flag_parsing(fresh_env):
    path = fresh_env / ".env"
    path.write_text("ON=true\nOFF=0\n", encoding="utf-8")
    env.load(path)
    assert env.flag("ON") is True
    assert env.flag("OFF") is False
    assert env.flag("MISSING", True) is True


def test_require_raises_actionable_message(fresh_env):
    with pytest.raises(env.ConfigError) as excinfo:
        env.require(["TELEGRAM_BOT_TOKEN"])
    assert "TELEGRAM_BOT_TOKEN" in str(excinfo.value)
    assert ".env.example" in str(excinfo.value)


def test_settings_read_telegram_token_from_environment(db, fresh_env, monkeypatch):
    from app.config import Settings

    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456:ENV-TOKEN")
    settings = Settings(db)
    assert settings.telegram_token == "123456:ENV-TOKEN"


def test_ai_settings_read_key_from_environment(db, fresh_env, monkeypatch):
    from app.ai.settings import AISettings

    monkeypatch.setenv("AI_API_KEY", "env-key")
    settings = AISettings(db)
    assert settings.api_key == "env-key"
    assert settings.is_configured is True
