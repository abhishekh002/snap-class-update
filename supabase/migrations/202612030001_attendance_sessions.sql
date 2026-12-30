-- Keep old clients and historical rows working. NULL session IDs remain distinct.
BEGIN;
ALTER TABLE public.attendance_logs
    ADD COLUMN session_id uuid,
    ADD CONSTRAINT attendance_unique_session_student
        UNIQUE (subject_id, session_id, student_id);
COMMIT;
