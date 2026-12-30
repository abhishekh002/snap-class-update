"""Keep classroom captures and reviews local to one teacher, login and subject."""

from dataclasses import dataclass, field
from uuid import uuid4


@dataclass
class AttendanceScan:
    # A new widget key prevents edits or recordings from a previous scan reappearing.
    key: str = field(default_factory=lambda: uuid4().hex)
    rows: list[dict] = field(default_factory=list)
    previous: dict | None = None


@dataclass
class AttendanceSession:
    teacher_id: int | str
    subject_id: int | str
    session_id: str | None = None
    logged_at: str | None = None
    choosing: str | None = None
    photos: list = field(default_factory=list)
    photo_tab: str = "panoramic"
    scan: AttendanceScan | None = None

    def start_scan(self):
        self.scan = AttendanceScan()
        return self.scan

    def belongs_to_login(self, state):
        return (
            state.get("login_type") == "teacher"
            and (state.get("teacher_data") or {}).get("teacher_id") == self.teacher_id
        )

    def is_current(self, state, scan):
        # A dialog can rerun independently of the dashboard that opened it.
        return (
            state.get("attendance_session") is self
            and scan is not None and self.scan is scan
            and self.belongs_to_login(state)
        )


def attendance_for_subject(state, subject_id):
    teacher_id = state["teacher_data"]["teacher_id"]
    session = state.get("attendance_session")
    if session is None or (session.teacher_id, session.subject_id) != (teacher_id, subject_id):
        session = AttendanceSession(teacher_id, subject_id)
        state["attendance_session"] = session
    return session
