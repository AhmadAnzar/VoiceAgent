-- OPTIONAL demo data so the dashboard has something to show (screenshots, the Loom).
-- All names and numbers are synthetic and clearly fake. Rows are tagged so they can be removed:
--   docker exec -i infra-postgres-1 psql -U clinic -d clinic < db/demo/demo_data_remove.sql
-- The Telegram alert triggers are switched off while this loads, so the clinic chat is not spammed.
BEGIN;
ALTER TABLE appointments DISABLE TRIGGER appointments_notify;
ALTER TABLE callbacks    DISABLE TRIGGER callbacks_notify;
ALTER TABLE calls        DISABLE TRIGGER calls_notify;

-- Appointments: today and the coming days (source = 'demo').
WITH day AS (SELECT (now() AT TIME ZONE 'Asia/Kolkata')::date AS d)
INSERT INTO appointments (clinic_id, doctor_id, patient_name, phone, starts_at, source)
SELECT 1, v.doctor_id, v.name, v.phone,
       ((day.d + v.day_offset) + v.at::time) AT TIME ZONE 'Asia/Kolkata', 'demo'
FROM day, (VALUES
  (1, 'Ananya Iyer',      '9000000101', 0, '09:20'),
  (1, 'Rohan Gowda',      '9000000102', 0, '10:00'),
  (2, 'Priya Nair',       '9000000103', 0, '11:30'),
  (1, 'Karthik Reddy',    '9000000104', 0, '16:40'),
  (2, 'Sneha Kulkarni',   '9000000105', 0, '17:00'),
  (1, 'Imran Sheikh',     '9000000106', 1, '09:40'),
  (2, 'Lakshmi Bhat',     '9000000107', 1, '10:30'),
  (1, 'Vikram Hegde',     '9000000108', 2, '12:20'),
  (2, 'Meena Joshi',      '9000000109', 3, '15:00'),
  (1, 'Arjun Pillai',     '9000000110', 4, '09:00')
) AS v(doctor_id, name, phone, day_offset, at);

-- A cancelled booking for the stats.
INSERT INTO appointments (clinic_id, doctor_id, patient_name, phone, starts_at, status, source)
SELECT 1, 1, 'Deepa Menon', '9000000111',
       ((now() AT TIME ZONE 'Asia/Kolkata')::date + 1 + time '14:00') AT TIME ZONE 'Asia/Kolkata', 'cancelled', 'demo';

-- Calls over the last six days. Summaries start with [demo] so they are obvious.
INSERT INTO calls (clinic_id, started_at, duration_s, outcome, summary, transcript, latency_ms_p50, latency_ms_p95)
VALUES
 (1, now() - interval '25 minutes', 74, 'booked',
  '[demo] Caller booked a general physician visit for tomorrow morning.',
  E'Receptionist: Hello, this is Sunrise Family Clinic. The call may be recorded. How can I help?\nCaller: I want to see Dr. Rao tomorrow morning.\nReceptionist: One moment. I have 9:40, 10:00 or 10:20.\nCaller: 9:40 please, for Imran Sheikh.\nReceptionist: Booked Dr. Meera Rao tomorrow at 9:40 AM for Imran Sheikh.', 960, 1210),
 (1, now() - interval '3 hours', 41, 'faq',
  '[demo] Caller asked the price of a root canal and was told 6,000 to 9,000 rupees.',
  E'Receptionist: Hello, this is Sunrise Family Clinic. How can I help?\nCaller: Do you do root canals and how much is it?\nReceptionist: Yes, Dr. Shetty does root canals. It costs between six and nine thousand rupees, usually over two visits.', 1010, 1330),
 (1, now() - interval '7 hours', 58, 'booked',
  '[demo] Caller booked a dental consultation for today afternoon.',
  E'Caller: Is the dentist free this afternoon?\nReceptionist: I have 5:00 PM with Dr. Shetty.\nCaller: Book it for Sneha Kulkarni.\nReceptionist: Done, today at 5:00 PM.', 930, 1180),
 (1, now() - interval '1 day 2 hours', 33, 'cancelled',
  '[demo] Caller cancelled tomorrow''s appointment.',
  E'Caller: I need to cancel my appointment.\nReceptionist: Which number was it booked with?\nCaller: 9000000111.\nReceptionist: Your appointment is cancelled.', 890, 1100),
 (1, now() - interval '1 day 5 hours', 29, 'callback',
  '[demo] Caller asked about test reports; a callback was requested.',
  E'Caller: Can someone explain my blood test reports?\nReceptionist: I can''t advise on that, but I can ask the clinic to call you back.\nCaller: Yes please.', 1040, 1290),
 (1, now() - interval '2 days 1 hour', 18, 'emergency',
  '[demo] Caller described chest pain and was told to call 112 immediately.',
  E'Caller: My father has severe chest pain.\nReceptionist: This sounds like an emergency. Please call one one two right now, or go to the nearest emergency room.', 780, 910),
 (1, now() - interval '2 days 6 hours', 47, 'faq',
  '[demo] Caller asked about opening hours and parking.',
  E'Caller: What time do you open on Saturday and is there parking?\nReceptionist: Saturday we are open nine to one, and there is free two-wheeler parking.', 940, 1240),
 (1, now() - interval '3 days 3 hours', 12, 'dropped',
  '[demo] Caller hung up before saying what they needed.',
  E'Receptionist: Hello, this is Sunrise Family Clinic. How can I help?', 1120, 1120),
 (1, now() - interval '4 days 4 hours', 66, 'booked',
  '[demo] Caller booked Dr. Rao for next week.',
  E'Caller: Dr. Rao on Monday morning please.\nReceptionist: I have 9:00 or 9:20.\nCaller: 9:00 for Arjun Pillai.\nReceptionist: Booked.', 990, 1260),
 (1, now() - interval '5 days 2 hours', 38, 'faq',
  '[demo] Caller asked whether insurance is accepted.',
  E'Caller: Do you take insurance?\nReceptionist: We do not work with insurers directly, but we give a bill you can submit for reimbursement.', 900, 1150);

-- Open callback requests.
INSERT INTO callbacks (clinic_id, name, phone, reason, status, created_at) VALUES
 (1, 'Kavya Rao',    '9000000121', '[demo] Wants to discuss test reports with the doctor', 'open', now() - interval '1 day 5 hours'),
 (1, 'Suresh Kamath','9000000122', '[demo] Asked about a procedure not listed in the documents', 'open', now() - interval '4 hours');

ALTER TABLE appointments ENABLE TRIGGER appointments_notify;
ALTER TABLE callbacks    ENABLE TRIGGER callbacks_notify;
ALTER TABLE calls        ENABLE TRIGGER calls_notify;
COMMIT;
