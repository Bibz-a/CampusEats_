"""Auth, access control, validation and logging: FR-ORD-01..03, NFR-SEC-*, NFR-PRIV-01, NFR-MNT-03."""
import os

from conftest import PASSWORD, add, latest_order, login, place
from app.extensions import db
from app.models import MenuItem, User

PUBLIC = {"/", "/signin", "/register", "/static/<path:filename>", "/media/food/<name>"}


def concrete(rule):
    return (rule.replace("<int:user_id>", "1").replace("<int:outlet_id>", "1").replace("<int:item_id>", "1")
            .replace("<int:delivery_id>", "1").replace("<int:complaint_id>", "1").replace("<int:review_id>", "1")
            .replace("<int:offer_id>", "1").replace("<ref>", "GK-AAAAAA"))


def test_register_sign_in_sign_out(client, app):
    r = client.post("/register", data={"name": "New Student", "email": "new@giki.edu.pk", "reg_no": "2024123",
                                        "phone": "03001234567", "password": "secret123", "password_confirm": "secret123"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/marketplace")
    user = User.query.filter_by(email="new@giki.edu.pk").one()
    assert user.role == "student" and user.reg_no == "2024123"
    client.post("/signout")
    assert client.get("/marketplace").status_code == 302
    r = client.post("/signin", data={"email": "new@giki.edu.pk", "password": "secret123"})
    assert r.headers["Location"].endswith("/marketplace")


def test_registration_validation(client, world):
    r = client.post("/register", data={"name": "", "email": "x@gmail.com", "reg_no": "12",
                                        "phone": "555", "password": "short", "password_confirm": "short"})
    page = r.get_data(as_text=True)
    for msg in ["Name is required.", "Use your @giki.edu.pk email address.", "must be 7 digits",
                "Enter a mobile number", "at least 8 characters"]:
        assert msg in page
    r = client.post("/register", data={"name": "Dup", "email": "s1@giki.edu.pk", "reg_no": "2024001",
                                        "phone": "03001234567", "password": "secret123", "password_confirm": "secret123"})
    page = r.get_data(as_text=True)
    assert "already exists" in page
    assert User.query.filter_by(role="student").count() == 2


def test_registration_offers_no_role_choice(client):
    page = client.get("/register").get_data(as_text=True)
    assert 'name="role"' not in page


def test_wrong_password_and_deactivated_account(client, world):
    student = world["users"]["student"]
    r = client.post("/signin", data={"email": student.email, "password": "wrong-pass"})
    assert "Email or password is incorrect." in r.get_data(as_text=True)
    student.is_active = False
    db.session.commit()
    r = client.post("/signin", data={"email": student.email, "password": PASSWORD})
    assert "deactivated" in r.get_data(as_text=True)
    assert client.get("/marketplace").status_code == 302


def test_each_role_lands_on_its_home(client, world):
    homes = {"student": "/marketplace", "vendor": "/vendor/", "rider": "/rider/", "admin": "/admin/"}
    for key, path in homes.items():
        r = login(client, world["users"][key])
        assert r.headers["Location"].endswith(path), key


def test_every_protected_url_requires_sign_in(client, app, world):
    """NFR-SEC-01."""
    for rule in app.url_map.iter_rules():
        if rule.rule in PUBLIC:
            continue
        url = concrete(rule.rule)
        method = "GET" if "GET" in rule.methods else "POST"
        r = client.open(url, method=method)
        assert r.status_code == 302 and "/signin" in r.headers["Location"], (url, r.status_code)


def test_roles_cannot_use_other_roles_pages(client, app, world):
    """NFR-SEC-02: other roles' URLs answer 403."""
    prefixes = {
        "student": ("/marketplace", "/outlets", "/sick-food", "/search", "/cart", "/checkout", "/orders", "/complaints", "/profile"),
        "vendor": ("/vendor",),
        "rider": ("/rider",),
        "admin": ("/admin",),
    }
    rules = [r for r in app.url_map.iter_rules() if r.rule not in PUBLIC and r.rule != "/signout"]
    for role in prefixes:
        login(client, world["users"][role])
        for rule in rules:
            owner = next(k for k, p in prefixes.items() if rule.rule.startswith(p))
            if owner == role:
                continue
            method = "GET" if "GET" in rule.methods else "POST"
            r = client.open(concrete(rule.rule), method=method)
            assert r.status_code == 403, (role, rule.rule, r.status_code)


def test_vendor_and_rider_limited_to_own_outlet(client, world):
    """NFR-SEC-02 / NFR-PRIV-01."""
    login(client, world["users"]["student"])
    add(client, world["items"]["burger"])
    place(client)
    order = latest_order()
    login(client, world["users"]["vendor_b"])
    assert order.reference not in client.get("/vendor/").get_data(as_text=True)
    assert client.post(f"/vendor/orders/{order.reference}/accept", data={"prep_minutes": 5}).status_code == 403
    assert client.get(f"/vendor/menu/{world['items']['burger'].item_id}/edit").status_code == 403

    login(client, world["users"]["vendor"])
    client.post(f"/vendor/orders/{order.reference}/accept", data={"prep_minutes": 5})
    client.post(f"/vendor/orders/{order.reference}/assign", data={"rider_id": world["users"]["rider"].user_id})
    delivery = order.deliveries[0]
    login(client, world["users"]["rider_b"])
    assert "03001112222" not in client.get("/rider/").get_data(as_text=True)
    assert client.post(f"/rider/deliveries/{delivery.delivery_id}/respond", data={"decision": "accept"}).status_code == 403

    login(client, world["users"]["student2"])
    assert client.get(f"/orders/{order.reference}").status_code == 404
    assert client.get(f"/orders/{order.reference}/status.json").status_code == 404


def test_passwords_are_salted_hashes(world):
    """NFR-SEC-03."""
    a, b = world["users"]["student"], world["users"]["student2"]
    assert a.password_hash != PASSWORD and PASSWORD not in a.password_hash
    assert a.password_hash != b.password_hash  # same password, different salt


def test_invalid_input_is_rejected(client, world):
    """NFR-SEC-04: negative price, quantity 0, empty drop-off, HTML in a review."""
    login(client, world["users"]["vendor"])
    count = MenuItem.query.count()
    r = client.post("/vendor/menu", data={"name": "Bad", "category": "X", "price": "-5"})
    assert "Price must be greater than 0" in r.get_data(as_text=True)
    r = client.post("/vendor/menu", data={"name": "<b>Bad</b>", "category": "X", "price": "5"})
    assert "cannot contain HTML tags" in r.get_data(as_text=True)
    assert MenuItem.query.count() == count

    login(client, world["users"]["student"])
    r = add(client, world["items"]["burger"], qty=0)
    assert "Your cart is empty" in client.get("/cart").get_data(as_text=True)
    add(client, world["items"]["burger"])
    r = place(client, drop_off="")
    assert "Drop-off location is required." in r.get_data(as_text=True)


def test_open_redirect_blocked(client, world):
    login(client, world["users"]["vendor"])
    r = client.post("/vendor/outlet/pause", data={"next": "https://evil.example/"})
    assert r.headers["Location"].startswith("/vendor/outlet")
    client.post("/signout")
    for bad in ["//evil.example", "/\\evil.example", "/%09/evil.example", "https://evil.example", "/\t/evil.example"]:
        client.post("/signout")
        r = client.post("/signin", query_string={"next": bad},
                        data={"email": world["users"]["student"].email, "password": PASSWORD})
        assert r.headers["Location"] in ("/marketplace", "/%09/evil.example"), bad
    client.post("/signout")
    r = client.post("/signin", query_string={"next": "/orders"},
                    data={"email": world["users"]["student"].email, "password": PASSWORD})
    assert r.headers["Location"] == "/orders"


def test_sign_in_locks_after_repeated_failures(client, world):
    student = world["users"]["student"]
    for _ in range(5):
        r = client.post("/signin", data={"email": student.email, "password": "wrong-password"})
        assert b"incorrect" in r.data
    r = client.post("/signin", data={"email": student.email, "password": PASSWORD})
    assert r.status_code == 200 and b"Too many failed sign-ins" in r.data
    assert client.get("/marketplace").status_code == 302  # still signed out
    other = world["users"]["vendor"]
    assert login(client, other).status_code == 302  # other accounts unaffected


def test_security_headers(client):
    r = client.get("/")
    csp = r.headers["Content-Security-Policy"]
    assert "script-src 'self'" in csp and "'unsafe-inline'" not in csp.split("script-src")[1].split(";")[0]
    assert "frame-ancestors 'none'" in csp
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert b"<script>" not in r.data and b"onclick=" not in r.data


def test_placeholder_secret_key_is_replaced(tmp_path):
    from app import create_app
    from config import Config

    class Weak(Config):
        SECRET_KEY = "replace-with-a-long-random-string"
        SECRET_KEY_FILE = str(tmp_path / "secret_key")
        SQLALCHEMY_DATABASE_URI = "sqlite://"
        LOG_DIR = str(tmp_path)

    app = create_app(Weak)
    assert app.config["SECRET_KEY"] != Weak.SECRET_KEY and len(app.config["SECRET_KEY"]) >= 32
    # The generated key is kept, so a restart doesn't sign everyone out or expire open forms.
    assert create_app(Weak).config["SECRET_KEY"] == app.config["SECRET_KEY"]


def test_session_lifetime_is_60_minutes(app):
    """NFR-SEC-05."""
    assert app.config["PERMANENT_SESSION_LIFETIME"].total_seconds() == 3600


def test_server_errors_are_logged_without_passwords(app, client, world):
    """NFR-MNT-03."""
    @app.route("/boom", methods=["POST"])
    def boom():
        raise RuntimeError("kaboom")

    r = client.post("/boom", data={"password": "topsecret99"})
    assert r.status_code == 500
    with open(os.path.join(app.config["LOG_DIR"], "app.log"), encoding="utf-8") as fh:
        log = fh.read()
    assert "route=/boom" in log and "kaboom" in log and "topsecret99" not in log


def test_landing_slider_shows_live_prices_outlets_and_offers(client, world):
    from datetime import timedelta

    from app import timeutil
    from app.models import Offer

    burger, fries = world["items"]["burger"], world["items"]["fries"]
    today = timeutil.now().date()
    db.session.add(Offer(outlet_id=burger.outlet_id, title="Whole outlet deal", starts_on=today,
                         ends_on=today + timedelta(days=3)))
    fries.is_removed = True
    db.session.commit()
    html = client.get("/").get_data(as_text=True)
    assert html.count('class="dish"') == 1  # only dishes someone sells appear
    assert "Rs 500" in html and burger.outlet.name in html
    assert "dish-tag" not in html  # outlet-wide offers don't put a discount on a dish
    db.session.add(Offer(outlet_id=burger.outlet_id, item_id=burger.item_id, special_price=400, title="Tonight",
                         starts_on=today, ends_on=today + timedelta(days=3)))
    db.session.commit()
    html = client.get("/").get_data(as_text=True)
    assert '<span class="dish-tag">20% off</span>' in html and "Rs 400" in html
    assert "/static/img/food/fries.jpg" not in html


def test_postgres_urls_use_the_installed_driver():
    from config import normalize_db_url

    assert normalize_db_url("postgres://u:p@h/d") == "postgresql+psycopg2://u:p@h/d"
    assert normalize_db_url("postgresql://u:p@h/d") == "postgresql+psycopg2://u:p@h/d"
    assert normalize_db_url("sqlite:///x.db") == "sqlite:///x.db"


def test_supabase_urls_always_use_ssl():
    from config import require_ssl_for_supabase

    pooler = "postgresql+psycopg2://postgres.abc:p@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres"
    assert require_ssl_for_supabase(pooler) == pooler + "?sslmode=require"
    assert require_ssl_for_supabase(pooler + "?x=1") == pooler + "?x=1&sslmode=require"
    assert require_ssl_for_supabase(pooler + "?sslmode=verify-full") == pooler + "?sslmode=verify-full"
    assert require_ssl_for_supabase("postgresql+psycopg2://u:p@localhost/d") == "postgresql+psycopg2://u:p@localhost/d"


def test_reset_demo_reloads_demo_data(app, world):
    from app.models import Offer, Outlet

    result = app.test_cli_runner().invoke(args=["reset-demo", "--yes"])
    assert result.exit_code == 0, result.output
    assert {o.name for o in Outlet.query.all()} == {"Raju Restaurant", "Ayaan Gardens", "Hot & Spicy", "GIKCafe"}
    specials = Offer.query.all()
    assert len(specials) == 4 and all(o.item_id and o.special_price < o.item.price for o in specials)
    student = User.query.filter_by(email="student@giki.edu.pk").one()
    assert student.role == "student" and student.check_password("demo1234")


def test_every_demo_dish_has_a_photo_and_sync_photos_fills_gaps(app, world):
    import os

    from app.cli import PHOTOS
    from app.models import MenuItem

    app.test_cli_runner().invoke(args=["reset-demo", "--yes"])
    items = MenuItem.query.all()
    assert items and all(i.has_photo for i in items)
    for name in PHOTOS.values():
        assert os.path.exists(os.path.join(app.static_folder, "img", "food", name)), name
    item = MenuItem.query.filter_by(name="Cappuccino").one()
    item.image = None
    db.session.commit()
    result = app.test_cli_runner().invoke(args=["sync-photos"])
    assert "1 menu item" in result.output
    assert db.session.get(MenuItem, item.item_id).image == "cappuccino.jpg"
    item = db.session.get(MenuItem, item.item_id)
    item.image = "u-1-0123456789abcdef.jpg"  # a vendor's own upload is never replaced
    db.session.commit()
    app.test_cli_runner().invoke(args=["sync-photos"])
    db.session.expire_all()
    assert db.session.get(MenuItem, item.item_id).image == "u-1-0123456789abcdef.jpg"


def test_order_links_need_the_owner(client, world):
    from conftest import add, latest_order, login, place

    login(client, world["users"]["student"])
    add(client, world["items"]["burger"])
    place(client)
    ref = latest_order().reference
    client.post("/signout")

    # Signed out: sent to sign in, then back to the order.
    r = client.get(f"/orders/{ref}")
    assert r.status_code == 302 and "/signin?next=%2Forders%2F" in r.headers["Location"]

    # Another student: looks like it doesn't exist, with a way to switch accounts.
    login(client, world["users"]["student2"])
    page = client.get(f"/orders/{ref}")
    assert page.status_code == 404
    html = page.get_data(as_text=True)
    assert "Sign in with another account" in html and "Page not found" in html
    r = client.post("/signout", data={"next": f"/orders/{ref}"})
    assert r.headers["Location"].replace("%2F", "/").endswith(f"/signin?next=/orders/{ref}")
    assert client.post("/signout", data={"next": "//evil.example"}).status_code in (302, 401)
