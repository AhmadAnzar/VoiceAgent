"""The database must refuse bad data even when the booking functions are bypassed."""

import psycopg
import pytest


def slot(cur):
    cur.execute("SELECT doctor_id, starts_at FROM find_slots(1, now(), now() + interval '6 days', 1)")
    return cur.fetchone()


def raw_appointment(cur, name="Valid Name", phone="9876543210"):
    doctor_id, starts_at = slot(cur)
    cur.execute(
        "INSERT INTO appointments (clinic_id, doctor_id, patient_name, phone, starts_at) VALUES (1, %s, %s, %s, %s)",
        (doctor_id, name, phone, starts_at),
    )


def test_a_valid_direct_insert_still_works(cur):
    raw_appointment(cur)


@pytest.mark.parametrize("phone", ["12345", "98765432101", "+919876543210", "98765 43210", "abcdefghij", ""])
def test_appointment_phone_must_be_ten_digits(cur, phone):
    with pytest.raises(psycopg.errors.CheckViolation):
        raw_appointment(cur, phone=phone)


@pytest.mark.parametrize("name", ["", " ", "A"])
def test_appointment_name_must_not_be_blank(cur, name):
    with pytest.raises(psycopg.errors.CheckViolation):
        raw_appointment(cur, name=name)


def test_callback_needs_a_reason(cur):
    with pytest.raises(psycopg.errors.CheckViolation):
        cur.execute("INSERT INTO callbacks (clinic_id, name, reason) VALUES (1, 'X Y', '   ')")


@pytest.mark.parametrize("outcome", ["booked", "cancelled", "callback", "faq", "availability", "emergency", "other", "dropped", None])
def test_known_call_outcomes_are_accepted(cur, outcome):
    cur.execute("INSERT INTO calls (clinic_id, outcome, transcript) VALUES (1, %s, 't')", (outcome,))


def test_unknown_call_outcome_is_rejected(cur):
    with pytest.raises(psycopg.errors.CheckViolation):
        cur.execute("INSERT INTO calls (clinic_id, outcome, transcript) VALUES (1, 'made-up', 't')")


@pytest.mark.parametrize("column,value", [("duration_s", -1), ("duration_s", 999999), ("latency_ms_p50", -5), ("latency_ms_p95", -5)])
def test_call_numbers_must_be_sane(cur, column, value):
    with pytest.raises(psycopg.errors.CheckViolation):
        cur.execute(f"INSERT INTO calls (clinic_id, outcome, transcript, {column}) VALUES (1, 'faq', 't', %s)", (value,))


@pytest.mark.parametrize("url", ["file:///etc/passwd", "javascript:alert(1)", "ftp://x.example/a.txt", "not a url", ""])
def test_only_web_urls_can_be_doc_sources(cur, url):
    with pytest.raises(psycopg.errors.CheckViolation):
        cur.execute("INSERT INTO doc_sources (export_url) VALUES (%s)", (url,))


@pytest.mark.parametrize("url", ["https://docs.google.com/document/d/abc/export?format=txt", "http://localhost:8099/a.txt"])
def test_web_urls_are_accepted(cur, url):
    cur.execute("INSERT INTO doc_sources (export_url) VALUES (%s)", (url,))
