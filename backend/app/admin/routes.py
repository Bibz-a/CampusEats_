"""Admin component: outlets, accounts, order list and dashboard (F7)."""
from datetime import datetime, timedelta
from decimal import Decimal

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import func

from ..extensions import db
from ..models import COMPLAINT_OPEN, COMPLAINT_REVIEW, ORDER_STATUSES, USER_CLASSES, Complaint, Order, Outlet, User
from ..security import role_required
from ..timeutil import now
from ..validation import Form

bp = Blueprint("admin", __name__, url_prefix="/admin")


@bp.route("/")
@role_required("admin")
def dashboard():
    start = datetime.combine(now().date(), datetime.min.time())
    counts = dict(db.session.query(Order.status, func.count(Order.order_id))
                  .filter(Order.placed_at >= start).group_by(Order.status).all())
    open_complaints = Complaint.query.filter(Complaint.status.in_([COMPLAINT_OPEN, COMPLAINT_REVIEW])).count()
    outlets = Outlet.query.filter_by(is_active=True).order_by(Outlet.name).all()
    return render_template("admin/dashboard.html", counts=counts, statuses=ORDER_STATUSES,
                           total_today=sum(counts.values()), open_complaints=open_complaints,
                           outlets=outlets, today=now().date().isoformat())


# --- Outlets (FR-ADM-01) -------------------------------------------------------

def _outlet_form(data, outlet=None):
    form = Form(data)
    name = form.text("name", "Name", 80)
    form.text("location", "Location", 120, required=False)
    form.time_of_day("opens_at", "Opening time")
    form.time_of_day("closes_at", "Closing time")
    if name and "name" not in form.errors:
        clash = Outlet.query.filter(func.lower(Outlet.name) == name.lower())
        if outlet is not None:
            clash = clash.filter(Outlet.outlet_id != outlet.outlet_id)
        if clash.first():
            form.add_error("name", "An outlet with this name already exists.")
    return form


@bp.route("/outlets", methods=["GET", "POST"])
@role_required("admin")
def outlets():
    form = Form({})
    if request.method == "POST":
        form = _outlet_form(request.form)
        if form.ok:
            v = form.values
            db.session.add(Outlet(name=v["name"], location=v["location"], opens_at=v["opens_at"],
                                  closes_at=v["closes_at"], delivery_charge=Decimal("0")))
            db.session.commit()
            flash(f"{v['name']} added. Create a vendor account for it next; the vendor sets the delivery charge.", "success")
            return redirect(url_for("admin.outlets"))
        flash("Please fix the highlighted fields.", "danger")
    all_outlets = Outlet.query.order_by(Outlet.name).all()
    return render_template("admin/outlets.html", outlets=all_outlets, form=form)


@bp.route("/outlets/<int:outlet_id>/edit", methods=["GET", "POST"])
@role_required("admin")
def edit_outlet(outlet_id):
    outlet = db.session.get(Outlet, outlet_id) or abort(404)
    if request.method == "POST":
        form = _outlet_form(request.form, outlet)
        if form.ok:
            v = form.values
            outlet.name, outlet.location = v["name"], v["location"]
            outlet.opens_at, outlet.closes_at = v["opens_at"], v["closes_at"]
            db.session.commit()
            flash(f"{outlet.name} saved.", "success")
            return redirect(url_for("admin.outlets"))
        flash("Please fix the highlighted fields.", "danger")
    else:
        form = Form({})
        form.values.update(name=outlet.name, location=outlet.location or "",
                           opens_at=outlet.opens_at.strftime("%H:%M"), closes_at=outlet.closes_at.strftime("%H:%M"))
    return render_template("admin/edit_outlet.html", outlet=outlet, form=form)


@bp.route("/outlets/<int:outlet_id>/active", methods=["POST"])
@role_required("admin")
def toggle_outlet(outlet_id):
    outlet = db.session.get(Outlet, outlet_id) or abort(404)
    outlet.is_active = not outlet.is_active
    db.session.commit()
    flash(f"{outlet.name} is now {'shown in' if outlet.is_active else 'hidden from'} the marketplace.", "success")
    return redirect(url_for("admin.outlets"))


# --- Accounts (FR-ADM-02..04) ---------------------------------------------------

@bp.route("/accounts", methods=["GET", "POST"])
@role_required("admin")
def accounts():
    outlets_ = Outlet.query.order_by(Outlet.name).all()
    form = Form({})
    if request.method == "POST":
        form = Form(request.form)
        role = form.choice("role", "Role", ("vendor", "rider"))
        name = form.text("name", "Name", 100)
        email = form.email("email")
        form.phone("phone")
        password = form.password("password")
        outlet_id = form.integer("outlet_id", "Outlet", minimum=1)
        if outlet_id and "outlet_id" not in form.errors and db.session.get(Outlet, outlet_id) is None:
            form.add_error("outlet_id", "Choose an outlet.")
        if email and "email" not in form.errors and User.query.filter_by(email=email).first():
            form.add_error("email", "An account with this email already exists.")
        if form.ok:
            user = USER_CLASSES[role](name=name, email=email, phone=form.values["phone"], outlet_id=outlet_id)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            flash(f"{user.role_label} account created for {name}.", "success")
            return redirect(url_for("admin.accounts"))
        flash("Please fix the highlighted fields.", "danger")
    role_filter = request.args.get("role")
    query = User.query
    if role_filter in ("student", "vendor", "rider", "admin"):
        query = query.filter_by(role=role_filter)
    users = query.order_by(User.role, User.name).all()
    return render_template("admin/accounts.html", users=users, outlets=outlets_, form=form,
                           role_filter=role_filter)


@bp.route("/accounts/<int:user_id>/active", methods=["POST"])
@role_required("admin")
def toggle_account(user_id):
    user = db.session.get(User, user_id) or abort(404)
    if user.user_id == current_user.user_id:
        flash("You cannot deactivate your own account.", "danger")
    else:
        user.is_active = not user.is_active
        if not user.is_active and user.role == "rider":
            user.is_available = False
        db.session.commit()
        flash(f"{user.name} {'reactivated' if user.is_active else 'deactivated'}.", "success")
    return redirect(url_for("admin.accounts", role=request.args.get("role") or None))


# --- Orders (FR-ADM-05) ---------------------------------------------------------

@bp.route("/orders")
@role_required("admin")
def orders():
    query = Order.query
    outlet_id = request.args.get("outlet", type=int)
    status = request.args.get("status")
    day_text = request.args.get("date", "")
    if outlet_id:
        query = query.filter(Order.outlet_id == outlet_id)
    if status in ORDER_STATUSES:
        query = query.filter(Order.status == status)
    try:
        day = datetime.strptime(day_text, "%Y-%m-%d").date()
        start = datetime.combine(day, datetime.min.time())
        query = query.filter(Order.placed_at >= start, Order.placed_at < start + timedelta(days=1))
    except ValueError:
        day_text = ""
    results = query.order_by(Order.placed_at.desc()).limit(300).all()
    return render_template("admin/orders.html", orders=results, outlets=Outlet.query.order_by(Outlet.name).all(),
                           statuses=ORDER_STATUSES, sel_outlet=outlet_id, sel_status=status, sel_date=day_text)


@bp.route("/orders/<ref>")
@role_required("admin")
def order_detail(ref):
    order = Order.query.filter_by(reference=ref).first() or abort(404)
    return render_template("admin/order_detail.html", order=order)
