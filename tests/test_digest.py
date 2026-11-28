"""owner_digest() and the cancelled_at trigger. Counts are checked as before/after deltas, so the
tests stay correct when the database already holds real calls and bookings."""

import re


def digest(cur):
    cur.execute("SELECT owner_digest()")
    return cur.fetchone()[0]


def numbers(text):
    def grab(pattern):
        m = re.search(pattern, text)
        return int(m.group(1)) if m else 0

    return {
        "calls": grab(r"Calls: (\d+)"),
        "booked": grab(r"Bookings made: (\d+)"),
        "moved": grab(r"moved: (\d+)"),
        "cancelled": grab(r"cancelled: (\d+)"),
        "emergencies": grab(r"EMERGENCIES FLAGGED: (\d+)"),
        "callbacks": grab(r"Open callback requests: (\d+)"),
        "tomorrow": grab(r"Tomorrow: (\d+) appointment"),
    }


def tomorrow_slots(cur, n=2):
    """A throwaway doctor who works tomorrow, whatever weekday that is, so the tests do not depend
    on the calendar. Everything is rolled back with the test transaction.
    Returns (doctor_id, [slot times])."""
    cur.execute(
        "INSERT INTO doctors (clinic_id, name, specialty, slot_minutes) VALUES (1, 'Dr. Test', 'Testing', 30) RETURNING id"
    )
    doctor_id = cur.fetchone()[0]
    cur.execute(
        "INSERT INTO schedules (doctor_id, weekday, start_time, end_time) "
        "VALUES (%s, EXTRACT(dow FROM (now() AT TIME ZONE 'Asia/Kolkata')::date + 1)::int, '09:00', '13:00')",
        (doctor_id,),
    )
    cur.execute(
        "SELECT starts_at FROM find_slots(%s, now(), now() + interval '3 days', 50) "
        "WHERE (starts_at AT TIME ZONE 'Asia/Kolkata')::date = (now() AT TIME ZONE 'Asia/Kolkata')::date + 1 "
        "ORDER BY starts_at LIMIT %s",
        (doctor_id, n),
    )
    rows = [r[0] for r in cur.fetchall()]
    assert len(rows) == n, "the throwaway doctor should have slots tomorrow"
    return doctor_id, rows


def test_digest_is_plain_text_with_the_expected_sections(cur):
    text = digest(cur)
    assert text.startswith("Daily summary,")
    assert "Bookings made:" in text and "Open callback requests:" in text and "Tomorrow:" in text
    assert "{" not in text and "None" not in text


def test_calls_and_emergencies_are_counted(cur):
    before = numbers(digest(cur))
    cur.execute(
        "INSERT INTO calls (clinic_id, outcome, transcript, latency_ms_p50) VALUES "
        "(1, 'booked', 'a', 900), (1, 'faq', 'b', 1100), (1, 'emergency', 'c', 800)"
    )
    text = digest(cur)
    after = numbers(text)
    assert after["calls"] - before["calls"] == 3
    assert after["emergencies"] - before["emergencies"] == 1
    assert "EMERGENCIES FLAGGED" in text
    assert "Typical reply time:" in text


def test_bookings_cancellations_and_moves_are_counted_separately(cur):
    before = numbers(digest(cur))
    doc, (a, b) = tomorrow_slots(cur, 2)
    cur.execute("SELECT id FROM book_appointment(%s, %s, 'Digest One', '9000000901')", (doc, a))
    first = cur.fetchone()[0]
    cur.execute("SELECT id FROM book_appointment(%s, %s, 'Digest Two', '9000000902')", (doc, b))
    cur.fetchone()
    cur.execute("SELECT cancel_appointment(%s, '9000000901')", (first,))
    after = numbers(digest(cur))
    assert after["booked"] - before["booked"] == 2
    assert after["cancelled"] - before["cancelled"] == 1
    assert after["moved"] - before["moved"] == 0


def test_a_move_counts_as_moved_not_as_a_cancellation(cur):
    before = numbers(digest(cur))
    doc, (a, b, c) = tomorrow_slots(cur, 3)
    cur.execute("SELECT id FROM book_appointment(%s, %s, 'Digest Move', '9000000903')", (doc, a))
    old = cur.fetchone()[0]
    cur.execute("SELECT reschedule_appointment(%s, '9000000903', %s)", (old, b))
    after = numbers(digest(cur))
    assert after["moved"] - before["moved"] == 1
    assert after["cancelled"] - before["cancelled"] == 0, "the old row was cancelled only because it moved"
    assert after["booked"] - before["booked"] == 1, "a move creates one new booking, not an extra 'booked'"


def test_tomorrows_schedule_lists_patient_and_doctor(cur):
    before = numbers(digest(cur))
    doc, (a,) = tomorrow_slots(cur, 1)
    cur.execute("SELECT book_appointment(%s, %s, 'Digest Listed', '9000000904')", (doc, a))
    text = digest(cur)
    assert numbers(text)["tomorrow"] - before["tomorrow"] == 1
    assert "Digest Listed with Dr. Test" in text or "... and" in text


def test_open_callbacks_are_counted_and_done_ones_are_not(cur):
    before = numbers(digest(cur))
    cur.execute(
        "INSERT INTO callbacks (clinic_id, name, reason, status) VALUES "
        "(1, 'Open A', 'x', 'open'), (1, 'Done A', 'y', 'done')"
    )
    assert numbers(digest(cur))["callbacks"] - before["callbacks"] == 1


def test_cancelled_at_is_recorded_when_a_booking_is_cancelled(cur):
    doc, (a,) = tomorrow_slots(cur, 1)
    cur.execute("SELECT id FROM book_appointment(%s, %s, 'Stamp Check', '9000000905')", (doc, a))
    appt = cur.fetchone()[0]
    cur.execute("SELECT cancelled_at FROM appointments WHERE id = %s", (appt,))
    assert cur.fetchone()[0] is None
    cur.execute("SELECT cancel_appointment(%s, '9000000905')", (appt,))
    cur.execute("SELECT cancelled_at IS NOT NULL FROM appointments WHERE id = %s", (appt,))
    assert cur.fetchone()[0] is True
