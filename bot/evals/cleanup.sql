-- Removes rows the eval scenarios create (speech recognition may change the capitalisation of the name). Run after an eval session:
--   docker exec -i infra-postgres-1 psql -U clinic -d clinic < bot/evals/cleanup.sql
DELETE FROM callbacks WHERE phone = '9876543210' OR lower(name) = 'eval patient';
DELETE FROM appointments WHERE lower(patient_name) = 'eval patient';
DELETE FROM patient_contacts WHERE phone = '9876543210';
