"""Startup configuration checks and the prompt builder (no network, no services)."""

import pathlib
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "bot" / "server"))

import bot  # noqa: E402
from prompts import CLINIC_NAME, GREETING_INSTRUCTION, build_system_prompt  # noqa: E402

SETTINGS = ["GROQ_API_KEY", "GROQ_MODEL", "SARVAM_API_KEY", "SARVAM_VOICE_ID", "VOICE_PROVIDER", "STT_PROVIDER", "TTS_PROVIDER"]


@pytest.fixture(autouse=True)
def blank_environment(monkeypatch):
    # importing bot loads bot/server/.env into the process; every test starts from nothing
    for name in SETTINGS:
        monkeypatch.delenv(name, raising=False)


def test_groq_settings_are_always_required():
    with pytest.raises(RuntimeError) as e:
        bot.check_config()
    assert "GROQ_API_KEY" in str(e.value) and "GROQ_MODEL" in str(e.value)


def test_default_groq_setup_is_complete_with_two_settings(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.setenv("GROQ_MODEL", "m")
    bot.check_config()


def test_sarvam_speech_needs_its_key_and_voice(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.setenv("GROQ_MODEL", "m")
    monkeypatch.setenv("TTS_PROVIDER", "sarvam")
    with pytest.raises(RuntimeError) as e:
        bot.check_config()
    assert "SARVAM_API_KEY" in str(e.value) and "SARVAM_VOICE_ID" in str(e.value)
    monkeypatch.setenv("SARVAM_API_KEY", "s")
    monkeypatch.setenv("SARVAM_VOICE_ID", "shubh")
    bot.check_config()


def test_sarvam_speech_to_text_alone_needs_only_the_key(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.setenv("GROQ_MODEL", "m")
    monkeypatch.setenv("STT_PROVIDER", "sarvam")
    with pytest.raises(RuntimeError) as e:
        bot.check_config()
    assert "SARVAM_API_KEY" in str(e.value) and "SARVAM_VOICE_ID" not in str(e.value)


def test_env_helper_rejects_missing_and_blank_values(monkeypatch):
    with pytest.raises(RuntimeError):
        bot.env("GROQ_MODEL")
    monkeypatch.setenv("GROQ_MODEL", "")
    with pytest.raises(RuntimeError):
        bot.env("GROQ_MODEL")
    monkeypatch.setenv("GROQ_MODEL", "some/model")
    assert bot.env("GROQ_MODEL") == "some/model"


def test_prompt_is_fully_filled_in_and_has_todays_date():
    prompt = build_system_prompt()
    assert "{" not in prompt and "}" not in prompt, "an unfilled placeholder would be spoken aloud"
    assert CLINIC_NAME in prompt
    assert datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%A") in prompt


def test_greeting_asks_for_a_consent_line():
    assert "recorded" in GREETING_INSTRUCTION
