-- Atomic reschedule. Moving an appointment used to be two steps the LLM had to sequence (book the
-- new slot, then cancel the old one); a failure between them could leave a caller with two
-- bookings or none. reschedule_appointment() does both inside one transaction: if the new slot is
-- unavailable the old booking is untouched.

ALTER TABLE appointments
  ADD COLUMN rescheduled_from int REFERENCES appointments(id);

CREATE FUNCTION reschedule_appointment(
  p_id int,
  p_phone text,
  p_new_starts_at timestamptz,
  p_new_doctor_id int DEFAULT NULL   -- NULL keeps the same doctor
) RETURNS appointments AS $$
DECLARE
  v_phone text := right(regexp_replace(coalesce(p_phone, ''), '[^0-9]', '', 'g'), 10);
  v_old   appointments;
  v_new   appointments;
  v_doc   int;
BEGIN
  -- lock the booking so two reschedules of the same appointment cannot interleave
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

  -- book_appointment re-validates the slot; any error aborts the whole function, old row intact
  v_new := book_appointment(v_doc, p_new_starts_at, v_old.patient_name, v_old.phone);
  UPDATE appointments SET rescheduled_from = v_old.id WHERE id = v_new.id RETURNING * INTO v_new;
  UPDATE appointments SET status = 'cancelled' WHERE id = v_old.id;
  RETURN v_new;
END;
$$ LANGUAGE plpgsql;

-- Alerts: one "rescheduled" message instead of a separate "new booking" and "cancelled" pair.
CREATE OR REPLACE FUNCTION notify_clinic_event() RETURNS trigger AS $$
DECLARE
  v_msg  text;
  v_chat text;
  v_doc  text;
  v_when text;
  v_was  text;
BEGIN
  IF TG_TABLE_NAME = 'appointments' THEN
    SELECT telegram_chat_id INTO v_chat FROM clinics WHERE id = NEW.clinic_id;
    SELECT name INTO v_doc FROM doctors WHERE id = NEW.doctor_id;
    v_when := trim(to_char(NEW.starts_at AT TIME ZONE 'Asia/Kolkata', 'FMDay DD FMMonth, FMHH12:MI AM'));
    IF TG_OP = 'INSERT' AND NEW.status = 'booked' THEN
      IF NEW.rescheduled_from IS NOT NULL THEN
        SELECT trim(to_char(starts_at AT TIME ZONE 'Asia/Kolkata', 'FMDay DD FMMonth, FMHH12:MI AM'))
          INTO v_was FROM appointments WHERE id = NEW.rescheduled_from;
        v_msg := format(E'Appointment rescheduled\n%s with %s\nNow: %s\nWas: %s\nPhone: %s',
                        NEW.patient_name, v_doc, v_when, coalesce(v_was, 'unknown'), NEW.phone);
      ELSE
        v_msg := format(E'New booking\n%s with %s\n%s\nPhone: %s\nSource: %s',
                        NEW.patient_name, v_doc, v_when, NEW.phone, NEW.source);
      END IF;
    ELSIF TG_OP = 'UPDATE' AND OLD.status = 'booked' AND NEW.status = 'cancelled' THEN
      -- a booking cancelled because it was moved is announced by the "rescheduled" message
      IF NOT EXISTS (SELECT 1 FROM appointments WHERE rescheduled_from = NEW.id) THEN
        v_msg := format(E'Appointment cancelled\n%s with %s\n%s\nPhone: %s',
                        NEW.patient_name, v_doc, v_when, NEW.phone);
      END IF;
    END IF;
  ELSIF TG_TABLE_NAME = 'callbacks' THEN
    SELECT telegram_chat_id INTO v_chat FROM clinics WHERE id = NEW.clinic_id;
    v_msg := format(E'Callback requested\nName: %s\nPhone: %s\nReason: %s',
                    coalesce(NEW.name, 'unknown'), coalesce(NEW.phone, 'unknown'), NEW.reason);
  ELSIF TG_TABLE_NAME = 'calls' AND NEW.outcome = 'emergency' THEN
    SELECT telegram_chat_id INTO v_chat FROM clinics WHERE id = NEW.clinic_id;
    v_msg := format(E'EMERGENCY flagged on a call\nThe caller was told to call 112.\n%s',
                    coalesce(NEW.summary, 'See the call log for the transcript.'));
  END IF;

  IF v_msg IS NOT NULL AND v_chat IS NOT NULL THEN
    PERFORM pg_notify('clinic_events', json_build_object('chat_id', v_chat, 'text', v_msg)::text);
  END IF;
  RETURN NULL;
END;
$$ LANGUAGE plpgsql;
