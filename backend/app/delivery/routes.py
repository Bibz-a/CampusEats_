"""Delivery component: rider availability, assigned deliveries, status updates, failures (F4)."""
from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import func

from ..extensions import db
from ..models import (ARRIVED, DELIVERED, FAILED_DELIVERY, FINAL_STATUSES, OUT_FOR_DELIVERY,
                      PICKED_UP, Delivery, Order)
from ..security import role_required
from ..services import orders as svc
from ..validation import Form

bp = Blueprint("delivery", __name__, url_prefix="/rider")


def _delivery(delivery_id):
    delivery = db.session.get(Delivery, delivery_id)
    if delivery is None:
        abort(404)
    # NFR-PRIV-01: a rider sees only deliveries assigned to them.
    if delivery.rider_id != current_user.user_id:
        abort(403)
    return delivery


def _run(action, success):
    try:
        action()
        flash(success, "success")
    except svc.OrderError as e:
        db.session.rollback()
        flash(str(e), "danger")
    return redirect(url_for("delivery.dashboard"))


@bp.route("/")
@role_required("rider")
def dashboard():
    mine = (Delivery.query.join(Order)
            .filter(Delivery.rider_id == current_user.user_id, Delivery.response != "declined",
                    Order.status.notin_(FINAL_STATUSES))
            .order_by(Delivery.assigned_at.desc()).all())
    requests_ = [d for d in mine if d.response == "pending"]
    active = [d for d in mine if d.response == "accepted"]
    return render_template("delivery/dashboard.html", requests=requests_, active=active,
                           active_count=svc.rider_active_count(current_user.user_id),
                           max_active=svc.MAX_ACTIVE_DELIVERIES, reasons=svc.FAILURE_REASONS)


@bp.route("/availability", methods=["POST"])
@role_required("rider")
def availability():
    current_user.is_available = request.form.get("available") == "1"
    db.session.commit()
    flash("You are Available for deliveries." if current_user.is_available
          else "You are Unavailable. Your outlet will not assign you new deliveries.", "success")
    return redirect(url_for("delivery.dashboard"))


@bp.route("/deliveries/<int:delivery_id>/respond", methods=["POST"])
@role_required("rider")
def respond(delivery_id):
    delivery = _delivery(delivery_id)
    accept = request.form.get("decision") == "accept"
    ref = delivery.order.reference
    return _run(lambda: svc.respond_to_delivery(delivery, current_user, accept),
                f"Delivery {ref} accepted." if accept else f"Delivery {ref} declined and returned to the outlet.")


@bp.route("/deliveries/<int:delivery_id>/status", methods=["POST"])
@role_required("rider")
def set_status(delivery_id):
    delivery = _delivery(delivery_id)
    new_status = request.form.get("status")
    if new_status not in (PICKED_UP, OUT_FOR_DELIVERY, ARRIVED, DELIVERED):
        abort(400)
    ref = delivery.order.reference
    return _run(lambda: svc.advance_delivery(delivery, current_user, new_status),
                f"Order {ref} marked {new_status}.")


@bp.route("/deliveries/<int:delivery_id>/failed", methods=["POST"])
@role_required("rider")
def failed(delivery_id):
    delivery = _delivery(delivery_id)
    form = Form(request.form)
    note = form.text("note", "Note", 150, required=False)
    if not form.ok:
        flash(form.errors["note"], "danger")
        return redirect(url_for("delivery.dashboard"))
    ref = delivery.order.reference
    return _run(lambda: svc.report_failure(delivery, current_user, request.form.get("reason"), note,
                                           request.form.get("steps_done") == "on"),
                f"Order {ref} reported as a failed delivery. The student and outlet have been told.")


@bp.route("/history")
@role_required("rider")
def history():
    done = (Delivery.query.join(Order)
            .filter(Delivery.rider_id == current_user.user_id, Delivery.response == "accepted",
                    Order.status.in_([DELIVERED, FAILED_DELIVERY]))
            .order_by(Delivery.assigned_at.desc()).all())
    return render_template("delivery/history.html", deliveries=done)


@bp.route("/live.json")
@role_required("rider")
def live():
    uid = current_user.user_id
    d_max, d_count = (db.session.query(func.max(Order.updated_at), func.count(Delivery.delivery_id))
                      .join(Order).filter(Delivery.rider_id == uid).one())
    pending = (Delivery.query.join(Order)
               .filter(Delivery.rider_id == uid, Delivery.response == "pending",
                       Order.status.notin_(FINAL_STATUSES)).all())
    alerts = [{"key": f"assigned-{d.delivery_id}",
               "message": f"New delivery {d.order.reference} from {d.order.outlet.name}.",
               "url": url_for("delivery.dashboard")} for d in pending]
    return jsonify(stamp=f"{d_max}|{d_count}", alerts=alerts)
