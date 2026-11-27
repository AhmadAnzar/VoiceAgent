-- Read-only snapshot for the owner dashboard. The n8n "Dashboard API" workflow returns this JSON
-- as is, so the shape lives in one tested place. All times are timestamptz; the page formats them
-- in Asia/Kolkata. Stats cover the last 7 days.

CREATE FUNCTION dashboard_snapshot() RETURNS json AS $$
  SELECT json_build_object(
    'generated_at', now(),
    'clinic', (SELECT name FROM clinics WHERE id = 1),

    'today', COALESCE((
      SELECT json_agg(row_to_json(t) ORDER BY t.starts_at) FROM (
        SELECT a.id, d.name AS doctor, a.patient_name AS patient, a.phone, a.starts_at, a.source
        FROM appointments a JOIN doctors d ON d.id = a.doctor_id
        WHERE a.status = 'booked'
          AND (a.starts_at AT TIME ZONE 'Asia/Kolkata')::date = (now() AT TIME ZONE 'Asia/Kolkata')::date
      ) t), '[]'::json),

    'upcoming', COALESCE((
      SELECT json_agg(row_to_json(t) ORDER BY t.starts_at) FROM (
        SELECT a.id, d.name AS doctor, a.patient_name AS patient, a.phone, a.starts_at, a.source
        FROM appointments a JOIN doctors d ON d.id = a.doctor_id
        WHERE a.status = 'booked'
          AND (a.starts_at AT TIME ZONE 'Asia/Kolkata')::date > (now() AT TIME ZONE 'Asia/Kolkata')::date
          AND a.starts_at < now() + interval '8 days'
        ORDER BY a.starts_at LIMIT 50
      ) t), '[]'::json),

    'callbacks', COALESCE((
      SELECT json_agg(row_to_json(t) ORDER BY t.created_at DESC) FROM (
        SELECT id, name, phone, reason, created_at FROM callbacks
        WHERE status = 'open' ORDER BY created_at DESC LIMIT 20
      ) t), '[]'::json),

    'calls', COALESCE((
      SELECT json_agg(row_to_json(t) ORDER BY t.started_at DESC) FROM (
        SELECT id, started_at, duration_s, outcome, summary, transcript, latency_ms_p50, latency_ms_p95
        FROM calls ORDER BY started_at DESC LIMIT 20
      ) t), '[]'::json),

    'stats', (
      SELECT json_build_object(
        'days', 7,
        'calls', count(*),
        'emergencies', count(*) FILTER (WHERE outcome = 'emergency'),
        'avg_duration_s', round(avg(duration_s)),
        'median_p50_ms', round(percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms_p50)),
        'p95_ms', round(percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms_p95)),
        'outcomes', COALESCE((
          SELECT json_object_agg(outcome, n) FROM (
            SELECT COALESCE(outcome, 'unknown') AS outcome, count(*) AS n
            FROM calls WHERE started_at > now() - interval '7 days' GROUP BY 1
          ) o), '{}'::json),
        'bookings', (SELECT count(*) FROM appointments WHERE created_at > now() - interval '7 days'),
        'cancellations', (SELECT count(*) FROM appointments
                          WHERE status = 'cancelled' AND created_at > now() - interval '7 days'),
        'open_callbacks', (SELECT count(*) FROM callbacks WHERE status = 'open')
      ) FROM calls WHERE started_at > now() - interval '7 days'
    )
  );
$$ LANGUAGE sql STABLE;
