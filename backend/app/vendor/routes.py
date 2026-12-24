"""Vendor component: menu and hours, order processing, rider assignment, daily summary (F3)."""
from datetime import datetime, timedelta
from decimal import Decimal

from flask import Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import func

from ..extensions import db
from ..models import (COMPLETED, DELIVERED, FINAL_STATUSES, MISSED, PENDING, PREPARING, READY,
                      Complaint, DeliveryStaff, MenuItem, Order)
from ..security import role_required, safe_next
from ..services import orders as svc
from ..services import photos
from ..timeutil import now
from ..validation import Form

bp = Blueprint("vendor", __name__, url_prefix="/vendor")


def _outlet():
    return current_user.outlet


def _order(ref):
    order = Order.query.filter_by(reference=ref).first()
    if order is None:
        abort(404)
    if order.outlet_id != current_user.outlet_id:
        abort(403)
    return order


def _item(item_id):
    item = db.session.get(MenuItem, item_id)
    if item is None or item.is_removed:
        abort(404)
    if item.outlet_id != current_user.outlet_id:
        abort(403)
    return item


def _run(action, success):
    try:
        action()
        flash(success, "success")
    except svc.OrderError as e:
        db.session.rollback()
        flash(str(e), "danger")
    return redirect(safe_next(request.form.get("next"), url_for("vendor.orders")))


# --- Orders (UC-11, UC-12) -------------------------------------------------

@bp.route("/")
@role_required("vendor")
def orders():
    outlet = _outlet()
    active = (Order.query.filter(Order.outlet_id == outlet.outlet_id, Order.status.notin_(FINAL_STATUSES))
              .order_by(Order.placed_at.desc()).all())
    since = now() - timedelta(hours=3)
    # Missed orders (not accepted in time) leave the board; they stay in History.
    recent = (Order.query.filter(Order.outlet_id == outlet.outlet_id, Order.status.in_(FINAL_STATUSES - {MISSED}),
                                 Order.updated_at >= since)
              .order_by(Order.updated_at.desc()).all())
    riders = svc.available_riders(outlet.outlet_id)
    all_riders = (DeliveryStaff.query.filter_by(outlet_id=outlet.outlet_id, is_active=True)
                  .order_by(DeliveryStaff.name).all())
    return render_template("vendor/orders.html", outlet=outlet, active=active, recent=recent,
                           riders=riders, all_riders=all_riders)


@bp.route("/orders/<ref>/accept", methods=["POST"])
@role_required("vendor")
def accept(ref):
    order = _order(ref)
    form = Form(request.form)
    minutes = form.integer("prep_minutes", "Preparation time", minimum=1, maximum=240)
    if not form.ok:
        flash(form.errors["prep_minutes"], "danger")
        return redirect(url_for("vendor.orders"))
    return _run(lambda: svc.accept_order(order, current_user, minutes),
                f"Order {ref} accepted. Ready in about {minutes} min.")


@bp.route("/orders/<ref>/reject", methods=["POST"])
@role_required("vendor")
def reject(ref):
    order = _order(ref)
    form = Form(request.form)
    reason = form.text("reason", "Reason", 200)
    if not form.ok:
        flash(form.errors["reason"], "danger")
        return redirect(url_for("vendor.orders"))
    return _run(lambda: svc.reject_order(order, current_user, reason), f"Order {ref} rejected.")


@bp.route("/orders/<ref>/status", methods=["POST"])
@role_required("vendor")
def set_status(ref):
    order = _order(ref)
    new_status = request.form.get("status")
    if new_status not in (PREPARING, READY, COMPLETED):
        abort(400)
    return _run(lambda: svc.advance_kitchen(order, current_user, new_status),
                f"Order {ref} marked {new_status}.")


@bp.route("/orders/<ref>/assign", methods=["POST"])
@role_required("vendor")
def assign(ref):
    order = _order(ref)
    rider_id = request.form.get("rider_id", type=int) or 0
    return _run(lambda: svc.assign_rider(order, current_user, rider_id),
                f"Order {ref} sent to the rider.")


@bp.route("/orders/<ref>/to-pickup", methods=["POST"])
@role_required("vendor")
def to_pickup(ref):
    order = _order(ref)
    return _run(lambda: svc.switch_to_pickup(order, current_user),
                f"Order {ref} switched to pickup. The student has been told.")


@bp.route("/live.json")
@role_required("vendor")
def live():
    oid = current_user.outlet_id
    o_max, o_count = db.session.query(func.max(Order.updated_at), func.count(Order.order_id)) \
        .filter(Order.outlet_id == oid).one()
    c_max = (db.session.query(func.max(Complaint.updated_at)).join(Order)
             .filter(Order.outlet_id == oid).scalar())
    pending = Order.query.filter_by(outlet_id=oid, status=PENDING).order_by(Order.placed_at).all()
    alerts = [{"key": f"new-{o.reference}", "message": f"New order {o.reference} from {o.student.name}.",
               "url": url_for("vendor.orders") + f"#order-{o.reference}"} for o in pending]
    return jsonify(stamp=f"{o_max}|{o_count}|{c_max}", alerts=alerts)


# --- History (FR-VEN-17) ----------------------------------------------------

@bp.route("/history")
@role_required("vendor")
def history():
    try:
        day = datetime.strptime(request.args.get("date", ""), "%Y-%m-%d").date()
    except ValueError:
        day = now().date()
    start = datetime.combine(day, datetime.min.time())
    orders = (Order.query.filter(Order.outlet_id == current_user.outlet_id,
                                 Order.placed_at >= start, Order.placed_at < start + timedelta(days=1))
              .order_by(Order.placed_at.desc()).all())
    fulfilled = [o for o in orders if o.status in (DELIVERED, COMPLETED)]
    sales = sum((Decimal(o.total) + Decimal(o.credit_applied) for o in fulfilled), Decimal("0"))
    return render_template("vendor/history.html", day=day, orders=orders,
                           fulfilled_count=len(fulfilled), sales=sales)


# --- Menu (UC-10) ------------------------------------------------------------

def _menu_form(data, item=None):
    form = Form(data)
    form.text("name", "Name", 80)
    form.text("description", "Description", 255, required=False)
    form.text("category", "Category", 40)
    form.money("price", "Price", exclusive_min=True, maximum=Decimal("99999.99"))
    form.checkbox("is_available")
    form.checkbox("is_sick_food")
    return form


def _apply_photo(item):
    """Save, replace or remove the item's photo from the submitted form.
    Returns (error message or None, old file to delete once the change is committed)."""
    upload = request.files.get("photo")
    if upload is not None and upload.filename:
        try:
            new = photos.save_upload(upload, item.item_id)
        except photos.PhotoError as e:
            return str(e), None
        old, item.image = item.image, new
        return None, old
    if request.form.get("remove_photo") and item.image:
        old, item.image = item.image, None
        return None, old
    return None, None


@bp.route("/menu", methods=["GET", "POST"])
@role_required("vendor")
def menu():
    form = Form({"is_available": "on"})
    form.values.update(is_available=True)
    if request.method == "POST":
        form = _menu_form(request.form)
        if form.ok:
            v = form.values
            item = MenuItem(outlet_id=current_user.outlet_id, name=v["name"],
                            description=v["description"], category=v["category"],
                            price=v["price"], is_available=v["is_available"],
                            is_sick_food=v["is_sick_food"])
            db.session.add(item)
            db.session.flush()  # the photo's file name uses the new item's id
            problem, _ = _apply_photo(item)
            db.session.commit()
            if problem:
                flash(f"{v['name']} added, but the photo wasn't saved: {problem}", "warning")
                return redirect(url_for("vendor.edit_item", item_id=item.item_id))
            flash(f"{v['name']} added to the menu.", "success")
            return redirect(url_for("vendor.menu"))
        flash("Please fix the highlighted fields.", "danger")
    items = (MenuItem.query.filter_by(outlet_id=current_user.outlet_id, is_removed=False)
             .order_by(MenuItem.category, MenuItem.name).all())
    categories = sorted({i.category for i in items})
    return render_template("vendor/menu.html", items=items, form=form, categories=categories)


@bp.route("/menu/<int:item_id>/edit", methods=["GET", "POST"])
@role_required("vendor")
def edit_item(item_id):
    item = _item(item_id)
    if request.method == "POST":
        form = _menu_form(request.form, item)
        if form.ok:
            v = form.values
            item.name, item.description, item.category = v["name"], v["description"], v["category"]
            item.price, item.is_available, item.is_sick_food = v["price"], v["is_available"], v["is_sick_food"]
            problem, old_photo = _apply_photo(item)
            db.session.commit()
            photos.delete_upload(old_photo)  # only after the database no longer points at it
            if problem:
                flash(f"Other changes saved, but the photo wasn't: {problem}", "warning")
                return redirect(url_for("vendor.edit_item", item_id=item.item_id))
            flash(f"{item.name} updated.", "success")
            return redirect(url_for("vendor.menu"))
        flash("Please fix the highlighted fields.", "danger")
    else:
        form = Form({})
        form.values.update(name=item.name, description=item.description or "", category=item.category,
                           price=item.price, is_available=item.is_available, is_sick_food=item.is_sick_food)
    categories = sorted({i.category for i in current_user.outlet.menu_items if not i.is_removed})
    return render_template("vendor/edit_item.html", item=item, form=form, categories=categories)


@bp.route("/menu/<int:item_id>/availability", methods=["POST"])
@role_required("vendor")
def toggle_item(item_id):
    item = _item(item_id)
    item.is_available = not item.is_available
    db.session.commit()
    flash(f"{item.name} is now {'Available' if item.is_available else 'Unavailable'}.", "success")
    return redirect(url_for("vendor.menu"))


@bp.route("/menu/<int:item_id>/remove", methods=["POST"])
@role_required("vendor")
def remove_item(item_id):
    item = _item(item_id)
    item.is_removed = True  # kept for past orders (FR-VEN-03)
    db.session.commit()
    flash(f"{item.name} removed from the menu.", "success")
    return redirect(url_for("vendor.menu"))


# --- Outlet hours and pause (FR-VEN-05, FR-VEN-06) ---------------------------

@bp.route("/outlet", methods=["GET", "POST"])
@role_required("vendor")
def outlet():
    outlet = _outlet()
    form = Form({})
    form.values.update(opens_at=outlet.opens_at.strftime("%H:%M"), closes_at=outlet.closes_at.strftime("%H:%M"))
    if request.method == "POST":
        form = Form(request.form)
        opens = form.time_of_day("opens_at", "Opening time")
        closes = form.time_of_day("closes_at", "Closing time")
        if form.ok:
            outlet.opens_at, outlet.closes_at = opens, closes
            db.session.commit()
            flash("Opening hours saved.", "success")
            return redirect(url_for("vendor.outlet"))
        flash("Please fix the highlighted fields.", "danger")
    return render_template("vendor/outlet.html", outlet=outlet, form=form)


MAX_DELIVERY_CHARGE = Decimal("500")


@bp.route("/outlet/charge", methods=["POST"])
@role_required("vendor")
def delivery_charge():
    outlet = _outlet()
    form = Form(request.form)
    charge = form.money("delivery_charge", "Delivery charge", maximum=MAX_DELIVERY_CHARGE)
    if form.ok:
        old = outlet.delivery_charge
        outlet.delivery_charge = charge
        db.session.commit()
        current_app.logger.info("route=%s outlet=%s delivery_charge %s -> %s by user=%s", request.path,
                                outlet.outlet_id, old, charge, current_user.user_id)
        flash(f"Delivery charge set to Rs {charge:,.0f}. Orders already placed keep the charge they had."
              if charge else "Delivery is now free. Orders already placed keep the charge they had.", "success")
        return redirect(url_for("vendor.outlet"))
    flash(form.errors.get("delivery_charge") or "Please fix the delivery charge.", "danger")
    return redirect(url_for("vendor.outlet"))


@bp.route("/outlet/pause", methods=["POST"])
@role_required("vendor")
def toggle_pause():
    outlet = _outlet()
    outlet.is_paused = not outlet.is_paused
    db.session.commit()
    flash("New orders paused." if outlet.is_paused else "Taking new orders again.", "success")
    return redirect(safe_next(request.form.get("next"), url_for("vendor.outlet")))
