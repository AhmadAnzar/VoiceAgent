-- Read-only snapshot for the owner dashboard. The n8n "Dashboard API" workflow returns this JSON
-- as is, so the shape lives in one tested place. All times are timestamptz; the page formats them
-- in Asia/Kolkata. Stats cover the last 7 days.

CREATE OR REPLACE FUNCTION dashboard_snapshot() RETURNS json AS $$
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

    'doctors', COALESCE((
      SELECT json_agg(row_to_json(t) ORDER BY t.id) FROM (
        SELECT id, name, specialty, slot_minutes FROM doctors WHERE clinic_id = 1
      ) t), '[]'::json),

    -- blocked periods that have not ended yet
    'blocks', COALESCE((
      SELECT json_agg(row_to_json(t) ORDER BY t.starts_at) FROM (
        SELECT b.id, b.doctor_id, d.name AS doctor, b.starts_at, b.ends_at, b.reason
        FROM blocked_slots b JOIN doctors d ON d.id = b.doctor_id
        WHERE b.ends_at > now() ORDER BY b.starts_at LIMIT 20
      ) t), '[]'::json),

    'unanswered', COALESCE((
      SELECT json_agg(row_to_json(t) ORDER BY t.times_asked DESC, t.last_asked_at DESC) FROM (
        SELECT id, question, times_asked, first_asked_at, last_asked_at
        FROM unanswered_questions WHERE status = 'open'
        ORDER BY times_asked DESC, last_asked_at DESC LIMIT 10
      ) t), '[]'::json),

    'calls', COALESCE((
      SELECT json_agg(row_to_json(t) ORDER BY t.started_at DESC) FROM (
        SELECT id, started_at, duration_s, outcome, summary, transcript, latency_ms_p50, latency_ms_p95
        FROM calls ORDER BY started_at DESC LIMIT 20
      ) t), '[]'::json),

    -- One entry per day for the last 7 days (oldest first), zero-filled, for the calls chart.
    'daily', (
      SELECT json_agg(
               json_build_object('day', g.d::date, 'calls', COALESCE(c.n, 0), 'bookings', COALESCE(b.n, 0))
               ORDER BY g.d)
      FROM generate_series((now() AT TIME ZONE 'Asia/Kolkata')::date - 6,
                           (now() AT TIME ZONE 'Asia/Kolkata')::date, interval '1 day') AS g(d)
      LEFT JOIN (SELECT (started_at AT TIME ZONE 'Asia/Kolkata')::date AS day, count(*) AS n
                 FROM calls GROUP BY 1) c ON c.day = g.d::date
      LEFT JOIN (SELECT (created_at AT TIME ZONE 'Asia/Kolkata')::date AS day, count(*) AS n
                 FROM appointments GROUP BY 1) b ON b.day = g.d::date
    ),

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
        'open_callbacks', (SELECT count(*) FROM callbacks WHERE status = 'open'),
        'open_unanswered', (SELECT count(*) FROM unanswered_questions WHERE status = 'open')
      ) FROM calls WHERE started_at > now() - interval '7 days'
    )
  );
$$ LANGUAGE sql STABLE;
