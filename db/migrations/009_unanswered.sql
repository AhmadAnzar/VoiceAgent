-- Questions the assistant could not answer from the clinic's documents. The assistant logs them
-- (via the log_unanswered_question tool) so the owner can see what callers are asking for and
-- add the answers. The same question asked again increases times_asked instead of adding a row.

CREATE TABLE unanswered_questions (
  id             serial PRIMARY KEY,
  clinic_id      int NOT NULL REFERENCES clinics(id) DEFAULT 1,
  question       text NOT NULL CHECK (length(question) BETWEEN 3 AND 300),
  normalized     text NOT NULL,
  times_asked    int  NOT NULL DEFAULT 1 CHECK (times_asked >= 1),
  first_asked_at timestamptz NOT NULL DEFAULT now(),
  last_asked_at  timestamptz NOT NULL DEFAULT now(),
  status         text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'answered', 'dismissed')),
  answer         text,
  resolved_at    timestamptz
);
-- one open row per distinct question
CREATE UNIQUE INDEX unanswered_one_open_per_question
  ON unanswered_questions (clinic_id, normalized) WHERE status = 'open';

-- Logs (or re-counts) a question. Anything that looks like a phone number is masked, because
-- callers sometimes read their number out in the middle of a question.
CREATE FUNCTION log_unanswered_question(p_question text) RETURNS unanswered_questions AS $$
DECLARE
  v_q   text;
  v_n   text;
  v_row unanswered_questions;
BEGIN
  v_q := regexp_replace(coalesce(p_question, ''), '[0-9][0-9 ()+-]{5,}[0-9]', '[number]', 'g');
  v_q := trim(regexp_replace(v_q, '\s+', ' ', 'g'));
  IF length(v_q) < 3 THEN
    RAISE EXCEPTION 'invalid_question: the question is empty or too short';
  END IF;
  v_q := left(v_q, 300);
  v_n := lower(trim(regexp_replace(regexp_replace(v_q, '[[:punct:]]', ' ', 'g'), '\s+', ' ', 'g')));

  INSERT INTO unanswered_questions (question, normalized) VALUES (v_q, v_n)
  ON CONFLICT (clinic_id, normalized) WHERE status = 'open'
  DO UPDATE SET times_asked = unanswered_questions.times_asked + 1, last_asked_at = now()
  RETURNING * INTO v_row;
  RETURN v_row;
END;
$$ LANGUAGE plpgsql;
