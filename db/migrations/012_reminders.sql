-- Patient reminders on Telegram.
--
-- A patient opts in during a call: the bot reads out a 6 digit code (request_reminder_code), and the
-- patient sends that code to the clinic's Telegram bot. Being on the call is the proof that the phone
-- number is theirs. After that they get a reminder before each appointment, and can reply CANCEL to
-- cancel the next one or STOP to stop. All of the rules are here; the n8n workflows only carry
-- messages in and out (handle_telegram_message, due_reminders).

CREATE TABLE patient_contacts (
  id              serial PRIMARY KEY,
  phone           text NOT NULL CHECK (phone ~ '^[0-9]{10}$'),
  chat_id         bigint,                   -- set once the patient sends the code
  code            text CHECK (code IS NULL OR code ~ '^[0-9]{6}$'),
  code_expires_at timestamptz,
  linked_at       timestamptz,
  stopped_at      timestamptz,              -- the patient sent STOP
  created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX patient_contacts_phone ON patient_contacts (phone);
CREATE UNIQUE INDEX patient_contacts_live_code ON patient_contacts (code) WHERE code IS NOT NULL;

-- One row per reminder sent, so no appointment is reminded twice.
CREATE TABLE reminders_sent (
  appointment_id int PRIMARY KEY REFERENCES appointments(id) ON DELETE CASCADE,
  sent_at        timestamptz NOT NULL DEFAULT now()
);

-- Wrong codes, so a stranger cannot guess their way into someone's reminders.
CREATE TABLE link_failures (
  id      bigserial PRIMARY KEY,
  chat_id bigint NOT NULL,
  at      timestamptz NOT NULL DEFAULT now()
);

-- Where polling Telegram for new messages left off (a single row).
CREATE TABLE telegram_poll (
  id             int PRIMARY KEY CHECK (id = 1),
  last_update_id bigint NOT NULL DEFAULT 0
);
INSERT INTO telegram_poll (id) VALUES (1);

-- A code for the caller to send to the Telegram bot. Valid for 30 minutes.
CREATE FUNCTION request_reminder_code(p_phone text) RETURNS text AS $$
DECLARE
  v_phone text := right(regexp_replace(coalesce(p_phone, ''), '[^0-9]', '', 'g'), 10);
  v_code  text;
BEGIN
  IF v_phone !~ '^[0-9]{10}$' THEN
    RAISE EXCEPTION 'invalid_phone: a 10 digit mobile number is needed';
  END IF;
  LOOP
    -- derived from the database's random uuid; retried on the rare clash with another live code
    v_code := lpad((('x' || substr(gen_random_uuid()::text, 1, 8))::bit(32)::bigint % 1000000)::text, 6, '0');
    BEGIN
      INSERT INTO patient_contacts (phone, code, code_expires_at) VALUES (v_phone, v_code, now() + interval '30 minutes')
      ON CONFLICT (phone) DO UPDATE SET code = EXCLUDED.code, code_expires_at = EXCLUDED.code_expires_at;
      RETURN v_code;
    EXCEPTION WHEN unique_violation THEN
      NULL; -- the code clashed with someone else's live code: pick another
    END;
  END LOOP;
END;
$$ LANGUAGE plpgsql;

-- Everything a patient can say to the Telegram bot. Returns the reply to send, or NULL to stay silent.
CREATE FUNCTION handle_telegram_message(p_chat_id bigint, p_text text) RETURNS text AS $$
DECLARE
  v_text    text := upper(btrim(coalesce(p_text, '')));
  v_code    text;
  v_contact patient_contacts;
  v_appt    RECORD;
BEGIN
  -- the owner's own chat belongs to the alerts: never reply to it here
  IF EXISTS (SELECT 1 FROM clinics WHERE telegram_chat_id = p_chat_id::text) THEN
    RETURN NULL;
  END IF;

  IF v_text ~ '^/?STOP$' THEN
    UPDATE patient_contacts SET stopped_at = now() WHERE chat_id = p_chat_id;
    RETURN 'Okay, no more reminders. To start them again, ask the receptionist for a new code on your next call.';
  END IF;

  IF v_text ~ '^/?CANCEL$' THEN
    SELECT * INTO v_contact FROM patient_contacts WHERE chat_id = p_chat_id AND stopped_at IS NULL;
    IF NOT FOUND THEN
      RETURN 'I do not have a booking linked to this chat. Ask the receptionist for a code on your next call.';
    END IF;
    SELECT * INTO v_appt FROM upcoming_for_phone(v_contact.phone) ORDER BY starts_at LIMIT 1;
    IF NOT FOUND THEN
      RETURN 'You have no upcoming appointment to cancel.';
    END IF;
    PERFORM cancel_appointment(v_appt.id, v_contact.phone);
    RETURN 'Cancelled your appointment with ' || v_appt.doctor_name || ' on '
      || trim(to_char(v_appt.starts_at AT TIME ZONE 'Asia/Kolkata', 'FMDay DD FMMonth, FMHH12:MI AM')) || '.';
  END IF;

  v_code := substring(v_text FROM '^(?:/START +)?([0-9]{6})$');
  IF v_code IS NOT NULL THEN
    IF (SELECT count(*) FROM link_failures WHERE chat_id = p_chat_id AND at > now() - interval '10 minutes') >= 5 THEN
      RETURN 'Too many wrong codes. Please wait ten minutes and try again.';
    END IF;
    UPDATE patient_contacts SET chat_id = p_chat_id, linked_at = now(), stopped_at = NULL, code = NULL, code_expires_at = NULL
    WHERE code = v_code AND code_expires_at > now()
    RETURNING * INTO v_contact;
    IF NOT FOUND THEN
      INSERT INTO link_failures (chat_id) VALUES (p_chat_id);
      RETURN 'That code was not right, or it has expired. Ask the receptionist for a new one.';
    END IF;
    RETURN 'Done. I will remind you before your appointments at the number ending '
      || right(v_contact.phone, 4) || '. Reply CANCEL to cancel the next one, or STOP to stop reminders.';
  END IF;

  RETURN 'Hello! To get appointment reminders, send the 6 digit code the receptionist read out on your call.'
    || ' Reply STOP at any time to stop.';
END;
$$ LANGUAGE plpgsql;

-- Reminders to send now: booked appointments in the next 24 hours for patients who opted in.
CREATE FUNCTION due_reminders() RETURNS TABLE (chat_id bigint, appointment_id int, text text) AS $$
  SELECT c.chat_id, a.id,
         'Reminder from ' || cl.name || ': your appointment with ' || d.name || ' is on '
         || trim(to_char(a.starts_at AT TIME ZONE 'Asia/Kolkata', 'FMDay DD FMMonth, FMHH12:MI AM'))
         || '. Reply CANCEL to cancel it, or STOP to stop reminders.'
  FROM appointments a
  JOIN patient_contacts c ON c.phone = a.phone AND c.chat_id IS NOT NULL AND c.stopped_at IS NULL
  JOIN doctors d ON d.id = a.doctor_id
  JOIN clinics cl ON cl.id = a.clinic_id
  WHERE a.status = 'booked'
    AND a.starts_at > now() AND a.starts_at <= now() + interval '24 hours'
    AND a.created_at < now() - interval '2 hours'  -- not straight after booking it
    AND NOT EXISTS (SELECT 1 FROM reminders_sent r WHERE r.appointment_id = a.id)
  ORDER BY a.starts_at;
$$ LANGUAGE sql STABLE;

CREATE FUNCTION mark_reminder_sent(p_appointment_id int) RETURNS void AS $$
  INSERT INTO reminders_sent (appointment_id) VALUES (p_appointment_id) ON CONFLICT DO NOTHING;
$$ LANGUAGE sql;

CREATE FUNCTION telegram_next_offset() RETURNS bigint AS $$
  SELECT last_update_id + 1 FROM telegram_poll WHERE id = 1;
$$ LANGUAGE sql STABLE;

CREATE FUNCTION save_telegram_offset(p_last_update_id bigint) RETURNS void AS $$
  UPDATE telegram_poll SET last_update_id = greatest(last_update_id, p_last_update_id) WHERE id = 1;
$$ LANGUAGE sql;
