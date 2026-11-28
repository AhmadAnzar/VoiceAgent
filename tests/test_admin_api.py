"""admin_api(): the single entry point the dashboard calls. Outcomes are data, never database errors."""

import json

import pytest


def call(cur, action, args):
    cur.execute("SELECT admin_api(%s, %s::jsonb)", (action, json.dumps(args)))
    out = cur.fetchone()[0]
    return out if isinstance(out, dict) else json.loads(out)


def a_slot(cur, n=1, doctor_id=1):
    cur.execute("SELECT starts_at FROM find_slots(%s, now(), now() + interval '9 days', %s)", (doctor_id, n))
    rows = [r[0].isoformat() for r in cur.fetchall()]
    assert len(rows) == n
    return rows if n > 1 else rows[0]


# ---- success shapes -----------------------------------------------------------------------------
def test_slots_returns_a_labelled_list_for_a_working_day(cur):
    cur.execute("SELECT (starts_at AT TIME ZONE 'Asia/Kolkata')::date FROM find_slots(1, now(), now() + interval '9 days', 1)")
    day = cur.fetchone()[0].isoformat()
    out = call(cur, "slots", {"doctor_id": 1, "date": day})
    assert out["ok"] is True and len(out["data"]) > 5
    assert set(out["data"][0]) == {"starts_at", "label"}
    assert out["data"][0]["starts_at"].endswith("+05:30")


def test_slots_for_a_day_with_no_working_hours_is_an_empty_list(cur):
    cur.execute(
        "SELECT d::date FROM generate_series(current_date + 1, current_date + 8, interval '1 day') d "
        "WHERE extract(dow FROM d) = 0 LIMIT 1")
    sunday = cur.fetchone()[0].isoformat()
    assert call(cur, "slots", {"doctor_id": 1, "date": sunday}) == {"ok": True, "data": []}


def test_book_returns_the_new_appointment_marked_manual(cur):
    out = call(cur, "book", {"doctor_id": 1, "starts_at": a_slot(cur), "patient_name": "Api Person", "phone": "9876543210"})
    assert out["ok"] is True
    assert out["data"]["source"] == "manual" and out["data"]["patient_name"] == "Api Person"


def test_cancel_block_unblock_and_callback_round_trip(cur):
    booked = call(cur, "book", {"doctor_id": 1, "starts_at": a_slot(cur), "patient_name": "Round Trip", "phone": "9876543210"})
    cancelled = call(cur, "cancel", {"appointment_id": booked["data"]["id"]})
    assert cancelled["data"]["status"] == "cancelled"

    start = a_slot(cur)
    blocked = call(cur, "block", {"doctor_id": 1, "from": start, "to": start.replace("T", "T"), "reason": "x"})
    assert blocked["ok"] is False and "invalid_range" in blocked["error"], "equal start and end is refused"

    cur.execute("SELECT (now() + interval '3 days')::text, (now() + interval '3 days 2 hours')::text")
    f, t = cur.fetchone()
    blocked = call(cur, "block", {"doctor_id": 1, "from": f, "to": t, "reason": "Training"})
    assert blocked["ok"] is True
    assert call(cur, "unblock", {"id": blocked["data"]["id"]})["ok"] is True

    cur.execute("INSERT INTO callbacks (clinic_id, name, reason) VALUES (1, 'Cb', 'r') RETURNING id")
    assert call(cur, "callback_done", {"id": cur.fetchone()[0]})["data"]["status"] == "done"


def test_answer_and_dismiss(cur):
    cur.execute("SELECT id FROM log_unanswered_question('Is parking free?')")
    q1 = cur.fetchone()[0]
    out = call(cur, "answer", {"id": q1, "answer": "Yes, two-wheeler parking is free."})
    assert out["data"]["status"] == "answered"
    cur.execute("SELECT id FROM log_unanswered_question('Do you sell medicines?')")
    q2 = cur.fetchone()[0]
    assert call(cur, "answer", {"id": q2, "dismiss": True})["data"]["status"] == "dismissed"


# ---- errors come back as readable data ----------------------------------------------------------
@pytest.mark.parametrize(
    "action,args,expected",
    [
        ("book", {"doctor_id": 1, "starts_at": "2030-01-01T10:00:00+05:30", "patient_name": "X Y", "phone": "12"}, "invalid_phone"),
        ("book", {"doctor_id": 1, "starts_at": "2030-01-01T10:00:00+05:30", "patient_name": " ", "phone": "9876543210"}, "invalid_name"),
        ("book", {"doctor_id": 1, "starts_at": "2030-01-01T03:07:00+05:30", "patient_name": "Off Hours", "phone": "9876543210"}, "slot_unavailable"),
        ("cancel", {"appointment_id": -1}, "not_found"),
        ("unblock", {"id": -1}, "not_found"),
        ("callback_done", {"id": -1}, "not_found"),
        ("answer", {"id": -1, "answer": "A proper answer"}, "not_found"),
        ("block", {"doctor_id": 999, "from": "2030-01-01T10:00:00+05:30", "to": "2030-01-01T11:00:00+05:30"}, "invalid_doctor"),
    ],
)
def test_expected_failures_keep_their_specific_message(cur, action, args, expected):
    out = call(cur, action, args)
    assert out["ok"] is False and out["error"].startswith(expected), out


def test_double_booking_reports_slot_unavailable(cur):
    slot = a_slot(cur)
    call(cur, "book", {"doctor_id": 1, "starts_at": slot, "patient_name": "First One", "phone": "9876543210"})
    out = call(cur, "book", {"doctor_id": 1, "starts_at": slot, "patient_name": "Second One", "phone": "9123456780"})
    assert out["ok"] is False and out["error"].startswith("slot_unavailable")


def test_blocking_over_a_booking_reports_conflicts_and_changes_nothing(cur):
    slot = a_slot(cur)
    call(cur, "book", {"doctor_id": 1, "starts_at": slot, "patient_name": "In The Way", "phone": "9876543210"})
    cur.execute("SELECT count(*) FROM blocked_slots")
    before = cur.fetchone()[0]
    out = call(cur, "block", {"doctor_id": 1, "from": slot, "to": slot, "reason": "no"})
    assert out["ok"] is False
    start = __import__("datetime").datetime.fromisoformat(slot)
    out = call(cur, "block", {"doctor_id": 1, "from": slot, "to": (start + __import__("datetime").timedelta(hours=1)).isoformat(), "reason": "no"})
    assert out["ok"] is False and out["error"].startswith("conflicts")
    cur.execute("SELECT count(*) FROM blocked_slots")
    assert cur.fetchone()[0] == before


def test_a_failed_action_is_rolled_back_completely(cur):
    cur.execute("SELECT count(*) FROM admin_actions")
    audit_before = cur.fetchone()[0]
    cur.execute("SELECT count(*) FROM appointments")
    appts_before = cur.fetchone()[0]
    out = call(cur, "book", {"doctor_id": 1, "starts_at": "2030-01-01T03:07:00+05:30", "patient_name": "Never Saved", "phone": "9876543210"})
    assert out["ok"] is False
    cur.execute("SELECT count(*) FROM admin_actions")
    assert cur.fetchone()[0] == audit_before
    cur.execute("SELECT count(*) FROM appointments")
    assert cur.fetchone()[0] == appts_before


# ---- malformed and hostile input ----------------------------------------------------------------
@pytest.mark.parametrize(
    "action,args",
    [
        ("book", {"doctor_id": "abc"}),
        ("book", {"doctor_id": 1, "starts_at": "not a date", "patient_name": "Bad Date", "phone": "9876543210"}),
        ("cancel", {"appointment_id": "1; DROP TABLE appointments"}),
        ("slots", {"doctor_id": 1, "date": "2026-13-45"}),
        ("slots", {}),
        ("answer", {"id": "x"}),
        ("block", {"doctor_id": 1, "from": "yesterday", "to": "tomorrow"}),
    ],
)
def test_malformed_input_gets_a_generic_invalid_request(cur, action, args):
    out = call(cur, action, args)
    assert out["ok"] is False
    assert out["error"].startswith(("invalid_request", "invalid_", "not_found")), out


def test_unknown_actions_and_non_object_arguments_are_rejected(cur):
    assert call(cur, "drop_everything", {})["error"].startswith("invalid_request")
    cur.execute("SELECT admin_api('book', '[1,2,3]'::jsonb)")
    out = cur.fetchone()[0]
    out = out if isinstance(out, dict) else json.loads(out)
    assert out["ok"] is False and out["error"].startswith("invalid_request")
    cur.execute("SELECT admin_api('book', NULL)")
    out = cur.fetchone()[0]
    out = out if isinstance(out, dict) else json.loads(out)
    assert out["ok"] is False


def test_sql_in_text_fields_is_just_text(cur):
    nasty = "Robert'); DROP TABLE appointments;--"
    out = call(cur, "book", {"doctor_id": 1, "starts_at": a_slot(cur), "patient_name": nasty, "phone": "9876543210"})
    assert out["ok"] is True and out["data"]["patient_name"] == nasty
    cur.execute("SELECT count(*) FROM appointments")
    assert cur.fetchone()[0] >= 1, "the table still exists"


@pytest.mark.parametrize("bad", ["yesterday", "tomorrow", "now", "today", "infinity", "-infinity", "epoch", "2030-01-01 10:00", "2030-01-01T10:00:00", "10:00", ""])
def test_timestamps_must_be_explicit_iso_with_a_timezone(cur, bad):
    out = call(cur, "block", {"doctor_id": 1, "from": bad, "to": "2030-01-02T10:00:00+05:30"})
    assert out["ok"] is False and out["error"].startswith("invalid_request"), (bad, out)
    out = call(cur, "book", {"doctor_id": 1, "starts_at": bad, "patient_name": "Strict Check", "phone": "9876543210"})
    assert out["ok"] is False and out["error"].startswith("invalid_request"), (bad, out)


@pytest.mark.parametrize("args", [{}, {"doctor_id": 1}, {"date": "2030-01-01"}, {"doctor_id": None, "date": "2030-01-01"}, {"doctor_id": 1, "date": "tomorrow"}])
def test_slots_needs_both_a_doctor_and_a_real_date(cur, args):
    out = call(cur, "slots", args)
    assert out["ok"] is False and out["error"].startswith("invalid_request"), (args, out)


@pytest.mark.parametrize("value", ["1.5", "1e3", "abc", "", "99999999999", None])
def test_ids_must_be_whole_numbers(cur, value):
    out = call(cur, "cancel", {"appointment_id": value})
    assert out["ok"] is False and out["error"].startswith("invalid_request"), (value, out)
