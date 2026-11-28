-- One entry point for every dashboard action. It runs the action and returns the outcome as data:
--   {"ok": true,  "data": ...}
--   {"ok": false, "error": "slot_unavailable: that slot was just taken"}
-- so the HTTP layer (n8n) only relays JSON and never has to interpret database errors. Only the
-- errors we raise on purpose, and bad input, are reported; a genuine bug still fails loudly.
-- An action that fails is rolled back completely (the BEGIN ... EXCEPTION block is a savepoint).

-- Strict input parsing. Postgres happily reads words such as 'yesterday', 'tomorrow' or 'infinity'
-- as timestamps; an API must not. Timestamps need an explicit time zone offset, dates must be
-- YYYY-MM-DD, and a missing value is an error rather than a silent NULL.
CREATE FUNCTION api_timestamptz(p_text text, p_label text) RETURNS timestamptz AS $$
BEGIN
  IF p_text IS NULL OR p_text !~ '^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}(:?\d{2})?)$' THEN
    RAISE EXCEPTION 'invalid_request: % must look like 2026-12-01T10:00:00+05:30', p_label;
  END IF;
  RETURN p_text::timestamptz;
END;
$$ LANGUAGE plpgsql IMMUTABLE;

CREATE FUNCTION api_date(p_text text, p_label text) RETURNS date AS $$
BEGIN
  IF p_text IS NULL OR p_text !~ '^\d{4}-\d{2}-\d{2}$' THEN
    RAISE EXCEPTION 'invalid_request: % must look like 2026-12-01', p_label;
  END IF;
  RETURN p_text::date;
END;
$$ LANGUAGE plpgsql IMMUTABLE;

CREATE FUNCTION api_int(p_text text, p_label text) RETURNS int AS $$
BEGIN
  IF p_text IS NULL OR p_text !~ '^-?\d{1,9}$' THEN
    RAISE EXCEPTION 'invalid_request: % is required and must be a whole number', p_label;
  END IF;
  RETURN p_text::int;
END;
$$ LANGUAGE plpgsql IMMUTABLE;

CREATE OR REPLACE FUNCTION admin_api(p_action text, p_args jsonb) RETURNS jsonb AS $$
DECLARE
  a      jsonb := coalesce(p_args, '{}'::jsonb);
  result jsonb;
BEGIN
  IF jsonb_typeof(a) <> 'object' THEN
    RETURN jsonb_build_object('ok', false, 'error', 'invalid_request: send a JSON object');
  END IF;

  CASE p_action
    WHEN 'slots' THEN
      SELECT coalesce(jsonb_agg(jsonb_build_object(
               'starts_at', to_char(s.starts_at AT TIME ZONE 'Asia/Kolkata', 'YYYY-MM-DD"T"HH24:MI:SS') || '+05:30',
               'label', trim(to_char(s.starts_at AT TIME ZONE 'Asia/Kolkata', 'FMHH12:MI AM'))) ORDER BY s.starts_at), '[]'::jsonb)
        INTO result
        FROM find_slots(api_int(a->>'doctor_id', 'doctor_id'),
                        (api_date(a->>'date', 'date'))::timestamp AT TIME ZONE 'Asia/Kolkata',
                        ((api_date(a->>'date', 'date')) + 1)::timestamp AT TIME ZONE 'Asia/Kolkata', 50) s;
    WHEN 'book' THEN
      SELECT to_jsonb(r) INTO result FROM admin_book_appointment(
        api_int(a->>'doctor_id', 'doctor_id'), api_timestamptz(a->>'starts_at', 'starts_at'), a->>'patient_name', a->>'phone') r;
    WHEN 'cancel' THEN
      SELECT to_jsonb(r) INTO result FROM admin_cancel_appointment(api_int(a->>'appointment_id', 'appointment_id')) r;
    WHEN 'block' THEN
      SELECT to_jsonb(r) INTO result FROM block_time(
        api_int(a->>'doctor_id', 'doctor_id'), api_timestamptz(a->>'from', 'from'), api_timestamptz(a->>'to', 'to'), a->>'reason') r;
    WHEN 'unblock' THEN
      SELECT to_jsonb(r) INTO result FROM unblock_time(api_int(a->>'id', 'id')) r;
    WHEN 'callback_done' THEN
      SELECT to_jsonb(r) INTO result FROM complete_callback(api_int(a->>'id', 'id')) r;
    WHEN 'answer' THEN
      SELECT to_jsonb(r) INTO result FROM resolve_question(
        api_int(a->>'id', 'id'), a->>'answer', coalesce((a->>'dismiss')::boolean, false)) r;
    ELSE
      RETURN jsonb_build_object('ok', false, 'error', 'invalid_request: unknown action');
  END CASE;

  RETURN jsonb_build_object('ok', true, 'data', result);
EXCEPTION
  -- the errors our own functions raise (slot_unavailable, conflicts, not_found, invalid_*, ...)
  WHEN raise_exception THEN
    RETURN jsonb_build_object('ok', false, 'error', SQLERRM);
  -- malformed input: a letter where a number belongs, an impossible date, a missing value, ...
  WHEN check_violation OR invalid_text_representation OR invalid_datetime_format
     OR datetime_field_overflow OR numeric_value_out_of_range OR not_null_violation
     OR foreign_key_violation OR unique_violation THEN
    RETURN jsonb_build_object('ok', false, 'error', 'invalid_request: please check the values you entered');
END;
$$ LANGUAGE plpgsql;
