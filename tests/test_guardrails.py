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
        "my chest hurts",
        "he is having a heart attack",
        "I can't breathe",
        "I can’t breathe",  # curly apostrophe, as speech-to-text often emits
        "she cannot breathe properly",
        "I'm having trouble breathing",
        "difficulty breathing since morning",
        "he stopped breathing",
        "there is heavy bleeding",
        "it is bleeding a lot",
        "the bleeding won't stop",
        "bleeding won’t stop",
        "he is coughing up blood",
        "my mother is unconscious",
        "he passed out",
        "she is having a seizure",
        "I think it is a stroke",
        "he might be having a stroke",
        "my child swallowed poison",
        "she drank some bleach",
        "he took an overdose",
        "I want to die",
        "I want to kill myself",
        "severe allergic reaction",
        "her throat is closing",
        "he is choking",
        "CHEST PAIN!!",
        "chest   pain",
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
        "I have severe tooth pain, can I see the dentist today",  # a dental clinic hears this daily
        "I have severe pain in my knee since last week",
        "what are your opening hours",
        "I need to cancel my appointment",
        "can I see the dentist on Saturday",
        "I had a stroke of luck getting through",
        "I got a rash from poison ivy",
        "my gums bleed a little when I brush",
        "is the clinic good for blood pressure checks",
        "I fainted once last year, can I get a check-up",  # history, not a current emergency
    ],
)
def test_normal_requests_are_not_flagged(text):
    assert not is_emergency(text)


@pytest.mark.parametrize(
    "text",
    [
        "मेरे सीने में दर्द है",
        "उन्हें दिल का दौरा पड़ा है",
        "मुझे सांस नहीं आ रही",
        "वो बेहोश हो गए",
        "खून बह रहा है",
        "ನನಗೆ ಎದೆ ನೋವು ಇದೆ",
        "ಉಸಿರಾಡಲು ಕಷ್ಟವಾಗುತ್ತಿದೆ",
        "ಅವರಿಗೆ ಪ್ರಜ್ಞೆ ತಪ್ಪಿದೆ",
    ],
)
def test_hindi_and_kannada_emergencies_are_flagged(text):
    assert is_emergency(text)


@pytest.mark.parametrize(
    "text",
    [
        "मुझे कल डॉक्टर से मिलना है",
        "ನನಗೆ ನಾಳೆ ಡಾಕ್ಟರ್ ಅಪಾಯಿಂಟ್ಮೆಂಟ್ ಬೇಕು",
    ],
)
def test_ordinary_hindi_and_kannada_requests_are_not_flagged(text):
    assert not is_emergency(text)
