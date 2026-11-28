"""Telegram reminders: opting in with a code, what the Telegram bot replies, and which reminders are due."""

import psycopg
import pytest

PHONE = "9000000771"
CHAT = 424242


def request_code(cur, phone=PHONE):
    cur.execute("SELECT request_reminder_code(%s)", (phone,))
    return cur.fetchone()[0]


def say(cur, text, chat=CHAT):
    cur.execute("SELECT handle_telegram_message(%s, %s)", (chat, text))
    return cur.fetchone()[0]


def link(cur, phone=PHONE, chat=CHAT):
    code = request_code(cur, phone)
    reply = say(cur, code, chat)
    assert reply.startswith("Done"), reply
    return code


def booking(cur, starts_in="5 hours", phone=PHONE, created_ago="1 day"):
    """A booked appointment starting soon, made a while ago (a rolled-back test row)."""
    cur.execute("SELECT starts_at FROM find_slots(1, now() + interval '2 days', now() + interval '9 days', 1)")
    slot = cur.fetchone()[0]
    cur.execute("SELECT id FROM book_appointment(1, %s, 'Remind Me', %s)", (slot, phone))
    appt = cur.fetchone()[0]
    cur.execute(
        "UPDATE appointments SET starts_at = now() + %s::interval, created_at = now() - %s::interval WHERE id = %s",
        (starts_in, created_ago, appt),
    )
    return appt


def due(cur):
    cur.execute("SELECT chat_id, appointment_id, text FROM due_reminders()")
    return cur.fetchall()


# ---- the code ---------------------------------------------------------------------------------
def test_a_code_is_six_digits(cur):
    code = request_code(cur)
    assert len(code) == 6 and code.isdigit()


@pytest.mark.parametrize("bad", ["", "12345", "abc", None])
def test_a_bad_phone_number_is_refused(cur, bad):
    with pytest.raises(psycopg.errors.RaiseException, match="invalid_phone"):
        request_code(cur, bad)


def test_asking_again_replaces_the_code(cur):
    first = request_code(cur)
    second = request_code(cur)
    if first != second:
        assert say(cur, first).startswith("That code was not right"), "the old code stops working"
    assert say(cur, second).startswith("Done")
    cur.execute("SELECT count(*) FROM patient_contacts WHERE phone = %s", (PHONE,))
    assert cur.fetchone()[0] == 1, "one contact per phone number"


def test_the_phone_is_normalised(cur):
    request_code(cur, "+91 90000 00771")
    cur.execute("SELECT count(*) FROM patient_contacts WHERE phone = %s", (PHONE,))
    assert cur.fetchone()[0] == 1


# ---- linking a chat ---------------------------------------------------------------------------
def test_sending_the_code_links_the_chat(cur):
    code = request_code(cur)
    reply = say(cur, code)
    assert reply.startswith("Done") and "0771" in reply and PHONE not in reply, "only the last four digits are echoed"
    cur.execute("SELECT chat_id, code FROM patient_contacts WHERE phone = %s", (PHONE,))
    assert cur.fetchone() == (CHAT, None), "a code works once"


def test_start_with_the_code_works_too(cur):
    code = request_code(cur)
    assert say(cur, f"/start {code}").startswith("Done")


def test_a_code_cannot_be_reused_by_someone_else(cur):
    code = request_code(cur)
    assert say(cur, code).startswith("Done")
    assert say(cur, code, chat=999).startswith("That code was not right")


def test_an_expired_code_is_rejected(cur):
    code = request_code(cur)
    cur.execute("UPDATE patient_contacts SET code_expires_at = now() - interval '1 second' WHERE phone = %s", (PHONE,))
    assert say(cur, code).startswith("That code was not right")


def test_guessing_codes_is_locked_out_after_five_failures(cur):
    for _ in range(5):
        assert say(cur, "000000").startswith("That code was not right")
    code = request_code(cur)
    assert say(cur, code).startswith("Too many wrong codes"), "even the right code waits out the lockout"
    assert say(cur, code, chat=1234).startswith("Done"), "another chat is not affected"


def test_the_start_message_explains_what_to_do(cur):
    assert "6 digit code" in say(cur, "/start")
    assert "6 digit code" in say(cur, "hello there")


def test_the_owner_chat_is_never_answered(cur):
    cur.execute("UPDATE clinics SET telegram_chat_id = %s WHERE id = 1", (str(CHAT),))
    assert say(cur, "/start") is None


# ---- STOP and CANCEL --------------------------------------------------------------------------
def test_stop_ends_reminders(cur):
    link(cur)
    appt = booking(cur)
    assert [r[1] for r in due(cur)] == [appt]
    assert say(cur, "stop").startswith("Okay, no more reminders")
    assert due(cur) == []


def test_a_new_code_turns_reminders_back_on_after_stop(cur):
    link(cur)
    say(cur, "STOP")
    link(cur)
    appt = booking(cur)
    assert [r[1] for r in due(cur)] == [appt]


def test_cancel_cancels_the_next_booking_of_the_linked_number_only(cur):
    link(cur)
    mine = booking(cur)
    other = booking(cur, phone="9000000772", starts_in="6 hours")
    reply = say(cur, "Cancel")
    assert reply.startswith("Cancelled your appointment with")
    cur.execute("SELECT id, status FROM appointments WHERE id IN (%s, %s) ORDER BY id", (mine, other))
    assert dict(cur.fetchall()) == {mine: "cancelled", other: "booked"}


def test_cancel_without_a_link_or_a_booking_says_so(cur):
    assert "do not have a booking linked" in say(cur, "CANCEL")
    link(cur)
    assert "no upcoming appointment" in say(cur, "CANCEL")


# ---- which reminders are due ------------------------------------------------------------------
def test_a_reminder_is_due_for_an_opted_in_patient_with_a_booking_within_a_day(cur):
    link(cur)
    appt = booking(cur)
    rows = due(cur)
    assert [(r[0], r[1]) for r in rows] == [(CHAT, appt)]
    assert "Remind Me" not in rows[0][2], "no patient name in the message"
    assert "Dr." in rows[0][2] and "Reply CANCEL" in rows[0][2]


def test_nothing_is_due_without_opting_in(cur):
    booking(cur)
    assert due(cur) == []


def test_only_the_next_24_hours_are_due(cur):
    link(cur)
    booking(cur, starts_in="30 hours")
    assert due(cur) == []


def test_a_booking_made_moments_ago_is_not_reminded_straight_away(cur):
    link(cur)
    booking(cur, created_ago="10 minutes")
    assert due(cur) == []


def test_a_cancelled_booking_is_not_reminded(cur):
    link(cur)
    appt = booking(cur)
    cur.execute("UPDATE appointments SET status = 'cancelled' WHERE id = %s", (appt,))
    assert due(cur) == []


def test_each_reminder_is_sent_once(cur):
    link(cur)
    appt = booking(cur)
    cur.execute("SELECT mark_reminder_sent(%s)", (appt,))
    cur.execute("SELECT mark_reminder_sent(%s)", (appt,))  # a repeat is harmless
    assert due(cur) == []


# ---- polling offsets --------------------------------------------------------------------------
def test_the_polling_offset_only_moves_forward(cur):
    cur.execute("SELECT telegram_next_offset()")
    start = cur.fetchone()[0]
    cur.execute("SELECT save_telegram_offset(%s)", (start + 10,))
    cur.execute("SELECT save_telegram_offset(%s)", (start + 3,))  # a late, older value
    cur.execute("SELECT telegram_next_offset()")
    assert cur.fetchone()[0] == start + 11
