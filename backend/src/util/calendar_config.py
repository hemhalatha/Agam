import os


def get_calendar_id() -> str:
    calendar_id = os.getenv("GOOGLE_CALENDAR_ID", "").strip()
    if not calendar_id:
        raise RuntimeError("Appointment scheduling requires GOOGLE_CALENDAR_ID to be configured.")
    return calendar_id
