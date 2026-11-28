"""Owner actions: every one must be validated, safe against double-booking, and audited."""

import json

import psycopg
import pytest


def slots(cur, n=3, doctor_id=1, days=9):
    cur.execute("SELECT starts_at FROM find_slots(%s, now(), now() + make_interval(days => %s), %s)", (doctor_id, days, n))
    rows = [r[0] for r in cur.fetchall()]
    assert len(rows) == n
    return rows


def audit(cur, action):
    cur.execute("SELECT count(*) FROM admin_actions WHERE action = %s", (action,))
    return cur.fetchone()[0]


def snapshot(cur):
    cur.execute("SELECT dashboard_snapshot()")
    d = cur.fetchone()[0]
    return d if isinstance(d, dict) else json.loads(d)


# ---- booking source -----------------------------------------------------------------------------
def test_voice_booking_still_works_with_four_arguments_and_defaults_to_voice(cur):
    (a,) = slots(cur, 1)
    cur.execute("SELECT source FROM book_appointment(1, %s, 'Voice Caller', '9876543210')", (a,))
    assert cur.fetchone()[0] == "voice"


def test_owner_booking_is_marked_manual_and_audited(cur):
    (a,) = slots(cur, 1)
    before = audit(cur, "book")
    cur.execute("SELECT source, patient_name FROM admin_book_appointment(1, %s, 'Walk In', '9876543210')", (a,))
    assert cur.fetchone() == ("manual", "Walk In")
    assert audit(cur, "book") == before + 1


def test_owner_booking_cannot_double_book(cur):
    (a,) = slots(cur, 1)
    cur.execute("SELECT admin_book_appointment(1, %s, 'First Walkin', '9876543210')", (a,))
    with pytest.raises(psycopg.errors.RaiseException, match="slot_unavailable"):
        cur.execute("SELECT admin_book_appointment(1, %s, 'Second Walkin', '9123456780')", (a,))


def test_owner_booking_validates_name_and_phone(cur):
    (a,) = slots(cur, 1)
    cur.execute("SAVEPOINT s")
    with pytest.raises(psycopg.errors.RaiseException, match="invalid_phone"):
        cur.execute("SELECT admin_book_appointment(1, %s, 'Valid Name', '123')", (a,))
    cur.execute("ROLLBACK TO SAVEPOINT s")
    with pytest.raises(psycopg.errors.RaiseException, match="invalid_name"):
        cur.execute("SELECT admin_book_appointment(1, %s, ' ', '9876543210')", (a,))


def test_a_moved_booking_keeps_its_source(cur):
    a, b, _ = slots(cur)
    cur.execute("SELECT id FROM admin_book_appointment(1, %s, 'Manual Move', '9876543210')", (a,))
    old = cur.fetchone()[0]
    cur.execute("SELECT source FROM reschedule_appointment(%s, '9876543210', %s)", (old, b))
    assert cur.fetchone()[0] == "manual"


def test_unknown_sources_are_rejected_by_the_database(cur):
    (a,) = slots(cur, 1)
    with pytest.raises(psycopg.errors.CheckViolation):
        cur.execute("SELECT book_appointment(1, %s, 'Odd Source', '9876543210', 'carrier-pigeon')", (a,))


def test_find_slots_can_list_a_whole_day_for_the_form(cur):
    cur.execute("SELECT count(*) FROM find_slots(1, now(), now() + interval '9 days', 50)")
    assert cur.fetchone()[0] > 10, "the old cap of 10 would have hidden most of a day"
    cur.execute("SELECT count(*) FROM find_slots(1, now(), now() + interval '9 days', 5000)")
    assert cur.fetchone()[0] <= 50


# ---- cancelling ---------------------------------------------------------------------------------
def test_owner_can_cancel_and_it_is_audited(cur):
    (a,) = slots(cur, 1)
    cur.execute("SELECT id FROM book_appointment(1, %s, 'To Cancel', '9876543210')", (a,))
    appt = cur.fetchone()[0]
    before = audit(cur, "cancel")
    cur.execute("SELECT status FROM admin_cancel_appointment(%s)", (appt,))
    assert cur.fetchone()[0] == "cancelled"
    assert audit(cur, "cancel") == before + 1


def test_cancelling_twice_or_a_missing_booking_fails(cur):
    (a,) = slots(cur, 1)
    cur.execute("SELECT id FROM book_appointment(1, %s, 'Twice Over', '9876543210')", (a,))
    appt = cur.fetchone()[0]
    cur.execute("SELECT admin_cancel_appointment(%s)", (appt,))
    cur.execute("SAVEPOINT s")
    with pytest.raises(psycopg.errors.RaiseException, match="not_found"):
        cur.execute("SELECT admin_cancel_appointment(%s)", (appt,))
    cur.execute("ROLLBACK TO SAVEPOINT s")
    with pytest.raises(psycopg.errors.RaiseException, match="not_found"):
        cur.execute("SELECT admin_cancel_appointment(-1)")


# ---- blocking time off --------------------------------------------------------------------------
def test_blocking_removes_those_slots_and_is_audited(cur):
    a, b, _ = slots(cur, 3)
    before = audit(cur, "block")
    cur.execute("SELECT id FROM block_time(1, %s, %s + interval '1 minute', 'Conference')", (a, a))
    cur.execute("SELECT count(*) FROM find_slots(1, %s, %s + interval '1 minute', 1)", (a, a))
    assert cur.fetchone()[0] == 0, "the blocked slot is no longer offered"
    cur.execute("SELECT count(*) FROM find_slots(1, %s, %s + interval '1 minute', 1)", (b, b))
    assert cur.fetchone()[0] == 1, "neighbouring slots are unaffected"
    assert audit(cur, "block") == before + 1


def test_cannot_block_over_a_booked_patient(cur):
    (a,) = slots(cur, 1)
    cur.execute("SELECT book_appointment(1, %s, 'Already Booked', '9876543210')", (a,))
    with pytest.raises(psycopg.errors.RaiseException, match="conflicts"):
        cur.execute("SELECT block_time(1, %s - interval '10 minutes', %s + interval '10 minutes', 'Oops')", (a, a))


def test_cancelling_the_booking_first_allows_the_block(cur):
    (a,) = slots(cur, 1)
    cur.execute("SELECT id FROM book_appointment(1, %s, 'Will Cancel', '9876543210')", (a,))
    appt = cur.fetchone()[0]
    cur.execute("SELECT admin_cancel_appointment(%s)", (appt,))
    cur.execute("SELECT id FROM block_time(1, %s - interval '10 minutes', %s + interval '10 minutes', 'Now fine')", (a, a))
    assert cur.fetchone()[0]


@pytest.mark.parametrize(
    "sql,match",
    [
        ("SELECT block_time(999, now() + interval '1 day', now() + interval '2 days', 'x')", "invalid_doctor"),
        ("SELECT block_time(1, now() + interval '2 days', now() + interval '1 day', 'x')", "invalid_range"),
        ("SELECT block_time(1, now() + interval '1 day', now() + interval '1 day', 'x')", "invalid_range"),
        ("SELECT block_time(1, now() + interval '1 day', now() + interval '60 days', 'x')", "invalid_range"),
        ("SELECT block_time(1, now() - interval '3 days', now() - interval '2 days', 'x')", "invalid_range"),
        ("SELECT block_time(1, NULL, now() + interval '2 days', 'x')", "invalid_range"),
    ],
)
def test_bad_block_requests_are_rejected(cur, sql, match):
    with pytest.raises(psycopg.errors.RaiseException, match=match):
        cur.execute(sql)


def test_unblocking_restores_the_slot(cur):
    (a,) = slots(cur, 1)
    cur.execute("SELECT id FROM block_time(1, %s, %s + interval '1 minute', 'Short')", (a, a))
    block = cur.fetchone()[0]
    cur.execute("SELECT unblock_time(%s)", (block,))
    cur.execute("SELECT count(*) FROM find_slots(1, %s, %s + interval '1 minute', 1)", (a, a))
    assert cur.fetchone()[0] == 1
    with pytest.raises(psycopg.errors.RaiseException, match="not_found"):
        cur.execute("SELECT unblock_time(%s)", (block,))


def test_the_snapshot_lists_doctors_and_active_blocks(cur):
    (a,) = slots(cur, 1)
    cur.execute("SELECT id FROM block_time(1, %s, %s + interval '2 hours', 'Listed block')", (a, a))
    block = cur.fetchone()[0]
    s = snapshot(cur)
    assert {d["id"] for d in s["doctors"]} >= {1, 2}
    assert block in [b["id"] for b in s["blocks"]]
    assert any(b["reason"] == "Listed block" and b["doctor"] == "Dr. Meera Rao" for b in s["blocks"])


# ---- callbacks and questions --------------------------------------------------------------------
def test_marking_a_callback_done_removes_it_from_the_open_list(cur):
    cur.execute("INSERT INTO callbacks (clinic_id, name, reason) VALUES (1, 'Call Me', 'please') RETURNING id")
    cb = cur.fetchone()[0]
    cur.execute("SELECT status FROM complete_callback(%s)", (cb,))
    assert cur.fetchone()[0] == "done"
    assert cb not in [c["id"] for c in snapshot(cur)["callbacks"]]
    with pytest.raises(psycopg.errors.RaiseException, match="not_found"):
        cur.execute("SELECT complete_callback(%s)", (cb,))


def test_answering_a_question_stores_the_answer(cur):
    cur.execute("SELECT id FROM log_unanswered_question('Do you do home visits?')")
    qid = cur.fetchone()[0]
    cur.execute("SELECT status, answer FROM resolve_question(%s, '  Yes, within 5 km, call to arrange.  ')", (qid,))
    assert cur.fetchone() == ("answered", "Yes, within 5 km, call to arrange.")
    assert qid not in [q["id"] for q in snapshot(cur)["unanswered"]]


def test_an_answer_must_say_something_but_dismissing_needs_none(cur):
    cur.execute("SELECT id FROM log_unanswered_question('Another open question')")
    qid = cur.fetchone()[0]
    cur.execute("SAVEPOINT s")
    with pytest.raises(psycopg.errors.RaiseException, match="invalid_answer"):
        cur.execute("SELECT resolve_question(%s, 'ok')", (qid,))
    cur.execute("ROLLBACK TO SAVEPOINT s")
    cur.execute("SELECT status FROM resolve_question(%s, NULL, true)", (qid,))
    assert cur.fetchone()[0] == "dismissed"


def test_a_resolved_question_cannot_be_resolved_again(cur):
    cur.execute("SELECT id FROM log_unanswered_question('One shot question')")
    qid = cur.fetchone()[0]
    cur.execute("SELECT resolve_question(%s, 'A proper answer here')", (qid,))
    with pytest.raises(psycopg.errors.RaiseException, match="not_found"):
        cur.execute("SELECT resolve_question(%s, 'Another proper answer')", (qid,))


def test_every_action_leaves_an_audit_trail_with_details(cur):
    (a,) = slots(cur, 1)
    cur.execute("SELECT id FROM admin_book_appointment(1, %s, 'Audit Trail', '9876543210')", (a,))
    appt = cur.fetchone()[0]
    cur.execute("SELECT detail FROM admin_actions WHERE action = 'book' ORDER BY id DESC LIMIT 1")
    detail = cur.fetchone()[0]
    assert detail["appointment_id"] == appt and detail["doctor_id"] == 1
