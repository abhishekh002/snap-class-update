"""Read and save roll calls with the same ordinary client as the teacher dashboard."""

from src.database.config import supabase


class AttendanceConflict(ValueError):
    """A different review saved a conflicting status."""


def _rows(subject_id, session_id=None):
    # PostgREST caps responses. A class or subject may span several pages.
    offset = 0
    while True:
        query = (supabase.table("attendance_logs")
                 .select("student_id,is_present" if session_id else "session_id,logged_at")
                 .eq("subject_id", subject_id))
        if session_id:
            query = query.eq("session_id", session_id)
        else:
            query = query.order("logged_at", desc=True)
        page = query.order("id").range(offset, offset + 499).execute().data
        if not page:
            return
        yield from page
        offset += len(page)
        if len(page) < 500:
            return


def saved_sessions(subject_id):
    """Newest first. A null ID is a legacy class and cannot safely be resumed."""
    sessions = {}
    for row in _rows(subject_id):
        if row["logged_at"]:
            sessions.setdefault(row["session_id"], row["logged_at"])
    return sessions


def session_statuses(subject_id, session_id):
    if subject_id is None or not session_id:
        raise ValueError("Choose a class session first.")
    return {str(row["student_id"]): row["is_present"] for row in _rows(subject_id, session_id)}


def save_attendance(logs, previous):
    """Insert missing students and only change statuses the teacher actually reviewed."""
    if not logs:
        raise ValueError("There are no attendance records to save.")
    subject, session = logs[0]["subject_id"], logs[0]["session_id"]
    by_student = {}
    for row in logs:
        if ((row["subject_id"], row["session_id"]) != (subject, session)
                or row["student_id"] is None or type(row["is_present"]) is not bool):
            raise ValueError("Invalid attendance row. Review the current class again.")
        key = str(row["student_id"])
        if key in by_student and by_student[key] != row:
            raise ValueError("Conflicting entries for the same student. Check the roster.")
        by_student[key] = row

    current = session_statuses(subject, session)
    new, changes = [], []
    conflict = "Attendance changed elsewhere. Reload the saved statuses and review again."
    for key, row in sorted(by_student.items()):
        if current.get(key) is row["is_present"]:
            continue  # Includes retries after an unconfirmed save.
        if (key in current) != (key in previous) or current.get(key) != previous.get(key):
            raise AttendanceConflict(conflict)
        if key in current:
            changes.append(row)
        else:
            new.append(row)

    if new:
        # Never overwrite a concurrent insert, even when both reviews started empty.
        supabase.table("attendance_logs").upsert(
            new, on_conflict="subject_id,session_id,student_id", ignore_duplicates=True
        ).execute()
    for row in changes:
        old = previous[str(row["student_id"])]
        query = (supabase.table("attendance_logs").update({"is_present": row["is_present"]})
                 .eq("subject_id", subject).eq("session_id", session)
                 .eq("student_id", row["student_id"]))
        if old is None:
            query.is_("is_present", "null").execute()
        else:
            query.eq("is_present", old).execute()

    if new or changes:
        confirmed = session_statuses(subject, session)
        if any(confirmed.get(k) is not r["is_present"] for k, r in by_student.items()):
            raise AttendanceConflict(conflict)
    return list(by_student.values())
