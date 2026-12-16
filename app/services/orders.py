"""Order service: business rules (Section 6.1) and the order state machine (Section 7.7.1).

Every route that changes an order goes through this module so the vendor,
rider and student pages share the same checks."""
import secrets
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..models import (ACCEPTED, ARRIVED, CANCELLED, COMPLETED, DELIVERED, FAILED_DELIVERY,
                      MISSED, OUT_FOR_DELIVERY, PENDING, PICKED_UP, PREPARING, READY, REJECTED,
                      RIDER_ACTIVE_STATUSES, CreditBalance, Delivery, MenuItem, Order, OrderItem,
                      OrderStatusHistory, Outlet, User)
from ..timeutil import now
from ..validation import Form
from . import notify

MAX_QTY = 20
MAX_ACTIVE_DELIVERIES = 5          # BR-08
SCHEDULE_MIN_LEAD = timedelta(minutes=30)  # BR-03
FAILURE_REASONS = {
    "no_answer": "Student not answering",
    "location_unclear": "Location unclear",
    "other": "Other",
}

# (from, to) -> role allowed to make the change. Anything else is refused.
TRANSITIONS = {
    (PENDING, CANCELLED): "student",
    (PENDING, REJECTED): "vendor",
    (PENDING, ACCEPTED): "vendor",
    (ACCEPTED, PREPARING): "vendor",
    (PREPARING, READY): "vendor",
    (READY, COMPLETED): "vendor",
    (READY, PICKED_UP): "rider",
    (PICKED_UP, OUT_FOR_DELIVERY): "rider",
    (OUT_FOR_DELIVERY, ARRIVED): "rider",
    # Figures 7 and 10: Out for Delivery and Arrived are optional, so the rider can hand over
    # or report a failure from any step of "Delivery in Progress".
    (PICKED_UP, DELIVERED): "rider",
    (OUT_FOR_DELIVERY, DELIVERED): "rider",
    (ARRIVED, DELIVERED): "rider",
    (PICKED_UP, FAILED_DELIVERY): "rider",
    (OUT_FOR_DELIVERY, FAILED_DELIVERY): "rider",
    (ARRIVED, FAILED_DELIVERY): "rider",
}


class OrderError(Exception):
    pass


def money(value):
    return Decimal(value or 0).quantize(Decimal("0.01"))


def lock_order(order_id):
    """Reload an order with a row lock so two people cannot change it at once."""
    return db.session.get(Order, order_id, with_for_update=True, populate_existing=True)


def _new_reference():
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    while True:
        ref = "GK-" + "".join(secrets.choice(alphabet) for _ in range(6))
        if not db.session.query(Order.order_id).filter_by(reference=ref).first():
            return ref


def _record(order, status, user, note=None):
    order.updated_at = now()
    db.session.add(OrderStatusHistory(order=order, status=status, changed_by=user.user_id,
                                      note=note, changed_at=order.updated_at))


def _transition(order, new_status, user, note=None):
    allowed_role = TRANSITIONS.get((order.status, new_status))
    if allowed_role is None:
        raise OrderError(f"Order {order.reference} is {order.status} and cannot change to {new_status}.")
    if allowed_role != user.role:
        raise OrderError("You are not allowed to make this change.")
    order.status = new_status
    _record(order, new_status, user, note)


def _credit_row(student_id, outlet_id, create=False):
    row = db.session.get(CreditBalance, (student_id, outlet_id), with_for_update=True)
    if row is None and create:
        row = CreditBalance(student_id=student_id, outlet_id=outlet_id, balance=Decimal("0"))
        db.session.add(row)
    return row


def credit_balance(student_id, outlet_id):
    row = db.session.get(CreditBalance, (student_id, outlet_id))
    return money(row.balance) if row else Decimal("0.00")


def _return_credit(order, amount):
    if amount > 0:
        row = _credit_row(order.student_id, order.outlet_id, create=True)
        row.balance = money(row.balance) + amount


# --- Cart -----------------------------------------------------------------

def cart_lines(cart):
    """Turn the session cart into (menu_item, qty, instruction) rows, keeping only real items."""
    lines = []
    for entry in (cart or {}).get("items", []):
        item = db.session.get(MenuItem, entry.get("item_id"))
        if item is None or item.is_removed:
            continue
        lines.append((item, int(entry.get("qty", 1)), entry.get("instruction") or ""))
    return lines


def cart_outlet(cart):
    outlet_id = (cart or {}).get("outlet_id")
    return db.session.get(Outlet, outlet_id) if outlet_id else None


# --- Placing an order (UC-03) ----------------------------------------------

def schedule_window(outlet):
    """The (earliest, latest) times a scheduled order can be set for today, or None if no slot is left."""
    current = now()
    earliest = current + SCHEDULE_MIN_LEAD
    if earliest.date() != current.date():
        return None
    if outlet.closes_at <= outlet.opens_at:  # open past midnight or all day: until end of today
        latest = datetime.combine(current.date(), datetime.max.time()).replace(microsecond=0, second=0)
    else:
        latest = datetime.combine(current.date(), outlet.closes_at)
    if not outlet.is_within_hours(earliest.time()):
        opening = datetime.combine(current.date(), outlet.opens_at)
        if opening < earliest:
            return None
        earliest = opening
    if earliest > latest:
        return None
    return earliest, latest


def validate_schedule(outlet, when, at_text, form):
    """BR-03: at least 30 minutes ahead, same day, not after closing time, within hours."""
    if when == "now":
        return None
    at = form.time_of_day("scheduled_time", "Scheduled time")
    if at is None or "scheduled_time" in form.errors:
        return None
    current = now()
    scheduled = datetime.combine(current.date(), at)
    earliest = current + SCHEDULE_MIN_LEAD
    overnight = outlet.closes_at <= outlet.opens_at
    latest = None if overnight else datetime.combine(current.date(), outlet.closes_at)
    if scheduled < earliest:
        form.add_error("scheduled_time", f"Pick a time from {earliest:%H:%M} onwards (at least 30 minutes from now).")
    elif earliest.date() != current.date():
        form.add_error("scheduled_time", "Scheduled orders must be for later today.")
    elif latest is not None and scheduled > latest:
        form.add_error("scheduled_time", f"{outlet.name} closes at {outlet.closes_at:%H:%M}. Pick an earlier time.")
    elif not outlet.is_within_hours(at):
        form.add_error("scheduled_time", f"{outlet.name} is closed at that time.")
    return scheduled


def order_for_token(student, token):
    if not token:
        return None
    return Order.query.filter_by(checkout_token=token, student_id=student.user_id).first()


def place_order(student, cart, data, token):
    """Returns (order, form). order is None when the form has errors.
    If this token already produced an order, that order is returned unchanged."""
    form = Form(data)
    existing = order_for_token(student, token)
    if existing:
        return existing, form
    outlet = cart_outlet(cart)
    lines = cart_lines(cart)
    if outlet is None or not lines:
        form.add_error("_", "Your cart is empty.")
        return None, form

    # Lock the outlet row so its state cannot change mid-checkout.
    outlet = db.session.get(Outlet, outlet.outlet_id, with_for_update=True, populate_existing=True)
    if not outlet.accepts_orders:
        form.add_error("_", f"{outlet.name} is {outlet.state.lower()} and is not taking orders right now.")
    for item, qty, _ in lines:
        if item.outlet_id != outlet.outlet_id:
            form.add_error("_", "Your cart has items from more than one outlet. Empty it and start again.")
        elif not item.is_available:
            form.add_error("_", f"{item.name} is no longer available. Remove it from your cart to continue.")
        if not 1 <= qty <= MAX_QTY:
            form.add_error("_", f"Quantity for {item.name} must be between 1 and {MAX_QTY}.")

    fulfilment = form.choice("fulfilment", "Fulfilment method", ("pickup", "delivery"))
    drop_off = contact_phone = None
    if fulfilment == "delivery":
        drop_off = form.text("drop_off", "Drop-off location", 120)
        contact_phone = form.phone("contact_phone", "Contact phone")
    when = form.choice("when", "Order time", ("now", "later"))
    scheduled = validate_schedule(outlet, when, data.get("scheduled_time"), form) if when == "later" else None
    use_credit = form.checkbox("use_credit")

    if not form.ok:
        db.session.rollback()
        return None, form

    subtotal = sum((money(item.current_price) * qty for item, qty, _ in lines), Decimal("0.00"))
    charge = money(outlet.delivery_charge) if fulfilment == "delivery" else Decimal("0.00")
    seen = data.get("charge_seen")
    if fulfilment == "delivery" and seen not in (None, ""):
        try:
            changed = money(Decimal(seen)) != charge
        except (ArithmeticError, ValueError):
            changed = True
        if changed:
            db.session.rollback()
            form.add_error("_", f"{outlet.name} changed its delivery charge to Rs {charge:,.0f}. "
                                "Check the new total below and place the order again.")
            return None, form
    gross = subtotal + charge
    credit = Decimal("0.00")
    if use_credit:
        row = _credit_row(student.user_id, outlet.outlet_id)
        if row and money(row.balance) > 0:
            credit = min(money(row.balance), gross)
            row.balance = money(row.balance) - credit

    order = Order(
        reference=_new_reference(), student_id=student.user_id, outlet_id=outlet.outlet_id,
        fulfilment=fulfilment, drop_off=drop_off, contact_phone=contact_phone,
        scheduled_for=scheduled, status=PENDING, subtotal=subtotal, delivery_charge=charge,
        credit_applied=credit, total=gross - credit, placed_at=now(), updated_at=now(),
        checkout_token=token,
    )
    for item, qty, instruction in lines:
        order.items.append(OrderItem(item_id=item.item_id, item_name=item.name,
                                     unit_price=money(item.current_price), quantity=qty,
                                     instruction=(instruction or None)))
    db.session.add(order)
    _record(order, PENDING, student)
    try:
        db.session.commit()
    except IntegrityError:
        # A parallel submission with the same token won the race; return its order.
        db.session.rollback()
        existing = order_for_token(student, token)
        if existing:
            return existing, form
        raise
    notify.new_order(order)
    return order, form


# --- Student --------------------------------------------------------------

def cancel_order(order, student):
    """BR-04: only while Pending."""
    order = lock_order(order.order_id)
    if order.student_id != student.user_id:
        raise OrderError("This is not your order.")
    _transition(order, CANCELLED, student)
    _return_credit(order, money(order.credit_applied))
    db.session.commit()
    notify.order_status_changed(order)
    return order


# --- Orders nobody accepted --------------------------------------------------

def miss_unaccepted_orders(after=timedelta(hours=2)):
    """Mark Pending orders that the outlet hasn't accepted in time as Missed.

    The clock starts when the order is placed; a scheduled order also gets until its
    scheduled time. Each order is locked and checked again first, so a vendor who
    accepts at the last moment wins. Returns the orders that were changed."""
    current = now()
    due = (Order.query.filter(Order.status == PENDING, Order.placed_at <= current - after,
                              db.or_(Order.scheduled_for.is_(None), Order.scheduled_for <= current))
           .with_entities(Order.order_id).all())
    missed = []
    for (order_id,) in due:
        order = lock_order(order_id)
        if order is None or order.status != PENDING:
            db.session.rollback()
            continue
        minutes = int(after.total_seconds() // 60)
        order.status = MISSED
        order.updated_at = current
        db.session.add(OrderStatusHistory(order=order, status=MISSED, changed_by=None, changed_at=current,
                                          note=f"Not accepted by the outlet within {minutes // 60} h"
                                               if minutes % 60 == 0 else
                                               f"Not accepted by the outlet within {minutes} min"))
        _return_credit(order, money(order.credit_applied))
        db.session.commit()
        notify.order_status_changed(order)
        missed.append(order)
    return missed


# --- Vendor ---------------------------------------------------------------

def _vendor_order(order, vendor):
    order = lock_order(order.order_id)
    if order.outlet_id != vendor.outlet_id:
        raise OrderError("This order belongs to another outlet.")
    return order


def accept_order(order, vendor, prep_minutes):
    order = _vendor_order(order, vendor)
    if order.status == CANCELLED:
        raise OrderError("The student cancelled this order before it was accepted.")
    _transition(order, ACCEPTED, vendor, note=f"Ready in about {prep_minutes} min")
    order.prep_minutes = prep_minutes
    db.session.commit()
    notify.order_status_changed(order)
    return order


def reject_order(order, vendor, reason):
    order = _vendor_order(order, vendor)
    _transition(order, REJECTED, vendor, note=reason)
    order.reject_reason = reason
    _return_credit(order, money(order.credit_applied))
    db.session.commit()
    notify.order_status_changed(order)
    return order


def advance_kitchen(order, vendor, new_status):
    """Accepted -> Preparing -> Ready, and Ready -> Completed for pickup orders."""
    order = _vendor_order(order, vendor)
    if new_status not in (PREPARING, READY, COMPLETED):
        raise OrderError("Unknown status.")
    if new_status == COMPLETED and order.is_delivery:
        raise OrderError("Delivery orders are completed by the rider.")
    _transition(order, new_status, vendor)
    db.session.commit()
    notify.order_status_changed(order)
    return order


def available_riders(outlet_id):
    return (User.query.filter_by(role="rider", outlet_id=outlet_id, is_active=True, is_available=True)
            .order_by(User.name).all())


def rider_active_count(rider_id):
    return (Delivery.query.join(Order)
            .filter(Delivery.rider_id == rider_id, Delivery.response == "accepted",
                    Order.status.in_(RIDER_ACTIVE_STATUSES)).count())


def assign_rider(order, vendor, rider_id):
    """BR-07: a rider linked to the outlet whose status is Available."""
    order = _vendor_order(order, vendor)
    if not order.is_delivery:
        raise OrderError("Only delivery orders need a rider.")
    if order.status not in (ACCEPTED, PREPARING, READY):
        raise OrderError(f"A rider cannot be assigned while the order is {order.status}.")
    if order.current_delivery is not None:
        raise OrderError("This order already has a rider. Wait for the rider to respond.")
    rider = db.session.get(User, rider_id)
    if (rider is None or rider.role != "rider" or rider.outlet_id != vendor.outlet_id
            or not rider.is_active or not rider.is_available):
        raise OrderError("Choose a rider from your outlet who is marked Available.")
    delivery = Delivery(order=order, rider_id=rider.user_id, response="pending", assigned_at=now())
    db.session.add(delivery)
    order.updated_at = now()
    db.session.commit()
    notify.delivery_assigned(delivery)
    notify.order_status_changed(order)
    return delivery


def switch_to_pickup(order, vendor):
    """FR-VEN-16 / BR-07: no rider available, so the student collects the order."""
    order = _vendor_order(order, vendor)
    if not order.is_delivery:
        raise OrderError("This order is already a pickup order.")
    if order.status not in (ACCEPTED, PREPARING, READY):
        raise OrderError(f"The order cannot be switched while it is {order.status}.")
    if order.current_delivery is not None:
        raise OrderError("A rider is assigned to this order.")
    if available_riders(order.outlet_id):
        raise OrderError("A rider is available. Assign the order instead.")
    order.fulfilment = "pickup"
    order.switched_to_pickup = True
    order.delivery_charge = Decimal("0.00")
    credit = money(order.credit_applied)
    gross = money(order.subtotal)
    if credit > gross:
        _return_credit(order, credit - gross)
        credit = gross
    order.credit_applied = credit
    order.total = gross - credit
    _record(order, order.status, vendor, note="Switched to pickup: no rider available. Delivery charge removed.")
    db.session.commit()
    notify.order_status_changed(order)
    return order


# --- Rider ----------------------------------------------------------------

def _rider_delivery(delivery, rider):
    delivery = db.session.get(Delivery, delivery.delivery_id, with_for_update=True, populate_existing=True)
    if delivery is None or delivery.rider_id != rider.user_id:
        raise OrderError("This delivery is not assigned to you.")
    lock_order(delivery.order_id)
    return delivery


def respond_to_delivery(delivery, rider, accept):
    delivery = _rider_delivery(delivery, rider)
    order = delivery.order
    if delivery.response != "pending":
        raise OrderError("You have already responded to this delivery.")
    if order.is_final:
        raise OrderError(f"Order {order.reference} is {order.status}.")
    if accept and rider_active_count(rider.user_id) >= MAX_ACTIVE_DELIVERIES:
        raise OrderError(f"You already have {MAX_ACTIVE_DELIVERIES} active deliveries. Finish one first.")
    delivery.response = "accepted" if accept else "declined"
    delivery.responded_at = now()
    order.updated_at = now()
    db.session.commit()
    notify.order_status_changed(order)
    return delivery


def advance_delivery(delivery, rider, new_status):
    delivery = _rider_delivery(delivery, rider)
    order = delivery.order
    if delivery.response == "declined":
        raise OrderError("You declined this delivery.")
    # FR-DEL-06: a rider can pick up an assigned order without pressing Accept first;
    # picking it up counts as accepting it.
    if delivery.response != "accepted" and new_status != PICKED_UP:
        raise OrderError("Pick up the order first.")
    if new_status not in (PICKED_UP, OUT_FOR_DELIVERY, ARRIVED, DELIVERED):
        raise OrderError("Unknown status.")
    if new_status == PICKED_UP:
        if not order.is_delivery:
            raise OrderError("This order was switched to pickup.")
        if rider_active_count(rider.user_id) >= MAX_ACTIVE_DELIVERIES:
            raise OrderError(f"You already have {MAX_ACTIVE_DELIVERIES} active deliveries.")
    _transition(order, new_status, rider)
    if new_status == PICKED_UP:
        if delivery.response == "pending":
            delivery.response = "accepted"
            delivery.responded_at = now()
        delivery.picked_up_at = now()
    elif new_status == DELIVERED:
        delivery.delivered_at = now()
    db.session.commit()
    notify.order_status_changed(order)
    return order


def report_failure(delivery, rider, reason_key, note, steps_done):
    """BR-09: rider waited 10 minutes and called twice before reporting."""
    if not steps_done:
        raise OrderError("Wait at least 10 minutes and call the student twice before reporting.")
    if reason_key not in FAILURE_REASONS:
        raise OrderError("Choose a reason.")
    if reason_key == "other" and not note:
        raise OrderError("Describe what happened.")
    delivery = _rider_delivery(delivery, rider)
    order = delivery.order
    if delivery.response != "accepted":
        raise OrderError("Pick up the order first.")
    reason = FAILURE_REASONS[reason_key] + (f": {note}" if note else "")
    _transition(order, FAILED_DELIVERY, rider, note=reason[:200])
    delivery.failure_reason = reason[:200]
    db.session.commit()
    notify.order_status_changed(order)
    return order
