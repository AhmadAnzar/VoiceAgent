"""Tests for dashboard_snapshot() in db/migrations/R__dashboard_snapshot.sql."""

import json


def snapshot(cur):
    cur.execute("SELECT dashboard_snapshot()")
    data = cur.fetchone()[0]
    return data if isinstance(data, dict) else json.loads(data)


def test_snapshot_has_the_expected_shape(cur):
    s = snapshot(cur)
    assert set(s) >= {"generated_at", "clinic", "today", "upcoming", "callbacks", "calls", "stats"}
    assert s["clinic"] == "Sunrise Family Clinic"
    assert isinstance(s["today"], list) and isinstance(s["calls"], list)
    for key in ("calls", "emergencies", "outcomes", "bookings", "open_callbacks", "days"):
        assert key in s["stats"]


def test_booking_appears_in_upcoming_or_today(cur):
    cur.execute("SELECT doctor_id, starts_at FROM find_slots(1, now(), now() + interval '6 days', 1)")
    doctor_id, starts_at = cur.fetchone()
    cur.execute("SELECT id FROM book_appointment(%s, %s, 'Dash Board', '9876543210')", (doctor_id, starts_at))
    appt_id = cur.fetchone()[0]
    s = snapshot(cur)
    listed = {a["id"]: a for a in s["today"] + s["upcoming"]}
    assert appt_id in listed
    assert listed[appt_id]["patient"] == "Dash Board"
    assert listed[appt_id]["doctor"] == "Dr. Meera Rao"
    assert s["stats"]["bookings"] >= 1


def test_cancelled_booking_is_not_listed(cur):
    cur.execute("SELECT doctor_id, starts_at FROM find_slots(1, now(), now() + interval '6 days', 1)")
    doctor_id, starts_at = cur.fetchone()
    cur.execute("SELECT id FROM book_appointment(%s, %s, 'Gone Soon', '9876543210')", (doctor_id, starts_at))
    appt_id = cur.fetchone()[0]
    cur.execute("SELECT cancel_appointment(%s, '9876543210')", (appt_id,))
    s = snapshot(cur)
    assert appt_id not in {a["id"] for a in s["today"] + s["upcoming"]}
    assert s["stats"]["cancellations"] >= 1


def test_call_stats_and_ordering(cur):
    cur.execute(
        "INSERT INTO calls (clinic_id, started_at, duration_s, outcome, summary, transcript, latency_ms_p50, latency_ms_p95) VALUES "
        "(1, now() - interval '2 hours', 40, 'booked', 'older call', 't1', 900, 1200),"
        "(1, now() - interval '1 hour', 20, 'faq', 'newer call', 't2', 1100, 1500)"
    )
    s = snapshot(cur)
    summaries = [c["summary"] for c in s["calls"]]
    assert summaries.index("newer call") < summaries.index("older call"), "newest call comes first"
    assert s["stats"]["calls"] >= 2
    assert s["stats"]["outcomes"]["booked"] >= 1 and s["stats"]["outcomes"]["faq"] >= 1
    assert s["stats"]["median_p50_ms"] is not None


def test_only_open_callbacks_are_listed(cur):
    cur.execute(
        "INSERT INTO callbacks (clinic_id, name, phone, reason, status) VALUES "
        "(1, 'Open One', '9000000011', 'wants a call', 'open'),"
        "(1, 'Done One', '9000000012', 'already handled', 'done')"
    )
    s = snapshot(cur)
    names = {c["name"] for c in s["callbacks"]}
    assert "Open One" in names and "Done One" not in names
    assert s["stats"]["open_callbacks"] >= 1


def test_old_calls_are_outside_the_stats_window(cur):
    cur.execute("SELECT (dashboard_snapshot()::jsonb -> 'stats' ->> 'calls')::int")
    before = cur.fetchone()[0]
    cur.execute(
        "INSERT INTO calls (clinic_id, started_at, outcome, transcript) VALUES (1, now() - interval '30 days', 'faq', 'old')"
    )
    cur.execute("SELECT (dashboard_snapshot()::jsonb -> 'stats' ->> 'calls')::int")
    assert cur.fetchone()[0] == before


def test_daily_series_covers_seven_days_oldest_first_and_counts_calls(cur):
    cur.execute(
        "INSERT INTO calls (clinic_id, started_at, outcome, transcript) VALUES "
        "(1, now(), 'faq', 'a'), (1, now(), 'booked', 'b'), (1, now() - interval '2 days', 'faq', 'c')"
    )
    s = snapshot(cur)
    daily = s["daily"]
    assert len(daily) == 7
    days = [d["day"] for d in daily]
    assert days == sorted(days), "oldest day first"
    assert len(set(days)) == 7, "no duplicate or missing days"
    assert daily[-1]["calls"] >= 2, "today includes the two calls inserted now"
    assert daily[-3]["calls"] >= 1, "two days ago includes the older call"
    assert all(isinstance(d["calls"], int) and d["calls"] >= 0 for d in daily)


def test_daily_series_counts_bookings_by_creation_day(cur):
    cur.execute("SELECT doctor_id, starts_at FROM find_slots(1, now(), now() + interval '6 days', 1)")
    doctor_id, starts_at = cur.fetchone()
    cur.execute("SELECT book_appointment(%s, %s, 'Daily Count', '9876543210')", (doctor_id, starts_at))
    assert snapshot(cur)["daily"][-1]["bookings"] >= 1
