-- Synthetic demo data only. No real patients.
INSERT INTO clinics (name, greeting) VALUES
  ('Sunrise Family Clinic', 'Thank you for calling Sunrise Family Clinic.');

INSERT INTO doctors (clinic_id, name, specialty, slot_minutes) VALUES
  (1, 'Dr. Meera Rao',    'General Physician', 20),
  (1, 'Dr. Arjun Shetty', 'Dentist',           30);

-- Dr. Rao: Mon-Sat 9-13, Mon-Fri 16-19.  Dr. Shetty: Mon-Sat 10-14 and 15-18.
INSERT INTO schedules (doctor_id, weekday, start_time, end_time)
SELECT 1, w, '09:00'::time, '13:00'::time FROM generate_series(1, 6) w
UNION ALL SELECT 1, w, '16:00'::time, '19:00'::time FROM generate_series(1, 5) w
UNION ALL SELECT 2, w, '10:00'::time, '14:00'::time FROM generate_series(1, 6) w
UNION ALL SELECT 2, w, '15:00'::time, '18:00'::time FROM generate_series(1, 6) w;
