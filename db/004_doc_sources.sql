-- Document sources the n8n "Google Docs Sync" workflow polls. A source is any URL that returns
-- plain text; for Google Docs the doc must be shared as "anyone with the link can view" and the
-- export URL is derived by add_google_doc(). Re-indexing happens only when the text changed:
-- each chunk's metadata carries the md5 of the text it came from (source_hash).

CREATE TABLE doc_sources (
  id         serial PRIMARY KEY,
  clinic_id  int NOT NULL REFERENCES clinics(id) DEFAULT 1,
  label      text,
  export_url text NOT NULL UNIQUE,
  enabled    boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- Usage: SELECT add_google_doc('https://docs.google.com/document/d/<id>/edit', 'Fees and hours');
CREATE FUNCTION add_google_doc(p_link text, p_label text DEFAULT NULL) RETURNS doc_sources AS $$
DECLARE
  v_id  text := substring(p_link from '/document/d/([A-Za-z0-9_-]+)');
  v_row doc_sources;
BEGIN
  IF v_id IS NULL THEN
    RAISE EXCEPTION 'invalid_link: expected a Google Docs link like https://docs.google.com/document/d/<id>/edit';
  END IF;
  INSERT INTO doc_sources (label, export_url)
  VALUES (p_label, 'https://docs.google.com/document/d/' || v_id || '/export?format=txt')
  RETURNING * INTO v_row;
  RETURN v_row;
END;
$$ LANGUAGE plpgsql;
