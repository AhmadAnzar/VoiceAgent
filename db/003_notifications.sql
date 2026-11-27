-- Clinic alerts. The database announces events on the `clinic_events` channel and an n8n
-- workflow (Clinic Alerts) forwards them to Telegram. Triggers mean every route into the
-- data fires an alert: the voice bot, a manual insert, or a future dashboard.
-- NOTIFY is delivered only when the transaction commits, so rolled-back tests stay silent.

CREATE FUNCTION notify_clinic_event() RETURNS trigger AS $$
DECLARE
  v_msg  text;
  v_chat text;
  v_doc  text;
  v_when text;
BEGIN
  IF TG_TABLE_NAME = 'appointments' THEN
    SELECT telegram_chat_id INTO v_chat FROM clinics WHERE id = NEW.clinic_id;
    SELECT name INTO v_doc FROM doctors WHERE id = NEW.doctor_id;
    v_when := trim(to_char(NEW.starts_at AT TIME ZONE 'Asia/Kolkata', 'FMDay DD FMMonth, FMHH12:MI AM'));
    IF TG_OP = 'INSERT' AND NEW.status = 'booked' THEN
      v_msg := format(E'New booking\n%s with %s\n%s\nPhone: %s\nSource: %s',
                      NEW.patient_name, v_doc, v_when, NEW.phone, NEW.source);
    ELSIF TG_OP = 'UPDATE' AND OLD.status = 'booked' AND NEW.status = 'cancelled' THEN
      v_msg := format(E'Appointment cancelled\n%s with %s\n%s\nPhone: %s',
                      NEW.patient_name, v_doc, v_when, NEW.phone);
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

CREATE TRIGGER appointments_notify AFTER INSERT OR UPDATE ON appointments
  FOR EACH ROW EXECUTE FUNCTION notify_clinic_event();
CREATE TRIGGER callbacks_notify AFTER INSERT ON callbacks
  FOR EACH ROW EXECUTE FUNCTION notify_clinic_event();
CREATE TRIGGER calls_notify AFTER INSERT ON calls
  FOR EACH ROW EXECUTE FUNCTION notify_clinic_event();
