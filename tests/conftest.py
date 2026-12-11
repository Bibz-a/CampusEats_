import re
from datetime import datetime, time
from decimal import Decimal

import pytest

from app import create_app, timeutil
from app.extensions import db
from app.models import MenuItem, Order, Outlet, User
from config import TestConfig

PASSWORD = "password123"
FIXED_NOW = datetime(2026, 12, 9, 14, 0, 0)


@pytest.fixture(autouse=True)
def fast_hashing(monkeypatch):
    """Production uses Werkzeug's default scrypt; tests use a cheap salted hash to stay fast."""
    from werkzeug.security import generate_password_hash
    monkeypatch.setattr(User, "set_password",
                        lambda self, pw: setattr(self, "password_hash",
                                                 generate_password_hash(pw, method="pbkdf2:sha256:1000")))


@pytest.fixture
def app(tmp_path):
    class Cfg(TestConfig):
        LOG_DIR = str(tmp_path / "logs")
        UPLOAD_DIR = str(tmp_path / "uploads")

    from app.services import throttle
    throttle.reset_all()
    timeutil.frozen = FIXED_NOW
    app = create_app(Cfg)
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()
        db.engine.dispose()
    timeutil.frozen = None


@pytest.fixture
def client(app):
    return app.test_client()


def make_user(role, email, outlet=None, **kw):
    u = User(name=kw.pop("name", email.split("@")[0]), email=email, phone=kw.pop("phone", "03001234567"),
             role=role, outlet_id=outlet.outlet_id if outlet else None, **kw)
    u.set_password(PASSWORD)
    db.session.add(u)
    db.session.commit()
    return u


@pytest.fixture
def world(app):
    """Two outlets, menu items and one account per role."""
    a = Outlet(name="Alpha Grill", location="H4", opens_at=time(9, 0), closes_at=time(23, 0),
               delivery_charge=Decimal("40"))
    b = Outlet(name="Beta Cafe", location="AB", opens_at=time(9, 0), closes_at=time(23, 0),
               delivery_charge=Decimal("30"))
    closed = Outlet(name="Night Owl", opens_at=time(22, 0), closes_at=time(2, 0), delivery_charge=Decimal("50"))
    db.session.add_all([a, b, closed])
    db.session.commit()
    items = {
        "burger": MenuItem(outlet_id=a.outlet_id, name="Burger", category="Burgers", price=Decimal("500")),
        "fries": MenuItem(outlet_id=a.outlet_id, name="Fries", category="Sides", price=Decimal("200")),
        "soup": MenuItem(outlet_id=a.outlet_id, name="Soup", category="Soups", price=Decimal("250"), is_sick_food=True),
        "gone": MenuItem(outlet_id=a.outlet_id, name="Gone Wrap", category="Wraps", price=Decimal("300"), is_available=False),
        "tea": MenuItem(outlet_id=b.outlet_id, name="Tea", category="Drinks", price=Decimal("90")),
        "night": MenuItem(outlet_id=closed.outlet_id, name="Paratha", category="Breads", price=Decimal("80")),
    }
    db.session.add_all(items.values())
    db.session.commit()
    users = {
        "student": make_user("student", "s1@giki.edu.pk", reg_no="2024001", name="Sara Student"),
        "student2": make_user("student", "s2@giki.edu.pk", reg_no="2024002"),
        "vendor": make_user("vendor", "va@demo.local", a),
        "vendor_b": make_user("vendor", "vb@demo.local", b),
        "rider": make_user("rider", "ra@demo.local", a, is_available=True),
        "rider_b": make_user("rider", "rb@demo.local", b, is_available=True),
        "admin": make_user("admin", "admin@demo.local"),
    }
    return {"a": a, "b": b, "closed": closed, "items": items, "users": users}


def login(client, user):
    client.post("/signout")
    return client.post("/signin", data={"email": user.email, "password": PASSWORD}, follow_redirects=False)


def add(client, item, qty=1, instruction="", **extra):
    return client.post("/cart/add", data={"item_id": item.item_id, "qty": qty, "instruction": instruction, **extra})


def checkout_token(client):
    page = client.get("/checkout").get_data(as_text=True)
    return re.search(r'name="token" value="([^"]+)"', page).group(1)


def place(client, fulfilment="delivery", **overrides):
    data = {"token": checkout_token(client), "fulfilment": fulfilment, "when": "now",
            "drop_off": "Hostel 7, Room 12", "contact_phone": "03001112222", "confirm_payment": "on"}
    data.update(overrides)
    return client.post("/checkout", data=data)


def latest_order():
    return Order.query.order_by(Order.order_id.desc()).first()
