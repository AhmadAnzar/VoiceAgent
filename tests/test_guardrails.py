"""Unit tests for the deterministic emergency guardrail (no network, no services)."""

import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "bot" / "server"))

from guardrails import is_emergency  # noqa: E402


@pytest.mark.parametrize(
    "text",
    [
        "I have chest pain",
        "my father has severe chest pressure",
        "he is having a heart attack",
        "I can't breathe",
        "she cannot breathe properly",
        "difficulty breathing since morning",
        "there is heavy bleeding",
        "it is bleeding a lot",
        "my mother is unconscious",
        "he passed out",
        "she is having a seizure",
        "I think it is a stroke",
        "my child swallowed poison",
        "I want to die",
        "severe allergic reaction",
        "CHEST PAIN!!",
    ],
)
def test_emergency_phrases_are_flagged(text):
    assert is_emergency(text)


@pytest.mark.parametrize(
    "text",
    [
        "I would like to book an appointment tomorrow",
        "do you do root canals and how much",
        "I have a mild headache",
        "my tooth hurts a little",
        "what are your opening hours",
        "I need to cancel my appointment",
        "can I see the dentist on Saturday",
    ],
)
def test_normal_requests_are_not_flagged(text):
    assert not is_emergency(text)
