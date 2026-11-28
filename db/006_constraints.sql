-- Integrity guards enforced by the database itself, so they hold for every route into the data:
-- the voice bot, manual SQL, and any future dashboard form. The booking functions already
-- normalise and validate input; these constraints are the last line of defence if something
-- bypasses them.

ALTER TABLE appointments
  ADD CONSTRAINT appointments_phone_format CHECK (phone ~ '^[0-9]{10}$'),
  ADD CONSTRAINT appointments_name_not_blank CHECK (length(trim(patient_name)) >= 2);

ALTER TABLE callbacks
  ADD CONSTRAINT callbacks_reason_not_blank CHECK (length(trim(reason)) > 0);

ALTER TABLE calls
  ADD CONSTRAINT calls_outcome_known CHECK (
    outcome IS NULL OR outcome IN
      ('booked', 'cancelled', 'callback', 'faq', 'availability', 'emergency', 'other', 'dropped')),
  ADD CONSTRAINT calls_duration_sane CHECK (duration_s IS NULL OR duration_s BETWEEN 0 AND 86400),
  ADD CONSTRAINT calls_latency_sane CHECK (
    (latency_ms_p50 IS NULL OR latency_ms_p50 >= 0) AND (latency_ms_p95 IS NULL OR latency_ms_p95 >= 0));

-- Only web URLs may be fetched by the Google Docs sync workflow (no file:, javascript:, etc.).
ALTER TABLE doc_sources
  ADD CONSTRAINT doc_sources_url_scheme CHECK (export_url ~* '^https?://');
