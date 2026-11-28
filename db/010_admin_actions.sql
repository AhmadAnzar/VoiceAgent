-- Owner actions from the dashboard: book by hand, cancel, block time off, mark callbacks done and
-- answer unanswered questions. Every action is a validated SQL function (so the booking rules and
-- the double-booking guarantee are the same as for the voice bot) and every action is written to
-- an audit log.

-- ---------------------------------------------------------------------------------------------
-- 1. Bookings carry a source, and find_slots can return a whole day for the booking form.
-- ---------------------------------------------------------------------------------------------
ALTER TABLE appointments
  ADD CONSTRAINT appointments_source_known CHECK (source IN ('voice', 'manual', 'telegram', 'demo'));

DROP FUNCTION book_appointment(int, timestamptz, text, text);
CREATE FUNCTION book_appointment(
  p_doctor_id int,
  p_starts_at timestamptz,
  p_name  text,
  p_phone text,
  p_source text DEFAULT 'voice'
) RETURNS appointments AS $$
DECLARE
  v_phone text := regexp_replace(coalesce(p_phone, ''), '[^0-9]', '', 'g');
  v_row appointments;
BEGIN
  IF length(trim(coalesce(p_name, ''))) < 2 THEN
    RAISE EXCEPTION 'invalid_name: patient name is required';
  END IF;
  IF v_phone ~ '^(91|0)?[6-9][0-9]{9}$' THEN
    v_phone := right(v_phone, 10);
  ELSE
    RAISE EXCEPTION 'invalid_phone: need a 10 digit Indian mobile number';
  END IF;
  -- the requested time must be a real, currently free slot
  IF NOT EXISTS (SELECT 1 FROM find_slots(p_doctor_id, p_starts_at, p_starts_at + interval '1 minute', 1)) THEN
    RAISE EXCEPTION 'slot_unavailable: that time is not an open slot for this doctor';
  END IF;
  INSERT INTO appointments (clinic_id, doctor_id, patient_name, phone, starts_at, source)
  SELECT d.clinic_id, d.id, trim(p_name), v_phone, p_starts_at, p_source FROM doctors d WHERE d.id = p_doctor_id
  RETURNING * INTO v_row;
  RETURN v_row;
EXCEPTION WHEN unique_violation THEN
  RAISE EXCEPTION 'slot_unavailable: that slot was just taken';
END;
$$ LANGUAGE plpgsql;

-- same body as before, with the cap raised from 10 to 50 so a form can list a whole day
CREATE OR REPLACE FUNCTION find_slots(
  p_doctor_id int,
  p_from timestamptz,
  p_to   timestamptz,
  p_limit int DEFAULT 3
) RETURNS TABLE (doctor_id int, doctor_name text, specialty text, starts_at timestamptz) AS $$
  SELECT d.id, d.name, d.specialty, s.slot
  FROM doctors d
  JOIN schedules sc ON sc.doctor_id = d.id
  CROSS JOIN LATERAL generate_series(
      (p_from AT TIME ZONE 'Asia/Kolkata')::date,
      (p_to   AT TIME ZONE 'Asia/Kolkata')::date,
      interval '1 day') AS day(d_)
  CROSS JOIN LATERAL generate_series(
      (day.d_::date + sc.start_time) AT TIME ZONE 'Asia/Kolkata',
      (day.d_::date + sc.end_time - make_interval(mins => d.slot_minutes)) AT TIME ZONE 'Asia/Kolkata',
      make_interval(mins => d.slot_minutes)) AS s(slot)
  WHERE sc.weekday = EXTRACT(dow FROM day.d_)::int
    AND (p_doctor_id IS NULL OR d.id = p_doctor_id)
    AND s.slot >= p_from AND s.slot < p_to
    AND s.slot > now()
    AND NOT EXISTS (SELECT 1 FROM appointments a
                    WHERE a.doctor_id = d.id AND a.starts_at = s.slot AND a.status = 'booked')
    AND NOT EXISTS (SELECT 1 FROM blocked_slots b
                    WHERE b.doctor_id = d.id AND s.slot >= b.starts_at AND s.slot < b.ends_at)
  ORDER BY s.slot, d.id
  LIMIT LEAST(GREATEST(p_limit, 1), 50);
$$ LANGUAGE sql STABLE;

-- a moved booking keeps the source of the one it replaces
CREATE OR REPLACE FUNCTION reschedule_appointment(
  p_id int,
  p_phone text,
  p_new_starts_at timestamptz,
  p_new_doctor_id int DEFAULT NULL
) RETURNS appointments AS $$
DECLARE
  v_phone text := right(regexp_replace(coalesce(p_phone, ''), '[^0-9]', '', 'g'), 10);
  v_old   appointments;
  v_new   appointments;
  v_doc   int;
BEGIN
  SELECT * INTO v_old FROM appointments
   WHERE id = p_id AND phone = v_phone AND status = 'booked' AND starts_at > now()
   FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'not_found: no upcoming booking with that id and phone number';
  END IF;
  v_doc := coalesce(p_new_doctor_id, v_old.doctor_id);
  IF v_doc = v_old.doctor_id AND p_new_starts_at = v_old.starts_at THEN
    RAISE EXCEPTION 'same_slot: the new time is the same as the current booking';
  END IF;
  v_new := book_appointment(v_doc, p_new_starts_at, v_old.patient_name, v_old.phone, v_old.source);
  UPDATE appointments SET rescheduled_from = v_old.id WHERE id = v_new.id RETURNING * INTO v_new;
  UPDATE appointments SET status = 'cancelled' WHERE id = v_old.id;
  RETURN v_new;
END;
$$ LANGUAGE plpgsql;

-- ---------------------------------------------------------------------------------------------
-- 2. Audit log of owner actions.
-- ---------------------------------------------------------------------------------------------
CREATE TABLE admin_actions (
  id     serial PRIMARY KEY,
  at     timestamptz NOT NULL DEFAULT now(),
  action text NOT NULL,
  detail jsonb NOT NULL DEFAULT '{}'
);
CREATE INDEX admin_actions_at_idx ON admin_actions (at DESC);

CREATE FUNCTION log_admin_action(p_action text, p_detail jsonb) RETURNS void AS $$
  INSERT INTO admin_actions (action, detail) VALUES (p_action, coalesce(p_detail, '{}'));
$$ LANGUAGE sql;

-- ---------------------------------------------------------------------------------------------
-- 3. The actions.
-- ---------------------------------------------------------------------------------------------

-- Book on behalf of a patient (the owner is the one asking, so no phone check is needed).
CREATE FUNCTION admin_book_appointment(p_doctor_id int, p_starts_at timestamptz, p_name text, p_phone text)
RETURNS appointments AS $$
DECLARE
  v_row appointments;
BEGIN
  v_row := book_appointment(p_doctor_id, p_starts_at, p_name, p_phone, 'manual');
  PERFORM log_admin_action('book', jsonb_build_object('appointment_id', v_row.id, 'doctor_id', p_doctor_id, 'starts_at', p_starts_at));
  RETURN v_row;
END;
$$ LANGUAGE plpgsql;

CREATE FUNCTION admin_cancel_appointment(p_id int) RETURNS appointments AS $$
DECLARE
  v_row appointments;
BEGIN
  UPDATE appointments SET status = 'cancelled'
   WHERE id = p_id AND status = 'booked' AND starts_at > now() - interval '12 hours'
   RETURNING * INTO v_row;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'not_found: that booking does not exist or is already cancelled';
  END IF;
  PERFORM log_admin_action('cancel', jsonb_build_object('appointment_id', p_id));
  RETURN v_row;
END;
$$ LANGUAGE plpgsql;

-- Block a doctor's time (leave, a holiday, a meeting). Refuses if patients are already booked in
-- that window, so nobody is silently left with an appointment that cannot happen.
CREATE FUNCTION block_time(p_doctor_id int, p_from timestamptz, p_to timestamptz, p_reason text)
RETURNS blocked_slots AS $$
DECLARE
  v_conflicts int;
  v_row blocked_slots;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM doctors WHERE id = p_doctor_id) THEN
    RAISE EXCEPTION 'invalid_doctor: no such doctor';
  END IF;
  IF p_from IS NULL OR p_to IS NULL OR p_to <= p_from THEN
    RAISE EXCEPTION 'invalid_range: the end must be after the start';
  END IF;
  IF p_to - p_from > interval '31 days' THEN
    RAISE EXCEPTION 'invalid_range: block at most 31 days at a time';
  END IF;
  IF p_to <= now() THEN
    RAISE EXCEPTION 'invalid_range: that time is already in the past';
  END IF;
  SELECT count(*) INTO v_conflicts FROM appointments a
   JOIN doctors d ON d.id = a.doctor_id
   WHERE a.doctor_id = p_doctor_id AND a.status = 'booked'
     AND a.starts_at < p_to AND a.starts_at + make_interval(mins => d.slot_minutes) > p_from;
  IF v_conflicts > 0 THEN
    RAISE EXCEPTION 'conflicts: % booked appointment(s) fall in that time; cancel or move them first', v_conflicts;
  END IF;
  INSERT INTO blocked_slots (doctor_id, starts_at, ends_at, reason)
  VALUES (p_doctor_id, p_from, p_to, nullif(trim(coalesce(p_reason, '')), ''))
  RETURNING * INTO v_row;
  PERFORM log_admin_action('block', jsonb_build_object('block_id', v_row.id, 'doctor_id', p_doctor_id, 'from', p_from, 'to', p_to));
  RETURN v_row;
END;
$$ LANGUAGE plpgsql;

CREATE FUNCTION unblock_time(p_id int) RETURNS blocked_slots AS $$
DECLARE
  v_row blocked_slots;
BEGIN
  DELETE FROM blocked_slots WHERE id = p_id RETURNING * INTO v_row;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'not_found: no such blocked period';
  END IF;
  PERFORM log_admin_action('unblock', jsonb_build_object('block_id', p_id));
  RETURN v_row;
END;
$$ LANGUAGE plpgsql;

CREATE FUNCTION complete_callback(p_id int) RETURNS callbacks AS $$
DECLARE
  v_row callbacks;
BEGIN
  UPDATE callbacks SET status = 'done' WHERE id = p_id AND status = 'open' RETURNING * INTO v_row;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'not_found: that callback does not exist or is already done';
  END IF;
  PERFORM log_admin_action('callback_done', jsonb_build_object('callback_id', p_id));
  RETURN v_row;
END;
$$ LANGUAGE plpgsql;

-- Answer (or dismiss) an unanswered question. An answer must say something; indexing the
-- answer into the knowledge base is done by the n8n workflow that calls this.
CREATE FUNCTION resolve_question(p_id int, p_answer text, p_dismiss boolean DEFAULT false)
RETURNS unanswered_questions AS $$
DECLARE
  v_answer text := trim(coalesce(p_answer, ''));
  v_row unanswered_questions;
BEGIN
  IF NOT p_dismiss AND length(v_answer) < 5 THEN
    RAISE EXCEPTION 'invalid_answer: write an answer of at least a few words';
  END IF;
  IF length(v_answer) > 2000 THEN
    RAISE EXCEPTION 'invalid_answer: keep the answer under 2000 characters';
  END IF;
  UPDATE unanswered_questions
     SET status = CASE WHEN p_dismiss THEN 'dismissed' ELSE 'answered' END,
         answer = nullif(v_answer, ''), resolved_at = now()
   WHERE id = p_id AND status = 'open'
   RETURNING * INTO v_row;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'not_found: that question does not exist or is already resolved';
  END IF;
  PERFORM log_admin_action(CASE WHEN p_dismiss THEN 'question_dismissed' ELSE 'question_answered' END,
                           jsonb_build_object('question_id', p_id));
  RETURN v_row;
END;
$$ LANGUAGE plpgsql;
