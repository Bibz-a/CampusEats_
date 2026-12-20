import logging
import os
import secrets
import threading
import time
from datetime import timedelta
from urllib.parse import urlsplit
from decimal import Decimal
from logging.handlers import RotatingFileHandler

from flask import Flask, abort, flash, redirect, render_template, request, send_from_directory, session, url_for
from flask_login import current_user
from flask_socketio import join_room
from flask_wtf.csrf import CSRFError
from werkzeug.exceptions import HTTPException

from config import Config, FRONTEND_DIR, ROOT_DIR

from .extensions import csrf, db, login_manager, socketio
from .models import IMAGE_NAME
from .timeutil import now


WEAK_KEYS = {"replace-with-a-long-random-string", "dev-only-change-me", "change-me", "secret", "changeme"}

# Scripts only from this site and the two pinned CDNs; no inline script.
CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self' https://cdn.jsdelivr.net https://cdn.socket.io",
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://fonts.googleapis.com",
    "font-src 'self' https://fonts.gstatic.com",
    "img-src 'self' data:",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])


def create_app(config_class=Config):
    # Pages and static files live in frontend/; local data (database, uploads, keys) in instance/ at the repo root.
    app = Flask(__name__, template_folder=os.path.join(FRONTEND_DIR, "templates"),
                static_folder=os.path.join(FRONTEND_DIR, "static"), instance_path=os.path.join(ROOT_DIR, "instance"))
    app.config.from_object(config_class)
    if os.environ.get("TRUST_PROXY") == "1":
        # Behind a hosting proxy: trust its X-Forwarded-* headers for scheme and host.
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    os.makedirs(app.instance_path, exist_ok=True)
    _configure_logging(app)
    key = app.config.get("SECRET_KEY") or ""
    if not app.testing and (len(key) < 16 or key in WEAK_KEYS):
        app.config["SECRET_KEY"] = _local_secret_key(app)

    db.init_app(app)
    csrf.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Sign in to continue."
    login_manager.login_message_category = "info"
    socketio.init_app(app, cors_allowed_origins=os.environ.get("SOCKETIO_CORS", None) or None)

    from .models import User

    @login_manager.user_loader
    def load_user(user_id):
        user = db.session.get(User, int(user_id))
        return user if user and user.is_active else None

    _register_blueprints(app)

    @app.route("/media/food/<name>")
    def media_food(name):
        # Only names the upload code creates; send_from_directory also refuses paths outside the folder.
        if not (IMAGE_NAME.fullmatch(name) and name.startswith("u-")):
            abort(404)
        resp = send_from_directory(app.config["UPLOAD_DIR"], name, mimetype="image/jpeg", max_age=31536000)
        resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"  # names are never reused
        return resp
    _register_template_helpers(app)
    _register_error_handlers(app)
    _register_socket_handlers()

    @app.before_request
    def keep_session_alive():
        session.permanent = True  # PERMANENT_SESSION_LIFETIME applies (NFR-SEC-05)

    missed_check = {"at": None, "lock": threading.Lock()}

    @app.before_request
    def miss_late_orders():
        """Pending orders nobody accepted in time become Missed. Checked on page visits
        (the student and vendor pages poll every 10 seconds), at most once a minute."""
        if request.endpoint == "static":
            return
        stamp = time.monotonic()
        with missed_check["lock"]:
            last = missed_check["at"]
            if last is not None and stamp - last < app.config["MISSED_CHECK_SECONDS"]:
                return
            missed_check["at"] = stamp
        from .services.orders import miss_unaccepted_orders
        try:
            miss_unaccepted_orders(timedelta(minutes=app.config["MISSED_AFTER_MINUTES"]))
        except Exception:  # never let this check break the page itself
            db.session.rollback()
            app.logger.exception("Could not mark late orders as Missed")

    @app.after_request
    def security_headers(response):
        h = response.headers
        h.setdefault("Content-Security-Policy", CSP)
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("X-Frame-Options", "DENY")
        h.setdefault("Referrer-Policy", "same-origin")
        h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
        h.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        if app.config.get("SESSION_COOKIE_SECURE"):
            h.setdefault("Strict-Transport-Security", "max-age=31536000")
        if request.endpoint and request.endpoint not in ("static", "media_food") and current_user.is_authenticated:
            h.setdefault("Cache-Control", "no-store")  # signed-in pages are not kept in shared caches
        return response

    from . import cli
    cli.register(app)
    return app


def _local_secret_key(app):
    """No usable SECRET_KEY was given: keep a random one in the instance folder so sign-ins and open
    forms survive restarts. The folder is never committed or copied into the Docker image."""
    path = app.config.get("SECRET_KEY_FILE") or os.path.join(app.instance_path, "secret_key")
    try:
        with open(path, encoding="utf-8") as fh:
            stored = fh.read().strip()
        if len(stored) >= 32:
            return stored
    except FileNotFoundError:
        pass
    new = secrets.token_hex(32)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(new)
        app.logger.warning("SECRET_KEY is not set; created one in %s. Set SECRET_KEY in production.", path)
    except OSError:
        app.logger.warning("SECRET_KEY is not set and %s is not writable; sessions end on restart.", path)
    return new


def _register_blueprints(app):
    from .admin.routes import bp as admin_bp
    from .auth.routes import bp as auth_bp
    from .complaints.routes import bp as complaints_bp
    from .delivery.routes import bp as delivery_bp
    from .marketplace.routes import bp as marketplace_bp
    from .ordering.routes import bp as ordering_bp
    from .reviews.routes import bp as reviews_bp
    from .vendor.routes import bp as vendor_bp

    for bp in (auth_bp, marketplace_bp, ordering_bp, vendor_bp, delivery_bp,
               complaints_bp, admin_bp, reviews_bp):
        app.register_blueprint(bp)


def _configure_logging(app):
    """NFR-MNT-03: errors logged with time, route and message. Form data is never logged."""
    os.makedirs(app.config["LOG_DIR"], exist_ok=True)
    handler = RotatingFileHandler(os.path.join(app.config["LOG_DIR"], "app.log"),
                                  maxBytes=1_000_000, backupCount=5, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    handler.setLevel(logging.INFO)
    app.logger.addHandler(handler)
    app.logger.setLevel(logging.INFO)


def _register_error_handlers(app):
    @app.errorhandler(CSRFError)
    def csrf_error(e):
        flash("Your form expired. Please try again.", "danger")
        back = urlsplit(request.referrer or "")
        if back.netloc == request.host and back.path.startswith("/"):
            return redirect(back.path + ("?" + back.query if back.query else ""))
        return redirect(url_for("auth.landing"))

    @app.errorhandler(413)
    def too_large(e):
        flash("That file is too big. Upload a photo under 8 MB.", "danger")
        back = urlsplit(request.referrer or "")
        if back.netloc == request.host and back.path.startswith("/"):
            return redirect(back.path)
        return redirect(url_for("auth.landing"))

    @app.errorhandler(403)
    def forbidden(e):
        return render_template("errors/error.html", code=403, title="Not allowed",
                               message="This page belongs to a different kind of account."), 403

    @app.errorhandler(404)
    def not_found(e):
        return render_template("errors/error.html", code=404, title="Page not found",
                               message="That page does not exist or was moved."), 404

    @app.errorhandler(Exception)
    def server_error(e):
        if isinstance(e, HTTPException):
            return e
        db.session.rollback()
        app.logger.error("route=%s method=%s error=%s: %s", request.path, request.method,
                         type(e).__name__, e, exc_info=e)
        return render_template("errors/error.html", code=500, title="Something went wrong",
                               message="The error was logged. Please try again."), 500


def _register_template_helpers(app):
    from .models import FINAL_STATUSES

    @app.template_filter("pkr")
    def pkr(value):
        value = Decimal(value or 0)
        if value == value.to_integral():
            return f"Rs {int(value):,}"
        return f"Rs {value:,.2f}"

    @app.template_filter("hm")
    def hm(value):
        return value.strftime("%H:%M") if value else ""

    @app.template_filter("dt")
    def dt(value):
        if not value:
            return ""
        today = now().date()
        if value.date() == today:
            return value.strftime("Today %H:%M")
        return value.strftime("%d %b %Y, %H:%M")

    @app.template_filter("status_class")
    def status_class(status):
        return "status-" + (status or "").lower().replace(" ", "-")

    @app.context_processor
    def inject():
        cart = session.get("cart") or {}
        count = sum(int(i.get("qty", 0)) for i in cart.get("items", []))
        return {"cart_count": count, "FINAL_STATUSES": FINAL_STATUSES}


def _register_socket_handlers():
    from .services.notify import outlet_room, user_room

    @socketio.on("connect")
    def on_connect(auth=None):
        if not current_user.is_authenticated:
            return False
        join_room(user_room(current_user.user_id))
        if current_user.role == "vendor" and current_user.outlet_id:
            join_room(outlet_room(current_user.outlet_id))
        return True
