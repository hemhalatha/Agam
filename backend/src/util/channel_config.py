import os


def messaging_enabled() -> bool:
    return bool(
        os.getenv("TWILIO_ACCOUNT_SID", "").strip()
        and os.getenv("TWILIO_AUTH_TOKEN", "").strip()
    )


def calling_enabled() -> bool:
    return bool(os.getenv("RETELL_API_KEY", "").strip())
