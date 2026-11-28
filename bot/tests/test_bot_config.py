"""Startup configuration checks and the prompt builder (no network, no services)."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from voiceagent import config
from voiceagent.prompts import CLINIC_NAME, GREETING_INSTRUCTION, build_system_prompt, calendar_text

SETTINGS = [
    "GROQ_API_KEY",
    "GROQ_MODEL",
    "SARVAM_API_KEY",
    "SARVAM_VOICE_ID",
    "VOICE_PROVIDER",
    "STT_PROVIDER",
    "TTS_PROVIDER",
]


@pytest.fixture(autouse=True)
def blank_environment(monkeypatch):
    # importing config loads bot/.env into the process; every test starts from nothing
    for name in SETTINGS:
        monkeypatch.delenv(name, raising=False)


def test_groq_settings_are_always_required():
    with pytest.raises(RuntimeError) as e:
        config.check_config()
    assert "GROQ_API_KEY" in str(e.value) and "GROQ_MODEL" in str(e.value)


def test_default_groq_setup_is_complete_with_two_settings(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.setenv("GROQ_MODEL", "m")
    config.check_config()


def test_sarvam_speech_needs_its_key_and_voice(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.setenv("GROQ_MODEL", "m")
    monkeypatch.setenv("TTS_PROVIDER", "sarvam")
    with pytest.raises(RuntimeError) as e:
        config.check_config()
    assert "SARVAM_API_KEY" in str(e.value) and "SARVAM_VOICE_ID" in str(e.value)
    monkeypatch.setenv("SARVAM_API_KEY", "s")
    monkeypatch.setenv("SARVAM_VOICE_ID", "shubh")
    config.check_config()


def test_sarvam_speech_to_text_alone_needs_only_the_key(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.setenv("GROQ_MODEL", "m")
    monkeypatch.setenv("STT_PROVIDER", "sarvam")
    with pytest.raises(RuntimeError) as e:
        config.check_config()
    assert "SARVAM_API_KEY" in str(e.value) and "SARVAM_VOICE_ID" not in str(e.value)


def test_env_helper_rejects_missing_and_blank_values(monkeypatch):
    with pytest.raises(RuntimeError):
        config.env("GROQ_MODEL")
    monkeypatch.setenv("GROQ_MODEL", "")
    with pytest.raises(RuntimeError):
        config.env("GROQ_MODEL")
    monkeypatch.setenv("GROQ_MODEL", "some/model")
    assert config.env("GROQ_MODEL") == "some/model"


def test_prompt_is_fully_filled_in_and_has_todays_date():
    prompt = build_system_prompt()
    assert "{" not in prompt and "}" not in prompt, "an unfilled placeholder would be spoken aloud"
    assert CLINIC_NAME in prompt
    assert datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%A") in prompt


def test_greeting_asks_for_a_consent_line():
    assert "recorded" in GREETING_INSTRUCTION


def test_the_calendar_names_each_coming_day_correctly():
    saturday = datetime(2026, 11, 28, 10, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
    text = calendar_text(saturday)
    assert text.startswith("Sunday 29 November, Monday 30 November, Tuesday 01 December")
    assert text.count(",") == 7, "eight days"


def test_the_calendar_crosses_a_year_end_and_a_leap_day():
    assert (
        calendar_text(datetime(2026, 12, 31, tzinfo=ZoneInfo("Asia/Kolkata")), 1)
        == "Friday 01 January"
    )
    assert (
        calendar_text(datetime(2028, 2, 28, tzinfo=ZoneInfo("Asia/Kolkata")), 2)
        == "Tuesday 29 February, Wednesday 01 March"
    )


def test_the_prompt_contains_the_calendar():
    assert (
        "The next days are:" in build_system_prompt() and "{calendar}" not in build_system_prompt()
    )
