"""Role checks (Section 2.5, NFR-SEC-01, NFR-SEC-02)."""
from functools import wraps

from flask import abort
from flask_login import current_user, login_required


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if current_user.role not in roles:
                abort(403)
            if current_user.role in ("vendor", "rider") and current_user.outlet_id is None:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


def safe_next(value, fallback):
    """Only follow same-site relative paths, never another host."""
    value = value or ""
    # Browsers drop tabs/newlines and treat "\\" like "/", so "/\t/evil.com" would become "//evil.com".
    if any(ord(ch) < 33 or ch == "\x7f" for ch in value) or "\\" in value:
        return fallback
    if value.startswith("/") and not value.startswith("//"):
        return value
    return fallback


def home_endpoint(user):
    return {
        "student": "marketplace.index",
        "vendor": "vendor.orders",
        "rider": "delivery.dashboard",
        "admin": "admin.dashboard",
    }[user.role]
