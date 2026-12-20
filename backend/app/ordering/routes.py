"""Ordering component: cart, checkout, placement, tracking, cancellation, history (F2)."""
import secrets
from datetime import timedelta
from decimal import Decimal

from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, session, url_for
from flask_login import current_user
from sqlalchemy import func

from ..extensions import db
from ..models import (ARRIVED, FINAL_STATUSES, MISSED, READY, Complaint, MenuItem, Order)
from ..security import role_required
from ..services import orders as svc
from ..services.orders import money
from ..timeutil import now
from ..validation import Form

bp = Blueprint("ordering", __name__)

MAX_INSTRUCTION = 200


def _cart():
    return session.get("cart") or {"outlet_id": None, "items": []}


def _save_cart(cart):
    if not cart.get("items"):
        cart = {"outlet_id": None, "items": []}
    session["cart"] = cart
    session.modified = True


def _clean_instruction(raw):
    form = Form({"instruction": raw})
    value = form.text("instruction", "Instruction", MAX_INSTRUCTION, required=False)
    return value or "", form.errors.get("instruction")


def _back(default="ordering.cart"):
    target = request.form.get("next") or ""
    if target.startswith("/") and not target.startswith("//"):
        return redirect(target)
    return redirect(url_for(default))


@bp.route("/cart")
@role_required("student")
def cart():
    cart = _cart()
    lines = svc.cart_lines(cart)
    outlet = svc.cart_outlet(cart)
    subtotal = sum((svc.money(i.current_price) * q for i, q, _ in lines), Decimal("0.00"))
    problems = []
    if outlet and not outlet.accepts_orders:
        problems.append(f"{outlet.name} is {outlet.state.lower()} right now, so you cannot check out.")
    for item, _, _ in lines:
        if not item.is_available:
            problems.append(f"{item.name} is now unavailable. Remove it to continue.")
    return render_template("ordering/cart.html", lines=lines, outlet=outlet, subtotal=subtotal,
                           problems=problems, max_qty=svc.MAX_QTY)


@bp.route("/cart/add", methods=["POST"])
@role_required("student")
def cart_add():
    item = db.session.get(MenuItem, request.form.get("item_id", type=int) or 0)
    qty = request.form.get("qty", type=int) or 0
    if item is None or item.is_removed or not item.outlet.is_active:
        abort(404)
    instruction, error = _clean_instruction(request.form.get("instruction"))
    if error:
        flash(error, "danger")
        return _back()
    if not 1 <= qty <= svc.MAX_QTY:
        flash(f"Quantity must be between 1 and {svc.MAX_QTY}.", "danger")
        return _back()
    # FR-MKT-05
    if not item.is_available:
        flash(f"{item.name} is unavailable.", "danger")
        return _back()
    if not item.outlet.accepts_orders:
        flash(f"{item.outlet.name} is {item.outlet.state.lower()} and is not taking orders.", "danger")
        return _back()

    cart = _cart()
    # FR-ORD-07 / BR-01: one outlet per cart.
    if cart["items"] and cart["outlet_id"] != item.outlet_id:
        if request.form.get("replace") != "1":
            current = svc.cart_outlet(cart)
            return render_template("ordering/switch_outlet.html", item=item, qty=qty,
                                   instruction=instruction, current=current,
                                   next=request.form.get("next", ""))
        cart = {"outlet_id": None, "items": []}

    cart["outlet_id"] = item.outlet_id
    for entry in cart["items"]:
        if entry["item_id"] == item.item_id:
            entry["qty"] = min(entry["qty"] + qty, svc.MAX_QTY)
            if instruction:
                entry["instruction"] = instruction
            break
    else:
        cart["items"].append({"item_id": item.item_id, "qty": qty, "instruction": instruction})
    _save_cart(cart)
    flash(f"Added {qty} × {item.name} to your cart.", "success")
    return _back()


@bp.route("/cart/update", methods=["POST"])
@role_required("student")
def cart_update():
    item_id = request.form.get("item_id", type=int)
    qty = request.form.get("qty", type=int) or 0
    instruction, error = _clean_instruction(request.form.get("instruction"))
    if error:
        flash(error, "danger")
        return redirect(url_for("ordering.cart"))
    if not 1 <= qty <= svc.MAX_QTY:
        flash(f"Quantity must be between 1 and {svc.MAX_QTY}.", "danger")
        return redirect(url_for("ordering.cart"))
    cart = _cart()
    for entry in cart["items"]:
        if entry["item_id"] == item_id:
            entry["qty"] = qty
            entry["instruction"] = instruction
            _save_cart(cart)
            flash("Cart updated.", "success")
            break
    else:
        flash("That item is not in your cart.", "danger")
    return redirect(url_for("ordering.cart"))


@bp.route("/cart/remove", methods=["POST"])
@role_required("student")
def cart_remove():
    item_id = request.form.get("item_id", type=int)
    cart = _cart()
    before = len(cart["items"])
    cart["items"] = [e for e in cart["items"] if e["item_id"] != item_id]
    _save_cart(cart)
    flash("Item removed." if len(cart["items"]) < before else "That item is not in your cart.",
          "success" if len(cart["items"]) < before else "danger")
    return redirect(url_for("ordering.cart"))


@bp.route("/cart/clear", methods=["POST"])
@role_required("student")
def cart_clear():
    _save_cart({"outlet_id": None, "items": []})
    flash("Cart emptied.", "success")
    return redirect(url_for("ordering.cart"))


@bp.route("/checkout", methods=["GET", "POST"])
@role_required("student")
def checkout():
    cart = _cart()
    lines = svc.cart_lines(cart)
    outlet = svc.cart_outlet(cart)

    if request.method == "POST":
        token = request.form.get("token") or ""
        done = svc.order_for_token(current_user, token)
        if done:
            return redirect(url_for("ordering.order_detail", ref=done.reference))
        if not token or token != session.get("checkout_token"):
            flash("This checkout page has expired. Check your cart and try again.", "danger")
            return redirect(url_for("ordering.cart"))
        order, form = svc.place_order(current_user, cart, request.form, token)
        if order:
            session.pop("checkout_token", None)
            _save_cart({"outlet_id": None, "items": []})
            flash(f"Order {order.reference} placed. Waiting for {order.outlet.name} to accept it.", "success")
            return redirect(url_for("ordering.order_detail", ref=order.reference))
        flash(form.errors.pop("_", None) or "Please fix the highlighted fields.", "danger")
        if not svc.cart_lines(cart):
            return redirect(url_for("ordering.cart"))
    else:
        if not lines or outlet is None:
            flash("Your cart is empty.", "info")
            return redirect(url_for("marketplace.index"))
        # Refund credit is used by default; the student can untick it to keep it for later.
        form = Form({"fulfilment": "delivery", "when": "now", "contact_phone": current_user.phone,
                     "use_credit": "on"})
        form.values.update(form.data)
        session["checkout_token"] = secrets.token_urlsafe(24)

    subtotal = sum((svc.money(i.current_price) * q for i, q, _ in lines), Decimal("0.00"))
    credit = svc.credit_balance(current_user.user_id, outlet.outlet_id) if outlet else Decimal("0")
    return render_template("ordering/checkout.html", form=form, lines=lines, outlet=outlet,
                           subtotal=subtotal, credit=credit, token=session.get("checkout_token"),
                           window=svc.schedule_window(outlet) if outlet else None)


def _own_order(ref):
    order = Order.query.filter_by(reference=ref).first()
    if order is None:
        abort(404)
    if order.student_id != current_user.user_id:
        abort(404)  # don't confirm that another student's order exists
    return order


@bp.route("/orders")
@role_required("student")
def my_orders():
    orders = (Order.query.filter_by(student_id=current_user.user_id)
              .order_by(Order.placed_at.desc()).all())
    active = [o for o in orders if o.status not in FINAL_STATUSES]
    past = [o for o in orders if o.status in FINAL_STATUSES]
    return render_template("ordering/orders.html", active=active, past=past)


@bp.route("/profile")
@role_required("student")
def profile():
    """The student's account: details, refund credit at every outlet, and a summary of orders."""
    from ..models import (COMPLETED, DELIVERED, FAILED_DELIVERY, CreditBalance, Outlet, Refund)
    uid = current_user.user_id
    balances = {row.outlet_id: row.balance for row in CreditBalance.query.filter_by(student_id=uid)}
    outlets = Outlet.query.order_by(Outlet.name).all()
    credits = [(o, money(balances.get(o.outlet_id))) for o in outlets
               if o.is_active or balances.get(o.outlet_id)]
    orders = Order.query.filter_by(student_id=uid).all()
    done = [o for o in orders if o.status in (DELIVERED, COMPLETED)]
    refunds = (Refund.query.join(Complaint).filter(Complaint.student_id == uid)
               .order_by(Refund.approved_at.desc()).all())
    summary = {
        "orders": len(orders),
        "active": sum(o.status not in FINAL_STATUSES for o in orders),
        "done": len(done),
        "cash_paid": sum((money(o.total) for o in done), money(0)),
        "credit_used": sum((money(o.credit_applied) for o in done), money(0)),
        "not_completed": sum(o.status in (FAILED_DELIVERY, MISSED) for o in orders),
        "complaints": Complaint.query.filter_by(student_id=uid).count(),
    }
    return render_template("ordering/profile.html", credits=credits, total_credit=sum((c for _, c in credits), money(0)),
                           summary=summary, refunds=refunds)


@bp.route("/orders/<ref>")
@role_required("student")
def order_detail(ref):
    order = _own_order(ref)
    from ..complaints.rules import complaint_allowed
    from ..reviews.rules import rating_allowed
    return render_template("ordering/order_detail.html", order=order,
                           can_complain=complaint_allowed(order)[0],
                           can_rate=rating_allowed(order, current_user)[0])


@bp.route("/orders/<ref>/cancel", methods=["POST"])
@role_required("student")
def cancel(ref):
    order = _own_order(ref)
    try:
        svc.cancel_order(order, current_user)
        flash(f"Order {order.reference} cancelled.", "success")
    except svc.OrderError as e:
        db.session.rollback()
        flash(str(e), "danger")
    return redirect(url_for("ordering.order_detail", ref=ref))


@bp.route("/orders/live.json")
@role_required("student")
def live():
    """Polling endpoint: a stamp that changes whenever the student's orders or complaints change,
    plus on-screen alerts for Ready (pickup) and Arrived orders (FR-ORD-17)."""
    uid = current_user.user_id
    o_max, o_count = db.session.query(func.max(Order.updated_at), func.count(Order.order_id)) \
        .filter(Order.student_id == uid).one()
    c_max = db.session.query(func.max(Complaint.updated_at)).filter(Complaint.student_id == uid).scalar()
    alerts = []
    for o in (Order.query.filter(Order.student_id == uid, Order.status == MISSED,
                                 Order.updated_at >= now() - timedelta(hours=24)).all()):
        alerts.append({"key": f"{o.reference}-missed",
                       "message": f"{o.outlet.name} didn't accept order {o.reference} in time, so it was "
                                  "cancelled. You haven't been charged.",
                       "url": url_for("ordering.order_detail", ref=o.reference)})
    for o in Order.query.filter(Order.student_id == uid, Order.status.in_([READY, ARRIVED])).all():
        if o.status == READY and o.fulfilment == "pickup":
            alerts.append({"key": f"{o.reference}-ready",
                           "message": f"Order {o.reference} is ready to collect at {o.outlet.name}.",
                           "url": url_for("ordering.order_detail", ref=o.reference)})
        elif o.status == ARRIVED:
            alerts.append({"key": f"{o.reference}-arrived",
                           "message": f"Your rider has arrived with order {o.reference}.",
                           "url": url_for("ordering.order_detail", ref=o.reference)})
    return jsonify(stamp=f"{o_max}|{o_count}|{c_max}", alerts=alerts)


@bp.route("/orders/<ref>/status.json")
@role_required("student")
def status_json(ref):
    order = _own_order(ref)
    return jsonify(reference=order.reference, status=order.status,
                   history=[{"status": h.status, "at": h.changed_at.isoformat(), "note": h.note}
                            for h in order.history])
