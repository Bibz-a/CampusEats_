"""Reviews & Offers component: ratings, reviews, moderation and offers (F8)."""
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from ..extensions import db
from ..models import MenuItem, Offer, Order, Review
from ..security import role_required
from ..timeutil import now
from ..validation import Form
from .rules import rating_allowed

bp = Blueprint("reviews", __name__)


@bp.route("/orders/<ref>/rate", methods=["POST"])
@role_required("student")
def rate(ref):
    order = Order.query.filter_by(reference=ref).first() or abort(404)
    if order.student_id != current_user.user_id:
        abort(403)
    allowed, why = rating_allowed(order, current_user)
    if not allowed:
        flash(why, "danger")
        return redirect(url_for("ordering.order_detail", ref=ref))
    form = Form(request.form)
    rating = form.integer("rating", "Rating", minimum=1, maximum=5)
    comment = form.text("comment", "Review", 500, required=False)
    if not form.ok:
        flash(next(iter(form.errors.values())), "danger")
        return redirect(url_for("ordering.order_detail", ref=ref))
    db.session.add(Review(order_id=order.order_id, outlet_id=order.outlet_id, rating=rating,
                          comment=comment, created_at=now()))
    db.session.commit()
    flash("Thanks for rating your order.", "success")
    return redirect(url_for("ordering.order_detail", ref=ref))


@bp.route("/admin/reviews")
@role_required("admin")
def moderate():
    reviews = Review.query.order_by(Review.created_at.desc()).limit(200).all()
    return render_template("reviews/moderate.html", reviews=reviews)


@bp.route("/admin/reviews/<int:review_id>/hidden", methods=["POST"])
@role_required("admin")
def toggle_hidden(review_id):
    review = db.session.get(Review, review_id) or abort(404)
    review.is_hidden = not review.is_hidden
    db.session.commit()
    flash("Review hidden." if review.is_hidden else "Review shown again.", "success")
    return redirect(url_for("reviews.moderate"))


@bp.route("/vendor/offers", methods=["GET", "POST"])
@role_required("vendor")
def offers():
    form = Form({})
    form.values.update(starts_on=now().date().isoformat())
    items = (MenuItem.query.filter_by(outlet_id=current_user.outlet_id, is_removed=False)
             .order_by(MenuItem.name).all())
    if request.method == "POST":
        form = Form(request.form)
        title = form.text("title", "Title", 80)
        description = form.text("description", "Description", 255, required=False)
        item, special_price = None, None
        if form.raw("item_id"):
            form.choice("item_id", "Dish", {str(i.item_id) for i in items})
            if "item_id" not in form.errors:
                item = next(i for i in items if str(i.item_id) == form.raw("item_id"))
                special_price = form.money("special_price", "Special price", exclusive_min=True)
                if special_price is not None and "special_price" not in form.errors and special_price >= item.price:
                    form.add_error("special_price", f"Special price must be below the menu price ({item.price:.0f}).")
        elif form.raw("special_price"):
            form.add_error("item_id", "Choose the dish this special price is for.")
        starts = form.date("starts_on", "Start date")
        ends = form.date("ends_on", "End date")
        if starts and ends and "starts_on" not in form.errors and "ends_on" not in form.errors:
            if ends < starts:
                form.add_error("ends_on", "End date cannot be before the start date.")
            elif ends < now().date():
                form.add_error("ends_on", "End date has already passed.")
        if form.ok:
            db.session.add(Offer(outlet_id=current_user.outlet_id, title=title, description=description,
                                 starts_on=starts, ends_on=ends, item_id=item.item_id if item else None,
                                 special_price=special_price if item else None))
            db.session.commit()
            flash("Offer published.", "success")
            return redirect(url_for("reviews.offers"))
        flash("Please fix the highlighted fields.", "danger")
    all_offers = (Offer.query.filter_by(outlet_id=current_user.outlet_id)
                  .order_by(Offer.starts_on.desc()).all())
    return render_template("reviews/offers.html", offers=all_offers, form=form,
                           item_options=[(i.item_id, f"{i.name} · Rs {i.price:.0f}") for i in items])


@bp.route("/vendor/offers/<int:offer_id>/end", methods=["POST"])
@role_required("vendor")
def end_offer(offer_id):
    offer = db.session.get(Offer, offer_id) or abort(404)
    if offer.outlet_id != current_user.outlet_id:
        abort(403)
    offer.is_active = False
    db.session.commit()
    flash(f"Offer \"{offer.title}\" ended.", "success")
    return redirect(url_for("reviews.offers"))
