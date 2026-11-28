"""purge_old_data(): old personal data goes, what is still needed stays, and it cannot be misused."""

import json

import psycopg
import pytest

PHONE = "9000000881"


def purge(cur, calls=90, appts=365):
    cur.execute("SELECT purge_old_data(%s, %s)", (calls, appts))
    result = cur.fetchone()[0]
    return result if isinstance(result, dict) else json.loads(result)


def add_call(cur, days_old, transcript="Caller: hi"):
    cur.execute(
        "INSERT INTO calls (clinic_id, started_at, outcome, transcript, summary) "
        "VALUES (1, now() - make_interval(days => %s), 'faq', %s, 'a summary') RETURNING id",
        (days_old, transcript),
    )
    return cur.fetchone()[0]


def add_callback(cur, days_old, status="open", call_id=None):
    cur.execute(
        "INSERT INTO callbacks (clinic_id, call_id, name, phone, reason, status, created_at) "
        "VALUES (1, %s, 'Someone', %s, 'wants a call', %s, now() - make_interval(days => %s)) RETURNING id",
        (call_id, PHONE, status, days_old),
    )
    return cur.fetchone()[0]


def add_appointment(cur, days_ago, name="Real Patient", phone=PHONE):
    """A booked appointment that took place `days_ago` days ago (made a few days earlier)."""
    cur.execute(
        "INSERT INTO appointments (clinic_id, doctor_id, patient_name, phone, starts_at, status) "
        "VALUES (1, 1, %s, %s, now() - make_interval(days => %s), 'booked') RETURNING id",
        (name, phone, days_ago),
    )
    return cur.fetchone()[0]


def exists(cur, table, row_id):
    cur.execute(f"SELECT count(*) FROM {table} WHERE id = %s", (row_id,))
    return cur.fetchone()[0] == 1


# ---- calls ------------------------------------------------------------------------------------
def test_old_calls_are_deleted_and_recent_ones_kept(cur):
    old, recent = add_call(cur, 91), add_call(cur, 89)
    result = purge(cur)
    assert result["calls_deleted"] >= 1
    assert not exists(cur, "calls", old) and exists(cur, "calls", recent)


def test_the_period_is_respected(cur):
    call = add_call(cur, 40)
    purge(cur, calls=90)
    assert exists(cur, "calls", call)
    purge(cur, calls=30)
    assert not exists(cur, "calls", call)


# ---- callbacks --------------------------------------------------------------------------------
def test_done_callbacks_expire_but_open_ones_never_do(cur):
    done, open_ = add_callback(cur, 200, "done"), add_callback(cur, 200, "open")
    purge(cur)
    assert not exists(cur, "callbacks", done)
    assert exists(cur, "callbacks", open_), "someone is still waiting for this call back"


def test_an_open_callback_survives_the_deletion_of_its_call(cur):
    call = add_call(cur, 200)
    callback = add_callback(cur, 5, "open", call_id=call)
    purge(cur)
    assert not exists(cur, "calls", call)
    cur.execute("SELECT call_id FROM callbacks WHERE id = %s", (callback,))
    assert cur.fetchone() == (None,), "the callback stays; it only loses its link to the deleted call"


# ---- appointments -----------------------------------------------------------------------------
def test_old_appointments_are_anonymised_not_deleted(cur):
    appt = add_appointment(cur, 400)
    result = purge(cur)
    assert result["appointments_anonymised"] >= 1
    cur.execute("SELECT patient_name, phone, status, doctor_id FROM appointments WHERE id = %s", (appt,))
    assert cur.fetchone() == ("(removed)", "0000000000", "booked", 1), "the row stays; the person goes"


def test_recent_and_future_appointments_are_untouched(cur):
    recent = add_appointment(cur, 30)
    cur.execute(
        "INSERT INTO appointments (clinic_id, doctor_id, patient_name, phone, starts_at) "
        "VALUES (1, 2, 'Future Patient', %s, now() + interval '3 days') RETURNING id", (PHONE,)
    )
    future = cur.fetchone()[0]
    purge(cur)
    cur.execute("SELECT patient_name, phone FROM appointments WHERE id IN (%s, %s) ORDER BY id", (recent, future))
    assert cur.fetchall() == [("Real Patient", PHONE), ("Future Patient", PHONE)]


def test_anonymising_twice_changes_nothing_more(cur):
    add_appointment(cur, 500)
    first = purge(cur)["appointments_anonymised"]
    assert first >= 1
    assert purge(cur)["appointments_anonymised"] == 0


# ---- telegram ---------------------------------------------------------------------------------
def test_stopped_telegram_links_are_deleted_after_a_grace_period(cur):
    cur.execute("INSERT INTO patient_contacts (phone, chat_id, linked_at, stopped_at) VALUES ('9000000882', 1, now(), now() - interval '31 days')")
    cur.execute("INSERT INTO patient_contacts (phone, chat_id, linked_at, stopped_at) VALUES ('9000000883', 2, now(), now() - interval '5 days')")
    cur.execute("INSERT INTO patient_contacts (phone, chat_id, linked_at) VALUES ('9000000884', 3, now())")
    purge(cur)
    cur.execute("SELECT phone FROM patient_contacts WHERE phone IN ('9000000882', '9000000883', '9000000884') ORDER BY phone")
    assert [r[0] for r in cur.fetchall()] == ["9000000883", "9000000884"]


def test_codes_that_were_never_used_are_cleared_out(cur):
    cur.execute("INSERT INTO patient_contacts (phone, code, code_expires_at) VALUES ('9000000885', '123456', now() - interval '8 days')")
    cur.execute("INSERT INTO patient_contacts (phone, code, code_expires_at) VALUES ('9000000886', '654321', now() + interval '10 minutes')")
    purge(cur)
    cur.execute("SELECT phone FROM patient_contacts WHERE phone IN ('9000000885', '9000000886')")
    assert [r[0] for r in cur.fetchall()] == ["9000000886"], "a live code is not touched"


def test_old_failed_code_attempts_are_deleted(cur):
    cur.execute("INSERT INTO link_failures (chat_id, at) VALUES (1, now() - interval '2 days'), (2, now())")
    purge(cur)
    cur.execute("SELECT chat_id FROM link_failures WHERE chat_id IN (1, 2)")
    assert [r[0] for r in cur.fetchall()] == [2]


# ---- safety -----------------------------------------------------------------------------------
@pytest.mark.parametrize("calls,appts", [(0, 365), (-5, 365), (90, 0), (90, -1)])
def test_a_zero_or_negative_period_is_refused_so_it_cannot_wipe_everything(cur, calls, appts):
    call = add_call(cur, 1)
    with pytest.raises(psycopg.errors.RaiseException, match="at least one day"):
        purge(cur, calls, appts)


def test_the_audit_log_and_clinic_knowledge_are_kept(cur):
    cur.execute("SELECT count(*) FROM admin_actions")
    before = cur.fetchone()[0]
    cur.execute("SELECT count(*) FROM doctors")
    doctors = cur.fetchone()[0]
    purge(cur, 1, 1)
    cur.execute("SELECT count(*) FROM admin_actions")
    assert cur.fetchone()[0] == before
    cur.execute("SELECT count(*) FROM doctors")
    assert cur.fetchone()[0] == doctors


def test_the_result_reports_what_it_did(cur):
    add_call(cur, 300)
    result = purge(cur)
    assert set(result) == {"calls_deleted", "callbacks_deleted", "appointments_anonymised", "telegram_links_deleted", "link_failures_deleted"}
    assert all(isinstance(v, int) and v >= 0 for v in result.values())
