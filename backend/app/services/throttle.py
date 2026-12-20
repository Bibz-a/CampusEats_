"""Sign-in throttling: slows password guessing against one account or from one address.

Kept in memory. The app runs one worker process (see docker/entrypoint.sh), so this is shared by
all requests; it resets when the app restarts.
"""
import threading
import time

MAX_FAILURES = 5
WINDOW = 15 * 60  # seconds

_lock = threading.Lock()
_failures = {}  # key -> list of failure timestamps


def _keys(email, ip):
    return ("email:" + (email or ""), "ip:" + (ip or ""))


def _recent(key, now):
    stamps = [t for t in _failures.get(key, []) if now - t < WINDOW]
    if stamps:
        _failures[key] = stamps
    else:
        _failures.pop(key, None)
    return stamps


def wait_seconds(email, ip):
    """Seconds until another attempt is allowed; 0 when not locked."""
    now = time.monotonic()
    with _lock:
        waits = []
        for key in _keys(email, ip):
            limit = MAX_FAILURES * (4 if key.startswith("ip:") else 1)  # shared campus NAT gets more room
            stamps = _recent(key, now)
            if len(stamps) >= limit:
                waits.append(WINDOW - (now - stamps[-limit]))
        return int(max(waits)) + 1 if waits else 0


def record_failure(email, ip):
    now = time.monotonic()
    with _lock:
        for key in _keys(email, ip):
            _failures.setdefault(key, []).append(now)


def clear(email):
    with _lock:
        _failures.pop("email:" + (email or ""), None)


def reset_all():
    with _lock:
        _failures.clear()
