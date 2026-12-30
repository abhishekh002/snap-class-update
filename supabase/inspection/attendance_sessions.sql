-- Metadata only. Check the actual client role, not just the SQL editor owner.
SELECT column_name, data_type, udt_name, is_nullable, column_default, is_identity
FROM information_schema.columns
WHERE table_schema = 'public' AND table_name = 'attendance_logs'
ORDER BY ordinal_position;

SELECT indexname, indexdef
FROM pg_indexes WHERE schemaname = 'public' AND tablename = 'attendance_logs';

SELECT relrowsecurity, relforcerowsecurity
FROM pg_class WHERE oid = 'public.attendance_logs'::regclass;

SELECT policyname, permissive, roles, cmd, qual, with_check
FROM pg_policies WHERE schemaname = 'public' AND tablename = 'attendance_logs';

SELECT r.rolname, r.rolbypassrls, c.column_name,
       has_schema_privilege(r.oid, 'public', 'USAGE') AS schema_usage,
       has_column_privilege(r.oid, 'public.attendance_logs', c.column_name, 'SELECT') AS can_read,
       has_column_privilege(r.oid, 'public.attendance_logs', c.column_name, 'INSERT') AS can_insert,
       has_column_privilege(r.oid, 'public.attendance_logs', c.column_name, 'UPDATE') AS can_update,
       has_sequence_privilege(r.oid, pg_get_serial_sequence('public.attendance_logs', c.column_name),
                              'USAGE, UPDATE') AS can_use_sequence
FROM pg_roles r CROSS JOIN information_schema.columns c
WHERE r.rolname IN ('anon', 'authenticated') AND c.table_schema = 'public'
  AND c.table_name = 'attendance_logs'
ORDER BY r.rolname, c.ordinal_position;
