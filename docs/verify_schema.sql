-- Read-only inspection of the local TicketIQ schema.
SELECT table_name, column_name, column_type, is_nullable, column_key
FROM information_schema.columns
WHERE table_schema = 'ticketiq_db'
ORDER BY table_name, ordinal_position;

SELECT table_name, column_name, referenced_table_name, referenced_column_name
FROM information_schema.key_column_usage
WHERE table_schema = 'ticketiq_db' AND referenced_table_name IS NOT NULL
ORDER BY table_name, column_name;

SELECT department_id, department_name
FROM ticketiq_db.departments
ORDER BY department_id;
