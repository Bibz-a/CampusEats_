"""All times are stored as naive local campus time (Asia/Karachi by default),
so the app behaves the same on a laptop and inside a UTC container."""
import os
from datetime import datetime
from zoneinfo import ZoneInfo

APP_TZ = ZoneInfo(os.environ.get("APP_TIMEZONE", "Asia/Karachi"))

# Tests set this to a fixed datetime; it is never set in normal running.
frozen = None


def now() -> datetime:
    if frozen is not None:
        return frozen
    return datetime.now(APP_TZ).replace(tzinfo=None, microsecond=0)
