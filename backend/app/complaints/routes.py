"""Complaints component: complaints, vendor responses, decisions, refunds and credit (F6)."""
from decimal import Decimal

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from ..extensions import db
from ..models import (COMPLAINT_CATEGORIES, COMPLAINT_OPEN, COMPLAINT_REJECTED, COMPLAINT_RESOLVED,
                      COMPLAINT_REVIEW, Complaint, CreditBalance, Order, Refund)
from ..security import role_required
from ..services import notify
from ..timeutil import now
from ..validation import Form
from .rules import complaint_allowed

bp = Blueprint("complaints", __name__)

OPEN_STATES = (COMPLAINT_OPEN, COMPLAINT_REVIEW)


def _complaint(complaint_id):
    complaint = db.session.get(Complaint, complaint_id, with_for_update=True, populate_existing=True)
    if complaint is None:
        abort(404)
    return complaint


def _touch(complaint):
    complaint.updated_at = now()


# --- Student (UC-08) ---------------------------------------------------------

@bp.route("/orders/<ref>/report", methods=["GET", "POST"])
@role_required("student")
def report(ref):
    order = Order.query.filter_by(reference=ref).first()
    if order is None:
        abort(404)
    if order.student_id != current_user.user_id:
        abort(403)
    allowed, why = complaint_allowed(order)
    if not allowed:
        flash(why, "danger")
        return redirect(url_for("ordering.order_detail", ref=ref))
    form = Form(request.form)
    if request.method == "POST":
        category = form.choice("category", "Category", COMPLAINT_CATEGORIES)
        description = form.text("description", "Description", 2000)
        refund = form.money("requested_refund", "Refund amount", required=False,
                            maximum=order.amount_paid)
        if form.ok:
            complaint = Complaint(order_id=order.order_id, student_id=current_user.user_id,
                                  category=category, description=description,
                                  requested_refund=refund if refund else None,
                                  status=COMPLAINT_OPEN, submitted_at=now(), updated_at=now())
            db.session.add(complaint)
            db.session.commit()
            notify.complaint_updated(complaint)
            flash("Your complaint was sent. You can follow it under My complaints.", "success")
            return redirect(url_for("complaints.mine"))
        flash("Please fix the highlighted fields.", "danger")
    return render_template("complaints/report.html", order=order, form=form,
                           categories=COMPLAINT_CATEGORIES)


@bp.route("/complaints")
@role_required("student")
def mine():
    complaints = (Complaint.query.filter_by(student_id=current_user.user_id)
                  .order_by(Complaint.submitted_at.desc()).all())
    return render_template("complaints/mine.html", complaints=complaints)


# --- Vendor (FR-VEN-18, FR-VEN-19) ---------------------------------------------

def _vendor_complaint(complaint_id):
    complaint = _complaint(complaint_id)
    if complaint.order.outlet_id != current_user.outlet_id:
        abort(403)
    return complaint


@bp.route("/vendor/complaints")
@role_required("vendor")
def vendor_list():
    complaints = (Complaint.query.join(Order).filter(Order.outlet_id == current_user.outlet_id)
                  .order_by(Complaint.submitted_at.desc()).all())
    return render_template("complaints/vendor.html", complaints=complaints)


@bp.route("/vendor/complaints/<int:complaint_id>/respond", methods=["POST"])
@role_required("vendor")
def vendor_respond(complaint_id):
    complaint = _vendor_complaint(complaint_id)
    form = Form(request.form)
    response = form.text("vendor_response", "Response", 2000)
    if not form.ok:
        flash(form.errors["vendor_response"], "danger")
    elif complaint.status not in OPEN_STATES:
        flash("This complaint has already been decided.", "danger")
    else:
        complaint.vendor_response = response
        _touch(complaint)
        db.session.commit()
        flash("Response saved for the administrator.", "success")
    return redirect(url_for("complaints.vendor_list"))


@bp.route("/vendor/complaints/<int:complaint_id>/refund-paid", methods=["POST"])
@role_required("vendor")
def refund_paid(complaint_id):
    complaint = _vendor_complaint(complaint_id)
    refund = complaint.refund
    if refund is None or refund.method != "cash":
        flash("This complaint has no cash refund.", "danger")
    elif refund.is_paid:
        flash("This refund is already marked paid.", "info")
    else:
        refund.is_paid = True
        _touch(complaint)
        db.session.commit()
        notify.complaint_updated(complaint)
        flash(f"Cash refund for order {complaint.order.reference} marked paid.", "success")
    return redirect(url_for("complaints.vendor_list"))


# --- Administrator (UC-15) -----------------------------------------------------

@bp.route("/admin/complaints")
@role_required("admin")
def queue():
    open_ = (Complaint.query.filter(Complaint.status.in_(OPEN_STATES))
             .order_by(Complaint.submitted_at.asc()).all())
    decided = (Complaint.query.filter(Complaint.status.notin_(OPEN_STATES))
               .order_by(Complaint.decided_at.desc()).limit(50).all())
    return render_template("complaints/queue.html", open_complaints=open_, decided=decided)


@bp.route("/admin/complaints/<int:complaint_id>", methods=["GET", "POST"])
@role_required("admin")
def decide(complaint_id):
    complaint = _complaint(complaint_id)
    order = complaint.order
    form = Form(request.form)
    if request.method == "POST":
        action = request.form.get("action")
        if complaint.status not in OPEN_STATES:
            flash("This complaint has already been decided.", "danger")
            return redirect(url_for("complaints.decide", complaint_id=complaint_id))
        if action == "review":
            if complaint.status != COMPLAINT_OPEN:
                flash("The complaint is already under review.", "info")
            else:
                complaint.status = COMPLAINT_REVIEW
                _touch(complaint)
                db.session.commit()
                notify.complaint_updated(complaint)
                flash("Complaint moved to Under Review.", "success")
            return redirect(url_for("complaints.decide", complaint_id=complaint_id))

        if action not in ("resolve", "reject"):
            abort(400)
        response = form.text("admin_response", "Written response", 2000)
        refund_amount = method = None
        if action == "resolve" and form.checkbox("give_refund"):
            refund_amount = form.money("refund_amount", "Refund amount", exclusive_min=True,
                                       maximum=order.amount_paid)
            method = form.choice("refund_method", "Settlement method", ("cash", "credit"))
        if form.ok:
            complaint.admin_response = response
            complaint.status = COMPLAINT_RESOLVED if action == "resolve" else COMPLAINT_REJECTED
            complaint.decided_at = now()
            _touch(complaint)
            if refund_amount:
                db.session.add(Refund(complaint=complaint, amount=refund_amount, method=method,
                                      is_paid=False, approved_by=current_user.user_id, approved_at=now()))
                if method == "credit":
                    row = db.session.get(CreditBalance, (order.student_id, order.outlet_id),
                                         with_for_update=True)
                    if row is None:
                        row = CreditBalance(student_id=order.student_id, outlet_id=order.outlet_id,
                                            balance=Decimal("0"))
                        db.session.add(row)
                    row.balance = Decimal(row.balance) + refund_amount
            db.session.commit()
            notify.complaint_updated(complaint)
            flash(f"Complaint {complaint.status.lower()}.", "success")
            return redirect(url_for("complaints.queue"))
        flash("Please fix the highlighted fields.", "danger")
    return render_template("complaints/decide.html", complaint=complaint, order=order, form=form)
