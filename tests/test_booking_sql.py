"""Tests for the booking SQL functions in db/001_schema.sql.

Run against the local dev Postgres (docker compose up -d):
    uv run --with pytest --with "psycopg[binary]" pytest tests -v
Every test runs inside a transaction that is rolled back, so the DB stays clean.
"""

import os
import pathlib

import psycopg
import pytest

ENV_FILE = pathlib.Path(__file__).parent.parent / "infra" / ".env"


def _password() -> str:
    if os.getenv("POSTGRES_PASSWORD"):
        return os.environ["POSTGRES_PASSWORD"]
    for line in ENV_FILE.read_text().splitlines():
        if line.startswith("POSTGRES_PASSWORD="):
            return line.split("=", 1)[1].strip()
    raise RuntimeError("POSTGRES_PASSWORD not found")


@pytest.fixture()
def cur():
    url = os.getenv("DATABASE_URL") or f"postgresql://clinic:{_password()}@localhost:5432/clinic"
    with psycopg.connect(url) as conn:
        with conn.cursor() as cursor:
            cursor.execute("SET timezone = 'Asia/Kolkata'")
            yield cursor
        conn.rollback()


def first_slot(cur, doctor_id=1, days=10):
    cur.execute(
        "SELECT doctor_id, starts_at FROM find_slots(%s, now(), now() + make_interval(days => %s), 1)",
        (doctor_id, days),
    )
    row = cur.fetchone()
    assert row, "seed data should give at least one free slot in the next 10 days"
    return row


def test_slots_are_in_the_future_and_on_schedule(cur):
    cur.execute("SELECT starts_at FROM find_slots(1, now(), now() + interval '7 days', 10)")
    slots = [r[0] for r in cur.fetchall()]
    assert slots, "expected slots"
    cur.execute("SELECT now()")
    now = cur.fetchone()[0]
    for s in slots:
        local = s.astimezone(now.tzinfo)
        assert s > now
        assert local.weekday() != 6, "Dr. Rao does not work Sundays"
        assert 9 <= local.hour < 19


def test_slot_length_matches_the_doctor(cur):
    cur.execute("SELECT starts_at FROM find_slots(2, now(), now() + interval '3 days', 3)")
    slots = [r[0] for r in cur.fetchall()]
    assert len(slots) == 3
    # Dr. Shetty has 30 minute slots: no two slots can be closer than that
    gaps = [(b - a).total_seconds() for a, b in zip(slots, slots[1:], strict=False)]
    assert min(gaps) >= 1800


def test_book_then_slot_disappears(cur):
    doctor_id, starts_at = first_slot(cur)
    cur.execute("SELECT id FROM book_appointment(%s, %s, 'Test Patient', '9876543210')", (doctor_id, starts_at))
    assert cur.fetchone()[0]
    cur.execute("SELECT count(*) FROM find_slots(%s, %s, %s + interval '1 minute', 5)", (doctor_id, starts_at, starts_at))
    assert cur.fetchone()[0] == 0


def test_double_booking_is_rejected(cur):
    doctor_id, starts_at = first_slot(cur)
    cur.execute("SELECT book_appointment(%s, %s, 'First Patient', '9876543210')", (doctor_id, starts_at))
    with pytest.raises(psycopg.errors.RaiseException, match="slot_unavailable"):
        cur.execute("SELECT book_appointment(%s, %s, 'Second Patient', '9123456780')", (doctor_id, starts_at))


def test_unique_index_blocks_duplicate_even_when_function_is_bypassed(cur):
    doctor_id, starts_at = first_slot(cur)
    cur.execute("SELECT book_appointment(%s, %s, 'First Patient', '9876543210')", (doctor_id, starts_at))
    with pytest.raises(psycopg.errors.UniqueViolation):
        cur.execute(
            "INSERT INTO appointments (clinic_id, doctor_id, patient_name, phone, starts_at) "
            "VALUES (1, %s, 'Sneaky', '9000000001', %s)",
            (doctor_id, starts_at),
        )


def test_off_schedule_time_is_rejected(cur):
    doctor_id, starts_at = first_slot(cur)
    odd_time = starts_at.replace(minute=(starts_at.minute + 7) % 60)
    with pytest.raises(psycopg.errors.RaiseException, match="slot_unavailable"):
        cur.execute("SELECT book_appointment(%s, %s, 'Test Patient', '9876543210')", (doctor_id, odd_time))


@pytest.mark.parametrize("phone", ["12345", "5876543210", "", "abcdefghij"])
def test_invalid_phone_is_rejected(cur, phone):
    doctor_id, starts_at = first_slot(cur)
    with pytest.raises(psycopg.errors.RaiseException, match="invalid_phone"):
        cur.execute("SELECT book_appointment(%s, %s, 'Test Patient', %s)", (doctor_id, starts_at, phone))


def test_phone_formats_are_normalised(cur):
    doctor_id, starts_at = first_slot(cur)
    cur.execute("SELECT phone FROM book_appointment(%s, %s, 'Test Patient', '+91 98765 43210')", (doctor_id, starts_at))
    assert cur.fetchone()[0] == "9876543210"


def test_blank_name_is_rejected(cur):
    doctor_id, starts_at = first_slot(cur)
    with pytest.raises(psycopg.errors.RaiseException, match="invalid_name"):
        cur.execute("SELECT book_appointment(%s, %s, ' ', '9876543210')", (doctor_id, starts_at))


def test_cancel_requires_matching_phone(cur):
    doctor_id, starts_at = first_slot(cur)
    cur.execute("SELECT id FROM book_appointment(%s, %s, 'Test Patient', '9876543210')", (doctor_id, starts_at))
    appt_id = cur.fetchone()[0]
    with pytest.raises(psycopg.errors.RaiseException, match="not_found"):
        cur.execute("SELECT cancel_appointment(%s, '9123456780')", (appt_id,))


def test_cancel_frees_the_slot_for_rebooking(cur):
    doctor_id, starts_at = first_slot(cur)
    cur.execute("SELECT id FROM book_appointment(%s, %s, 'Test Patient', '9876543210')", (doctor_id, starts_at))
    appt_id = cur.fetchone()[0]
    cur.execute("SELECT status FROM cancel_appointment(%s, '9876543210')", (appt_id,))
    assert cur.fetchone()[0] == "cancelled"
    cur.execute("SELECT id FROM book_appointment(%s, %s, 'Someone Else', '9123456780')", (doctor_id, starts_at))
    assert cur.fetchone()[0]


def test_blocked_slots_are_not_offered(cur):
    doctor_id, starts_at = first_slot(cur)
    cur.execute(
        "INSERT INTO blocked_slots (doctor_id, starts_at, ends_at, reason) "
        "VALUES (%s, %s, %s + interval '1 hour', 'leave')",
        (doctor_id, starts_at, starts_at),
    )
    cur.execute("SELECT count(*) FROM find_slots(%s, %s, %s + interval '30 minutes', 5)", (doctor_id, starts_at, starts_at))
    assert cur.fetchone()[0] == 0


def test_upcoming_for_phone_lists_only_active_bookings(cur):
    doctor_id, starts_at = first_slot(cur)
    cur.execute("SELECT id FROM book_appointment(%s, %s, 'Test Patient', '9876543210')", (doctor_id, starts_at))
    appt_id = cur.fetchone()[0]
    cur.execute("SELECT id FROM upcoming_for_phone('+91 98765 43210')")
    assert [r[0] for r in cur.fetchall()] == [appt_id]
    cur.execute("SELECT cancel_appointment(%s, '9876543210')", (appt_id,))
    cur.execute("SELECT count(*) FROM upcoming_for_phone('9876543210')")
    assert cur.fetchone()[0] == 0
