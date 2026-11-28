-- Removes rows the eval scenarios create. Run after an eval session:
--   docker exec -i infra-postgres-1 psql -U clinic -d clinic < bot/server/evals/cleanup.sql
DELETE FROM callbacks WHERE phone = '9876543210' OR name = 'Eval Patient';
DELETE FROM appointments WHERE patient_name = 'Eval Patient';
