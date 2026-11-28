"""Unit tests for call outcome and latency summarising (no network)."""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "bot" / "server"))

from calllog import CallRecorder, percentile  # noqa: E402


def msgs(*pairs):
    return [{"role": r, "content": c} for r, c in pairs]


def tool_round(name, result, call_id="c1"):
    return [
        {"role": "assistant", "content": None, "tool_calls": [{"id": call_id, "function": {"name": name, "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": call_id, "content": result},
    ]


def test_percentile_basics():
    assert percentile([], 50) is None
    assert percentile([1.2], 95) == 1200
    values = [0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3, 2.5]
    assert 850 <= percentile(values, 50) <= 950
    assert percentile(values, 95) > 1300


def test_booked_outcome_and_transcript():
    r = CallRecorder()
    m = (
        [{"role": "system", "content": "secret prompt"}]
        + msgs(("user", "Book Dr Rao tomorrow"))
        + tool_round("find_slots", '[{"starts_at":"x"}]')
        + tool_round("book_appointment", '[{"appointment_id":5}]', "c2")
        + msgs(("assistant", "You are booked."))
    )
    p = r.build_payload(m)
    assert p["outcome"] == "booked"
    assert "secret prompt" not in p["transcript"]
    assert "Caller: Book Dr Rao tomorrow" in p["transcript"]
    assert "Receptionist: You are booked." in p["transcript"]
    assert p["turns"] == 1


def test_failed_booking_is_not_counted_as_booked():
    r = CallRecorder()
    m = (
        msgs(("user", "book it"))
        + tool_round("find_slots", "[{}]")
        + tool_round("book_appointment", "NodeOperationError: slot_unavailable: taken", "c2")
    )
    assert r.build_payload(m)["outcome"] == "availability"


def test_emergency_overrides_everything():
    r = CallRecorder()
    r.emergency = True
    assert r.build_payload(msgs(("user", "chest pain")))["outcome"] == "emergency"


def test_no_user_speech_is_dropped_and_odd_messages_are_ignored():
    r = CallRecorder()
    assert r.build_payload([{"role": "system", "content": "x"}, object()])["outcome"] == "dropped"
    assert r.build_payload(msgs(("user", "hello")))["outcome"] == "other"


def test_latency_percentiles_in_payload():
    r = CallRecorder()
    for s in (0.8, 0.9, 1.0, 1.4):
        r.add_latency(s)
    p = r.build_payload(msgs(("user", "hi")))
    assert p["latency_ms_p50"] == 950
    assert p["latency_ms_p95"] >= 1300


import pytest  # noqa: E402

from calllog import tool_succeeded  # noqa: E402


@pytest.mark.parametrize(
    "result",
    [
        '{"success": false, "message": "slot taken"}',
        "Unauthorized",
        "Request timed out",
        "Slot unavailable: that time is not open",
        '{"error": "boom"}',
        "HTTP 500 Internal Server Error",
        "",
        "NodeOperationError: slot_unavailable: that slot was just taken",
    ],
)
def test_failure_shapes_are_never_counted_as_booked(result):
    assert not tool_succeeded("book_appointment", result)
    r = CallRecorder()
    m = msgs(("user", "book it")) + tool_round("book_appointment", result)
    assert r.build_payload(m)["outcome"] == "other"


def test_each_write_tool_needs_its_own_success_marker():
    assert tool_succeeded("book_appointment", '[{"appointment_id":7}]')
    assert tool_succeeded("cancel_appointment", '[{"appointment_id":7,"status":"cancelled"}]')
    assert tool_succeeded("request_callback", '[{"callback_id":3}]')
    assert not tool_succeeded("cancel_appointment", '[{"appointment_id":7,"status":"booked"}]')
    assert not tool_succeeded("request_callback", '[{"id":3}]')
    assert tool_succeeded("find_slots", "[]")
    assert not tool_succeeded("find_slots", "Service unavailable")


def test_emergency_phrase_is_recorded_even_though_the_llm_never_saw_it():
    r = CallRecorder()
    r.emergency = True
    r.emergency_utterances.append("I have severe chest pain")
    p = r.build_payload(msgs(("assistant", "Hello, how can I help?")))
    assert p["outcome"] == "emergency"
    assert "I have severe chest pain" in p["transcript"]
    assert p["turns"] == 1
