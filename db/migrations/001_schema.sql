-- Voice Receptionist schema (single clinic for now; clinic_id kept for later multi-tenancy).
-- Booking logic lives in SQL functions so the n8n workflows stay thin and pytest can test them.
CREATE EXTENSION IF NOT EXISTS vector;
SET timezone = 'Asia/Kolkata';

CREATE TABLE clinics (
  id               serial PRIMARY KEY,
  name             text NOT NULL,
  greeting         text NOT NULL,
  telegram_chat_id text
);

CREATE TABLE doctors (
  id           serial PRIMARY KEY,
  clinic_id    int NOT NULL REFERENCES clinics(id),
  name         text NOT NULL,
  specialty    text NOT NULL,
  slot_minutes int  NOT NULL CHECK (slot_minutes BETWEEN 5 AND 120)
);

-- weekday follows Postgres EXTRACT(dow): 0 = Sunday .. 6 = Saturday
CREATE TABLE schedules (
  id         serial PRIMARY KEY,
  doctor_id  int NOT NULL REFERENCES doctors(id),
  weekday    int NOT NULL CHECK (weekday BETWEEN 0 AND 6),
  start_time time NOT NULL,
  end_time   time NOT NULL CHECK (end_time > start_time)
);

CREATE TABLE blocked_slots (
  id        serial PRIMARY KEY,
  doctor_id int NOT NULL REFERENCES doctors(id),
  starts_at timestamptz NOT NULL,
  ends_at   timestamptz NOT NULL CHECK (ends_at > starts_at),
  reason    text
);

CREATE TABLE appointments (
  id           serial PRIMARY KEY,
  clinic_id    int NOT NULL REFERENCES clinics(id),
  doctor_id    int NOT NULL REFERENCES doctors(id),
  patient_name text NOT NULL,
  phone        text NOT NULL,
  starts_at    timestamptz NOT NULL,
  status       text NOT NULL DEFAULT 'booked' CHECK (status IN ('booked', 'cancelled')),
  source       text NOT NULL DEFAULT 'voice',
  created_at   timestamptz NOT NULL DEFAULT now()
);
-- The guarantee against double-booking, enforced by the database itself.
CREATE UNIQUE INDEX appointments_no_double_booking
  ON appointments (doctor_id, starts_at) WHERE status = 'booked';

-- Document chunks written and read by n8n's PGVector Store nodes (their default column names).
-- 768 dims = nomic-embed-text (Ollama). metadata holds the source filename, so re-indexing a
-- file deletes its old chunks first.
CREATE TABLE doc_chunks (
  id        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  text      text NOT NULL,
  metadata  jsonb NOT NULL DEFAULT '{}',
  embedding vector(768)
);
CREATE INDEX doc_chunks_embedding_idx ON doc_chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX doc_chunks_filename_idx ON doc_chunks ((metadata->>'filename'));

CREATE TABLE calls (
  id             serial PRIMARY KEY,
  clinic_id      int NOT NULL REFERENCES clinics(id),
  started_at     timestamptz NOT NULL DEFAULT now(),
  duration_s     int,
  outcome        text,   -- booked | cancelled | faq | callback | emergency | dropped
  summary        text,
  transcript     text,
  latency_ms_p50 int,
  latency_ms_p95 int
);

CREATE TABLE callbacks (
  id         serial PRIMARY KEY,
  clinic_id  int NOT NULL REFERENCES clinics(id),
  call_id    int REFERENCES calls(id),
  name       text,
  phone      text,
  reason     text NOT NULL,
  status     text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'done')),
  created_at timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- Tool functions (called by the n8n MCP workflows)
-- ---------------------------------------------------------------------------

-- Free slots in [p_from, p_to), earliest first. p_doctor_id NULL = any doctor.
CREATE FUNCTION find_slots(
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
  LIMIT LEAST(GREATEST(p_limit, 1), 10);
$$ LANGUAGE sql STABLE;

-- Books a slot. Raises a readable error if the slot is invalid or taken.
CREATE FUNCTION book_appointment(
  p_doctor_id int,
  p_starts_at timestamptz,
  p_name  text,
  p_phone text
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
  INSERT INTO appointments (clinic_id, doctor_id, patient_name, phone, starts_at)
  SELECT d.clinic_id, d.id, trim(p_name), v_phone, p_starts_at FROM doctors d WHERE d.id = p_doctor_id
  RETURNING * INTO v_row;
  RETURN v_row;
EXCEPTION WHEN unique_violation THEN
  RAISE EXCEPTION 'slot_unavailable: that slot was just taken';
END;
$$ LANGUAGE plpgsql;

-- Cancels an upcoming booking; the phone must match so one caller cannot cancel another's.
CREATE FUNCTION cancel_appointment(p_id int, p_phone text) RETURNS appointments AS $$
DECLARE
  v_phone text := right(regexp_replace(coalesce(p_phone, ''), '[^0-9]', '', 'g'), 10);
  v_row appointments;
BEGIN
  UPDATE appointments SET status = 'cancelled'
  WHERE id = p_id AND phone = v_phone AND status = 'booked' AND starts_at > now()
  RETURNING * INTO v_row;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'not_found: no upcoming booking with that id and phone number';
  END IF;
  RETURN v_row;
END;
$$ LANGUAGE plpgsql;

-- Upcoming bookings for a phone number (used to find the id to cancel).
CREATE FUNCTION upcoming_for_phone(p_phone text)
RETURNS TABLE (id int, doctor_name text, patient_name text, starts_at timestamptz) AS $$
  SELECT a.id, d.name, a.patient_name, a.starts_at
  FROM appointments a JOIN doctors d ON d.id = a.doctor_id
  WHERE a.phone = right(regexp_replace(coalesce(p_phone, ''), '[^0-9]', '', 'g'), 10)
    AND a.status = 'booked' AND a.starts_at > now()
  ORDER BY a.starts_at LIMIT 5;
$$ LANGUAGE sql STABLE;
