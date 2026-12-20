"""Orders the outlet doesn't accept within 2 hours become Missed."""
from datetime import timedelta
from decimal import Decimal

from conftest import login
from test_orders import place_delivery_order, vendor_post
from app.extensions import db
from app.models import CreditBalance, Order, OrderStatusHistory
from app.services import orders as svc
from app.timeutil import now


def age(order, hours, **extra):
    """Pretend the order was placed some hours ago."""
    o = db.session.get(Order, order.order_id)
    o.placed_at = now() - timedelta(hours=hours)
    for k, v in extra.items():
        setattr(o, k, v)
    db.session.commit()
    return o


def status(order):
    db.session.expire_all()
    return db.session.get(Order, order.order_id).status


def test_order_not_accepted_in_two_hours_is_missed_on_next_page_visit(app, client, world):
    app.config["MISSED_CHECK_SECONDS"] = 0  # earlier requests in this test already ran the check
    order = place_delivery_order(client, world)
    age(order, 3)
    login(client, world["users"]["vendor"])
    board = client.get("/vendor/").get_data(as_text=True)  # any page visit runs the check
    assert status(order) == "Missed"
    assert order.reference not in board  # gone from the vendor's order board
    last = (OrderStatusHistory.query.filter_by(order_id=order.order_id)
            .order_by(OrderStatusHistory.history_id.desc()).first())
    assert last.status == "Missed" and last.changed_by is None and "2 h" in last.note


def test_younger_scheduled_and_accepted_orders_are_left_alone(client, world):
    young = place_delivery_order(client, world)
    age(young, 1)
    later = place_delivery_order(client, world)
    age(later, 3, scheduled_for=now() + timedelta(minutes=30))  # still has until its scheduled time
    accepted = place_delivery_order(client, world)
    login(client, world["users"]["vendor"])
    vendor_post(client, accepted.reference, "accept", prep_minutes=10)
    age(accepted, 5)

    assert svc.miss_unaccepted_orders() == []
    assert (status(young), status(later), status(accepted)) == ("Pending", "Pending", "Accepted")


def test_vendor_cannot_accept_a_missed_order(client, world):
    order = place_delivery_order(client, world)
    age(order, 3)
    assert [o.reference for o in svc.miss_unaccepted_orders()] == [order.reference]
    login(client, world["users"]["vendor"])
    r = vendor_post(client, order.reference, "accept", prep_minutes=10)
    assert r.status_code in (302, 303)
    assert status(order) == "Missed"


def test_student_is_alerted_and_gets_credit_back(client, world):
    student = world["users"]["student"]
    order = place_delivery_order(client, world)
    age(order, 3, credit_applied=Decimal("150"))
    svc.miss_unaccepted_orders()

    balance = db.session.get(CreditBalance, (student.user_id, order.outlet_id))
    assert balance is not None and balance.balance == Decimal("150.00")
    login(client, student)
    alerts = client.get("/orders/live.json").get_json()["alerts"]
    assert any(a["key"] == f"{order.reference}-missed" and "didn't accept" in a["message"] for a in alerts)
    assert "Missed" in client.get(f"/orders/{order.reference}").get_data(as_text=True)


def test_running_the_check_twice_changes_nothing_more(client, world):
    order = place_delivery_order(client, world)
    age(order, 3)
    assert len(svc.miss_unaccepted_orders()) == 1
    assert svc.miss_unaccepted_orders() == []
    assert OrderStatusHistory.query.filter_by(order_id=order.order_id, status="Missed").count() == 1
