"""Server-side input validation (NFR-SEC-04, Section 3.4).

Each helper returns (value, error). error is None when the value is valid."""
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation

TAG_RE = re.compile(r"<[^>]*>")
PHONE_RE = re.compile(r"^(\+92|0)3\d{9}$")
REG_NO_RE = re.compile(r"^\d{7}$")
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


class Form:
    """Collects cleaned values and per-field errors for one submission."""

    def __init__(self, data):
        self.data = data
        self.values = {}
        self.errors = {}

    def _store(self, name, value, error):
        self.values[name] = value
        if error:
            self.errors[name] = error
        return value

    def raw(self, name):
        return (self.data.get(name) or "").strip()

    def text(self, name, label, max_len, required=True):
        value = self.raw(name)
        if not value:
            return self._store(name, None, f"{label} is required." if required else None)
        if len(value) > max_len:
            return self._store(name, value, f"{label} must be {max_len} characters or fewer.")
        if TAG_RE.search(value):
            return self._store(name, value, f"{label} cannot contain HTML tags.")
        return self._store(name, value, None)

    def email(self, name, label="Email", domain=None):
        value = self.raw(name).lower()
        if not value:
            return self._store(name, value, f"{label} is required.")
        if len(value) > 120 or not EMAIL_RE.match(value):
            return self._store(name, value, "Enter a valid email address.")
        if domain and not value.endswith("@" + domain):
            return self._store(name, value, f"Use your @{domain} email address.")
        return self._store(name, value, None)

    def phone(self, name, label="Phone number"):
        value = self.raw(name).replace(" ", "").replace("-", "")
        if not value:
            return self._store(name, value, f"{label} is required.")
        if not PHONE_RE.match(value):
            return self._store(name, value, "Enter a mobile number like 03001234567.")
        return self._store(name, value, None)

    def reg_no(self, name):
        value = self.raw(name)
        if not value:
            return self._store(name, value, "Registration number is required.")
        if not REG_NO_RE.match(value):
            return self._store(name, value, "Registration number must be 7 digits, e.g. 2024260.")
        return self._store(name, value, None)

    def password(self, name, required=True):
        value = self.data.get(name) or ""
        if not value:
            return self._store(name, None, "Password is required." if required else None)
        if len(value) < 8:
            return self._store(name, None, "Password must be at least 8 characters.")
        if len(value) > 128:
            return self._store(name, None, "Password must be 128 characters or fewer.")
        return self._store(name, value, None)

    def money(self, name, label, minimum=Decimal("0"), exclusive_min=False, maximum=None, required=True):
        value = self.raw(name)
        if not value:
            return self._store(name, None, f"{label} is required." if required else None)
        try:
            amount = Decimal(value).quantize(Decimal("0.01"))
        except (InvalidOperation, ValueError):
            return self._store(name, value, f"{label} must be a number.")
        if not amount.is_finite():
            return self._store(name, value, f"{label} must be a number.")
        if exclusive_min and amount <= minimum:
            return self._store(name, value, f"{label} must be greater than {minimum}.")
        if amount < minimum:
            return self._store(name, value, f"{label} cannot be less than {minimum}.")
        if maximum is not None and amount > maximum:
            return self._store(name, value, f"{label} cannot be more than {maximum}.")
        return self._store(name, amount, None)

    def integer(self, name, label, minimum=None, maximum=None, required=True):
        value = self.raw(name)
        if not value:
            return self._store(name, None, f"{label} is required." if required else None)
        try:
            number = int(value)
        except ValueError:
            return self._store(name, value, f"{label} must be a whole number.")
        if minimum is not None and number < minimum:
            return self._store(name, value, f"{label} must be at least {minimum}.")
        if maximum is not None and number > maximum:
            return self._store(name, value, f"{label} must be at most {maximum}.")
        return self._store(name, number, None)

    def time_of_day(self, name, label):
        value = self.raw(name)
        if not value:
            return self._store(name, None, f"{label} is required.")
        try:
            return self._store(name, datetime.strptime(value[:5], "%H:%M").time(), None)
        except ValueError:
            return self._store(name, value, f"{label} must be a time like 18:30.")

    def date(self, name, label):
        value = self.raw(name)
        if not value:
            return self._store(name, None, f"{label} is required.")
        try:
            return self._store(name, datetime.strptime(value, "%Y-%m-%d").date(), None)
        except ValueError:
            return self._store(name, value, f"{label} must be a date.")

    def choice(self, name, label, options):
        value = self.raw(name)
        if value not in options:
            return self._store(name, value, f"Choose a valid {label.lower()}.")
        return self._store(name, value, None)

    def checkbox(self, name):
        return self._store(name, self.data.get(name) in ("on", "1", "true", "yes"), None)

    def add_error(self, name, message):
        self.errors[name] = message

    @property
    def ok(self):
        return not self.errors
