-- Support for the nightly owner digest: a cancelled_at stamp. The digest function itself is in
-- 091_owner_digest.sql, which runs after every table it reads has been created.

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
