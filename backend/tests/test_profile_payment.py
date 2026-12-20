"""Student profile with credit per outlet, and paying with credit without any extra tick box."""
import re
from decimal import Decimal

from conftest import add, checkout_token, latest_order, login
from app.extensions import db
from app.models import CreditBalance


def give_credit(student, outlet, amount):
    db.session.add(CreditBalance(student_id=student.user_id, outlet_id=outlet.outlet_id, balance=Decimal(amount)))
    db.session.commit()


def test_profile_lists_credit_at_every_outlet(client, world):
    student = world["users"]["student"]
    give_credit(student, world["a"], "350")
    login(client, student)
    page = client.get("/profile").get_data(as_text=True)
    assert "Sara Student" in page and "s1@giki.edu.pk" in page
    for outlet in ("Alpha Grill", "Beta Cafe", "Night Owl"):
        assert outlet in page
    assert re.search(r"Alpha Grill</a></td>\s*<td[^>]*>Rs 350", page)
    assert re.search(r"Beta Cafe</a></td>\s*<td[^>]*>Rs 0", page)


def test_profile_is_for_students_only(client, world):
    login(client, world["users"]["vendor"])
    assert client.get("/profile").status_code == 403


def test_credit_is_ticked_by_default_and_covers_the_order(client, world):
    student = world["users"]["student"]
    give_credit(student, world["a"], "1000")
    login(client, student)
    add(client, world["items"]["fries"])
    page = client.get("/checkout").get_data(as_text=True)
    assert re.search(r'name="use_credit"\s+checked', page)
    # The browser sends the ticked box; nothing else is needed to place the order.
    r = client.post("/checkout", data={"token": checkout_token(client), "fulfilment": "pickup", "when": "now",
                                       "use_credit": "on"})
    assert r.status_code == 302
    order = latest_order()
    assert order.credit_applied == Decimal("200.00") and order.total == Decimal("0.00")
    assert db.session.get(CreditBalance, (student.user_id, world["a"].outlet_id)).balance == Decimal("800.00")

    login(client, world["users"]["vendor"])
    board = client.get("/vendor/").get_data(as_text=True)
    assert "Paid in full with credit" in board


def test_vendor_sees_credit_and_cash_split(client, world):
    student = world["users"]["student"]
    give_credit(student, world["a"], "150")
    login(client, student)
    add(client, world["items"]["fries"])
    client.post("/checkout", data={"token": checkout_token(client), "fulfilment": "pickup", "when": "now",
                                   "use_credit": "on"})
    login(client, world["users"]["vendor"])
    assert "Rs 150 credit + Rs 50 cash" in client.get("/vendor/").get_data(as_text=True)
