from datetime import timedelta

from ..models import COMPLAINABLE_STATUSES
from ..timeutil import now

COMPLAINT_WINDOW = timedelta(hours=24)  # BR-10


def complaint_allowed(order):
    """BR-10: one complaint per order, within 24 hours of Delivered, Completed or Failed Delivery."""
    if order.status not in COMPLAINABLE_STATUSES:
        return False, "You can report a problem once the order is delivered, completed or failed."
    if order.complaint is not None:
        return False, "You have already reported a problem with this order."
    final_at = order.final_at
    if final_at is None or now() - final_at > COMPLAINT_WINDOW:
        return False, "Problems must be reported within 24 hours of the order finishing."
    return True, None
