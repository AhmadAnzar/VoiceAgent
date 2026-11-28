-- Nightly owner digest. owner_digest() builds the whole message in SQL so it is testable; the n8n
-- "Nightly Digest" workflow only schedules it and sends the text to Telegram.

-- When a booking was cancelled. A trigger sets it, so it is recorded however the booking was
-- cancelled (the bot, a reschedule, manual SQL, a future dashboard form).
ALTER TABLE appointments ADD COLUMN cancelled_at timestamptz;

CREATE FUNCTION set_cancelled_at() RETURNS trigger AS $$
BEGIN
  IF NEW.status = 'cancelled' AND OLD.status IS DISTINCT FROM 'cancelled' THEN
    NEW.cancelled_at := now();
  ELSIF NEW.status <> 'cancelled' THEN
    NEW.cancelled_at := NULL;
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER appointments_cancelled_at BEFORE UPDATE ON appointments
  FOR EACH ROW EXECUTE FUNCTION set_cancelled_at();

-- Plain-text summary of "today" (India time) plus tomorrow's schedule.
CREATE FUNCTION owner_digest() RETURNS text AS $$
DECLARE
  v_today     date := (now() AT TIME ZONE 'Asia/Kolkata')::date;
  v_calls     int;
  v_breakdown text;
  v_booked    int;
  v_moved     int;
  v_cancelled int;
  v_emerg     int;
  v_median    numeric;
  v_callbacks int;
  v_tomorrow  int;
  v_out       text;
  r           record;
  v_listed    int := 0;
BEGIN
  SELECT count(*),
         count(*) FILTER (WHERE outcome = 'emergency'),
         round(percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms_p50))
    INTO v_calls, v_emerg, v_median
    FROM calls WHERE (started_at AT TIME ZONE 'Asia/Kolkata')::date = v_today;

  SELECT string_agg(outcome || ' ' || n, ', ' ORDER BY n DESC, outcome) INTO v_breakdown FROM (
    SELECT coalesce(outcome, 'unknown') AS outcome, count(*) AS n FROM calls
    WHERE (started_at AT TIME ZONE 'Asia/Kolkata')::date = v_today GROUP BY 1) o;

  SELECT count(*) FILTER (WHERE rescheduled_from IS NULL),
         count(*) FILTER (WHERE rescheduled_from IS NOT NULL)
    INTO v_booked, v_moved
    FROM appointments WHERE (created_at AT TIME ZONE 'Asia/Kolkata')::date = v_today;

  -- a booking cancelled only because it was moved is counted under "moved", not "cancelled"
  SELECT count(*) INTO v_cancelled FROM appointments a
   WHERE a.status = 'cancelled' AND (a.cancelled_at AT TIME ZONE 'Asia/Kolkata')::date = v_today
     AND NOT EXISTS (SELECT 1 FROM appointments c WHERE c.rescheduled_from = a.id);

  SELECT count(*) INTO v_callbacks FROM callbacks WHERE status = 'open';

  SELECT count(*) INTO v_tomorrow FROM appointments
   WHERE status = 'booked' AND (starts_at AT TIME ZONE 'Asia/Kolkata')::date = v_today + 1;

  v_out := 'Daily summary, ' || trim(to_char(v_today, 'FMDay DD FMMonth')) || E'\n\n';

  IF v_calls = 0 THEN
    v_out := v_out || E'Calls: none today\n';
  ELSE
    v_out := v_out || 'Calls: ' || v_calls || ' (' || coalesce(v_breakdown, '') || E')\n';
    IF v_median IS NOT NULL THEN
      v_out := v_out || 'Typical reply time: ' || to_char(v_median / 1000.0, 'FM0.0') || E' s\n';
    END IF;
  END IF;

  v_out := v_out || 'Bookings made: ' || v_booked || ', moved: ' || v_moved || ', cancelled: ' || v_cancelled || E'\n';

  IF v_emerg > 0 THEN
    v_out := v_out || 'EMERGENCIES FLAGGED: ' || v_emerg || E'\n';
  END IF;

  v_out := v_out || 'Open callback requests: ' || v_callbacks || E'\n\n';

  IF v_tomorrow = 0 THEN
    v_out := v_out || 'Tomorrow: no appointments booked yet.';
  ELSE
    v_out := v_out || 'Tomorrow: ' || v_tomorrow || CASE WHEN v_tomorrow = 1 THEN ' appointment' ELSE ' appointments' END || E'\n';
    FOR r IN
      SELECT to_char(a.starts_at AT TIME ZONE 'Asia/Kolkata', 'FMHH12:MI AM') AS t, a.patient_name, d.name AS doctor
        FROM appointments a JOIN doctors d ON d.id = a.doctor_id
       WHERE a.status = 'booked' AND (a.starts_at AT TIME ZONE 'Asia/Kolkata')::date = v_today + 1
       ORDER BY a.starts_at LIMIT 12
    LOOP
      v_out := v_out || r.t || '  ' || r.patient_name || ' with ' || r.doctor || E'\n';
      v_listed := v_listed + 1;
    END LOOP;
    IF v_tomorrow > v_listed THEN
      v_out := v_out || '... and ' || (v_tomorrow - v_listed) || ' more' || E'\n';
    END IF;
    v_out := rtrim(v_out, E'\n');
  END IF;

  RETURN v_out;
END;
$$ LANGUAGE plpgsql STABLE;
