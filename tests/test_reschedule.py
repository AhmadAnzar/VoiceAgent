"""reschedule_appointment() must be all-or-nothing and only touch the caller's own booking."""

import psycopg
import pytest

PHONE = "9876543210"


def free_slots(cur, doctor_id=1, n=3):
    cur.execute("SELECT starts_at FROM find_slots(%s, now(), now() + interval '9 days', %s)", (doctor_id, n))
    rows = [r[0] for r in cur.fetchall()]
    assert len(rows) == n, "seed data should provide enough free slots"
    return rows


def book(cur, doctor_id, starts_at, name="Move Me", phone=PHONE):
    cur.execute("SELECT id FROM book_appointment(%s, %s, %s, %s)", (doctor_id, starts_at, name, phone))
    return cur.fetchone()[0]


def row(cur, appt_id):
    cur.execute("SELECT doctor_id, starts_at, status, rescheduled_from, patient_name, phone FROM appointments WHERE id = %s", (appt_id,))
    return cur.fetchone()


def booked_count(cur, phone=PHONE):
    cur.execute("SELECT count(*) FROM appointments WHERE phone = %s AND status = 'booked'", (phone,))
    return cur.fetchone()[0]


def test_move_to_a_new_time_books_the_new_slot_and_cancels_the_old(cur):
    a, b, _ = free_slots(cur)
    old = book(cur, 1, a)
    cur.execute("SELECT id FROM reschedule_appointment(%s, %s, %s)", (old, PHONE, b))
    new = cur.fetchone()[0]
    assert new != old
    assert row(cur, old)[2] == "cancelled"
    doctor_id, starts_at, status, rescheduled_from, name, phone = row(cur, new)
    assert (doctor_id, starts_at, status, rescheduled_from, name, phone) == (1, b, "booked", old, "Move Me", PHONE)
    assert booked_count(cur) == 1, "the caller ends with exactly one booking"


def test_the_old_slot_becomes_free_again(cur):
    a, b, _ = free_slots(cur)
    old = book(cur, 1, a)
    cur.execute("SELECT reschedule_appointment(%s, %s, %s)", (old, PHONE, b))
    cur.execute("SELECT count(*) FROM find_slots(1, %s, %s + interval '1 minute', 1)", (a, a))
    assert cur.fetchone()[0] == 1


def test_failed_reschedule_changes_nothing_savepoint(cur):
    a, b, _ = free_slots(cur)
    old = book(cur, 1, a)
    book(cur, 1, b, name="Someone Else", phone="9123456780")
    cur.execute("SAVEPOINT s")
    with pytest.raises(psycopg.errors.RaiseException, match="slot_unavailable"):
        cur.execute("SELECT reschedule_appointment(%s, %s, %s)", (old, PHONE, b))
    cur.execute("ROLLBACK TO SAVEPOINT s")
    assert row(cur, old)[2] == "booked", "the original booking must still be active"
    assert booked_count(cur) == 1


def test_off_schedule_time_is_rejected_and_old_booking_survives(cur):
    a, b, _ = free_slots(cur)
    old = book(cur, 1, a)
    odd = b.replace(minute=(b.minute + 7) % 60)
    cur.execute("SAVEPOINT s")
    with pytest.raises(psycopg.errors.RaiseException, match="slot_unavailable"):
        cur.execute("SELECT reschedule_appointment(%s, %s, %s)", (old, PHONE, odd))
    cur.execute("ROLLBACK TO SAVEPOINT s")
    assert row(cur, old)[2] == "booked"


def test_wrong_phone_cannot_move_someone_elses_booking(cur):
    a, b, _ = free_slots(cur)
    old = book(cur, 1, a)
    cur.execute("SAVEPOINT s")
    with pytest.raises(psycopg.errors.RaiseException, match="not_found"):
        cur.execute("SELECT reschedule_appointment(%s, '9123456780', %s)", (old, b))
    cur.execute("ROLLBACK TO SAVEPOINT s")
    assert row(cur, old)[1:3] == (a, "booked")


def test_moving_to_the_same_slot_is_rejected(cur):
    a, _, _ = free_slots(cur)
    old = book(cur, 1, a)
    with pytest.raises(psycopg.errors.RaiseException, match="same_slot"):
        cur.execute("SELECT reschedule_appointment(%s, %s, %s)", (old, PHONE, a))


def test_can_move_to_a_different_doctor(cur):
    (a, *_) = free_slots(cur, doctor_id=1)
    (b, *_) = free_slots(cur, doctor_id=2)
    old = book(cur, 1, a)
    cur.execute("SELECT id FROM reschedule_appointment(%s, %s, %s, 2)", (old, PHONE, b))
    new = cur.fetchone()[0]
    assert row(cur, new)[0] == 2
    assert row(cur, old)[2] == "cancelled"


def test_a_cancelled_booking_cannot_be_rescheduled(cur):
    a, b, _ = free_slots(cur)
    old = book(cur, 1, a)
    cur.execute("SELECT cancel_appointment(%s, %s)", (old, PHONE))
    with pytest.raises(psycopg.errors.RaiseException, match="not_found"):
        cur.execute("SELECT reschedule_appointment(%s, %s, %s)", (old, PHONE, b))


def test_phone_formats_are_normalised(cur):
    a, b, _ = free_slots(cur)
    old = book(cur, 1, a)
    cur.execute("SELECT id FROM reschedule_appointment(%s, '+91 98765 43210', %s)", (old, b))
    assert cur.fetchone()[0]
