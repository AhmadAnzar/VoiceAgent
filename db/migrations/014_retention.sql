-- Data retention: personal data is not kept forever.
--
-- purge_old_data() is run by the "Data Retention" workflow every week. It removes or anonymises, never
-- touching anything still needed to run the clinic:
--
--   calls (transcript, summary)       deleted after p_call_days (default 90)
--   callbacks that are done           deleted after p_call_days; open ones are never deleted
--   appointments (name, phone)        anonymised after p_appointment_days (default 365); the row stays
--                                     so statistics and the audit trail still add up
--   Telegram links that were stopped, or never completed   deleted after a grace period
--   failed Telegram code attempts     deleted after a day
--
-- The numbers are defaults for the owner to decide, not legal advice. admin_actions holds ids only, so it is kept.

CREATE FUNCTION purge_old_data(p_call_days int DEFAULT 90, p_appointment_days int DEFAULT 365) RETURNS jsonb AS $$
DECLARE
  v_calls     int;
  v_callbacks int;
  v_appts     int;
  v_contacts  int;
  v_failures  int;
BEGIN
  IF p_call_days < 1 OR p_appointment_days < 1 THEN
    RAISE EXCEPTION 'invalid_request: retention periods must be at least one day';
  END IF;

  -- a callback keeps its own life; it only loses the pointer to a call that is going away
  UPDATE callbacks SET call_id = NULL
  WHERE call_id IN (SELECT id FROM calls WHERE started_at < now() - make_interval(days => p_call_days));

  DELETE FROM calls WHERE started_at < now() - make_interval(days => p_call_days);
  GET DIAGNOSTICS v_calls = ROW_COUNT;

  DELETE FROM callbacks WHERE status = 'done' AND created_at < now() - make_interval(days => p_call_days);
  GET DIAGNOSTICS v_callbacks = ROW_COUNT;

  UPDATE appointments SET patient_name = '(removed)', phone = '0000000000'
  WHERE starts_at < now() - make_interval(days => p_appointment_days)
    AND (patient_name <> '(removed)' OR phone <> '0000000000');
  GET DIAGNOSTICS v_appts = ROW_COUNT;

  DELETE FROM patient_contacts
  WHERE (stopped_at IS NOT NULL AND stopped_at < now() - interval '30 days')
     OR (chat_id IS NULL AND code_expires_at IS NOT NULL AND code_expires_at < now() - interval '7 days');
  GET DIAGNOSTICS v_contacts = ROW_COUNT;

  DELETE FROM link_failures WHERE at < now() - interval '1 day';
  GET DIAGNOSTICS v_failures = ROW_COUNT;

  RETURN jsonb_build_object('calls_deleted', v_calls, 'callbacks_deleted', v_callbacks,
                            'appointments_anonymised', v_appts, 'telegram_links_deleted', v_contacts,
                            'link_failures_deleted', v_failures);
END;
$$ LANGUAGE plpgsql;
