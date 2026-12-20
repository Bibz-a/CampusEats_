"""Auth component: registration, sign-in, sign-out (FR-ORD-01..03)."""
from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user

from ..extensions import db
from ..models import MenuItem, Outlet, User
from werkzeug.security import check_password_hash, generate_password_hash
from ..security import home_endpoint, safe_next
from ..services import throttle
from ..validation import Form

bp = Blueprint("auth", __name__)

_dummy_hash = None


def _burn_hash_time(password):
    """Check against a throwaway hash so unknown emails take as long as wrong passwords."""
    global _dummy_hash
    if _dummy_hash is None:
        _dummy_hash = generate_password_hash("not-a-real-password")
    check_password_hash(_dummy_hash, password)


def _start_session(user):
    session.clear()  # fresh session on every sign-in
    login_user(user)
    session.permanent = True


# Landing slider: photo, label, and the menu-item name it shows the price for.
SHOWCASE = [
    ("burgers.jpg", "Burgers", "Burger"),
    ("pizza.jpg", "Pizza", "Pizza"),
    ("fries.jpg", "Fries", "Fries"),
    ("biryani.jpg", "Biryani", "Biryani"),
    ("butterchicken.jpg", "Butter Chicken", "Butter Chicken"),
    ("seekhkebab.jpg", "Seekh Kebab", "Seekh Kebab"),
    ("muttonsalan.jpg", "Mutton Salan", "Mutton Salan"),
    ("chickenschezwan.jpg", "Schezwan Chicken", "Schezwan"),
    ("chickennoodlesoup.jpg", "Noodle Soup", "Noodle Soup"),
    ("icecream.jpg", "Ice Cream", "Ice Cream"),
]


def _showcase():
    """Each slide shows the cheapest live menu item matching it (specials included); dishes nobody sells
    are left out. The corner tag appears only when that item has a running special."""
    slides = []
    for image, label, match in SHOWCASE:
        items = (MenuItem.query.join(Outlet)
                 .filter(Outlet.is_active.is_(True), MenuItem.is_removed.is_(False),
                         MenuItem.is_available.is_(True), MenuItem.name.ilike(f"%{match}%"))
                 .order_by(MenuItem.item_id).all())
        if not items:
            continue
        item = min(items, key=lambda i: (i.current_price, i.item_id))
        slides.append({"image": image, "label": label, "item": item, "outlet": item.outlet,
                       "offer": f"{item.percent_off}% off" if item.special else None,
                       "many": len(items) > 1})
    return slides


@bp.route("/")
def landing():
    if current_user.is_authenticated:
        return redirect(url_for(home_endpoint(current_user)))
    return render_template("auth/landing.html", slides=_showcase())


@bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for(home_endpoint(current_user)))
    form = Form(request.form)
    if request.method == "POST":
        name = form.text("name", "Name", 100)
        email = form.email("email", domain=current_app.config["STUDENT_EMAIL_DOMAIN"])
        reg_no = form.reg_no("reg_no")
        phone = form.phone("phone")
        password = form.password("password")
        if password and request.form.get("password_confirm") != password:
            form.add_error("password_confirm", "Passwords do not match.")
        if "email" not in form.errors and User.query.filter_by(email=email).first():
            form.add_error("email", "An account with this email already exists.")
        if "reg_no" not in form.errors and User.query.filter_by(reg_no=reg_no).first():
            form.add_error("reg_no", "An account with this registration number already exists.")
        if form.ok:
            user = User(name=name, email=email, reg_no=reg_no, phone=phone, role="student")
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            _start_session(user)
            flash("Account created. Welcome!", "success")
            return redirect(url_for("marketplace.index"))
        flash("Please fix the highlighted fields.", "danger")
    return render_template("auth/register.html", form=form)


@bp.route("/signin", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for(home_endpoint(current_user)))
    form = Form(request.form)
    if request.method == "POST":
        email = form.raw("email").lower()
        password = request.form.get("password") or ""
        ip = request.remote_addr or ""
        wait = throttle.wait_seconds(email, ip) if email else 0
        user = User.query.filter_by(email=email).first() if email else None
        if wait:
            minutes = (wait + 59) // 60
            flash(f"Too many failed sign-ins. Try again in {minutes} minute{'s' if minutes != 1 else ''}.", "danger")
        elif not email or not password:
            if not email:
                form.add_error("email", "Email is required.")
            if not password:
                form.add_error("password", "Password is required.")
            flash("Enter your email and password.", "danger")
        elif user is None or not user.check_password(password):
            if user is None:
                _burn_hash_time(password)
            throttle.record_failure(email, ip)
            current_app.logger.warning("route=/signin failed sign-in ip=%s", ip)
            form.add_error("password", "Email or password is incorrect.")
            flash("Email or password is incorrect.", "danger")
        elif not user.is_active:
            flash("This account has been deactivated. Contact the administrator.", "danger")
        else:
            throttle.clear(email)
            _start_session(user)
            flash(f"Signed in as {user.name}.", "success")
            return redirect(safe_next(request.args.get("next"), url_for(home_endpoint(user))))
        form.values["email"] = email
    return render_template("auth/login.html", form=form)


@bp.route("/signout", methods=["POST"])
@login_required
def logout():
    logout_user()
    session.clear()
    flash("You have signed out.", "success")
    # "Sign in with another account" brings the person back to the page they were trying to open.
    nxt = safe_next(request.form.get("next"), "")
    return redirect(url_for("auth.login", next=nxt) if nxt else url_for("auth.login"))
