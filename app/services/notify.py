"""Notification component (Section 7.9): pushes SocketIO events (Section 3.4).

Pages also poll a JSON endpoint every 10 seconds, so a missed event only
delays an update; it never loses one."""
from flask import current_app

from ..extensions import socketio


def user_room(user_id):
    return f"user-{user_id}"


def outlet_room(outlet_id):
    return f"outlet-{outlet_id}"


def _emit(event, payload, room):
    try:
        socketio.emit(event, payload, to=room)
    except Exception:  # never let a push failure break the request
        current_app.logger.exception("SocketIO emit failed: event=%s", event)


def new_order(order):
    _emit("new_order", {"reference": order.reference}, outlet_room(order.outlet_id))


def order_status_changed(order):
    payload = {"reference": order.reference, "status": order.status}
    _emit("order_status_changed", payload, user_room(order.student_id))
    _emit("order_status_changed", payload, outlet_room(order.outlet_id))
    delivery = order.current_delivery
    if delivery:
        _emit("order_status_changed", payload, user_room(delivery.rider_id))


def delivery_assigned(delivery):
    _emit("delivery_assigned", {"reference": delivery.order.reference}, user_room(delivery.rider_id))


def complaint_updated(complaint):
    payload = {"complaint_id": complaint.complaint_id, "status": complaint.status}
    _emit("complaint_updated", payload, user_room(complaint.student_id))
    _emit("complaint_updated", payload, outlet_room(complaint.order.outlet_id))
