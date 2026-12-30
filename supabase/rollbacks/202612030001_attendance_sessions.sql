-- Stop new-client writes and export attendance_logs including session_id first.
-- This preserves rows but discards their session IDs. Restore the export to recover IDs.
BEGIN;
ALTER TABLE public.attendance_logs
    DROP CONSTRAINT attendance_unique_session_student,
    DROP COLUMN session_id;
COMMIT;
