from ..models import RATEABLE_STATUSES


def rating_allowed(order, user):
    """BR-14: only the student who placed a Delivered or Completed order, once."""
    if user.role != "student" or order.student_id != user.user_id:
        return False, "Only the student who placed the order can rate it."
    if order.status not in RATEABLE_STATUSES:
        return False, "You can rate an order once it is delivered or completed."
    if order.review is not None:
        return False, "You have already rated this order."
    return True, None
