"""Backwards-compatible import path for attendance reading.

The implementation moved to bethy.attendance: the function performs
a credentialled login and then reads the attendance page, and the
module is named for that operation, not for the browser it drives
(N-08). Existing imports from bethy.browser keep working.
"""

from bethy.attendance import (
    DEFAULT_TIMEOUT_MS,
    RESULT_MAX_CHARS,
    AttendanceError,
    read_attendance,
)

__all__ = [
    "DEFAULT_TIMEOUT_MS",
    "RESULT_MAX_CHARS",
    "AttendanceError",
    "read_attendance",
]
