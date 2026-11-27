-- Removes everything db/demo_data.sql added.
DELETE FROM callbacks    WHERE reason LIKE '[demo]%';
DELETE FROM calls        WHERE summary LIKE '[demo]%';
DELETE FROM appointments WHERE source = 'demo';
