"""Order lifecycle: UC-03, UC-07, UC-11, UC-12, UC-13 and business rules BR-01..BR-09."""
import re
from datetime import datetime
from decimal import Decimal

from conftest import add, latest_order, login, place, checkout_token
from app import timeutil
from app.extensions import db
from app.models import Delivery, Order


def vendor_post(client, ref, action, **data):
    return client.post(f"/vendor/orders/{ref}/{action}", data=data)


def rider_delivery(order):
    return Delivery.query.filter_by(order_id=order.order_id).order_by(Delivery.delivery_id.desc()).first()


def place_delivery_order(client, world, qty=2, instruction="less spicy"):
    login(client, world["users"]["student"])
    add(client, world["items"]["burger"], qty=qty, instruction=instruction)
    r = place(client)
    assert r.status_code == 302, r.get_data(as_text=True)
    return latest_order()


# ---- Placement ---------------------------------------------------------------

def test_delivery_order_totals_reference_and_pending(client, world):
    order = place_delivery_order(client, world)
    assert order.status == "Pending"
    assert order.reference.startswith("GK-") and len(order.reference) == 9
    assert order.subtotal == Decimal("1000.00")
    assert order.delivery_charge == Decimal("40.00")
    assert order.total == Decimal("1040.00")
    assert order.items[0].instruction == "less spicy"
    assert order.items[0].item_name == "Burger" and order.items[0].unit_price == Decimal("500.00")
    assert [h.status for h in order.history] == ["Pending"]
    page = client.get(f"/orders/{order.reference}").get_data(as_text=True)
    assert order.reference in page and "Pending" in page
    # the cart is emptied after placing
    assert "Your cart is empty" in client.get("/cart").get_data(as_text=True)


def test_pickup_order_has_no_delivery_charge(client, world):
    login(client, world["users"]["student"])
    add(client, world["items"]["fries"], qty=1)
    place(client, fulfilment="pickup", drop_off="", contact_phone="")
    order = latest_order()
    assert order.fulfilment == "pickup" and order.delivery_charge == 0 and order.total == Decimal("200.00")


def test_delivery_requires_drop_off_and_phone(client, world):
    login(client, world["users"]["student"])
    add(client, world["items"]["burger"])
    r = place(client, drop_off="", contact_phone="123")
    page = r.get_data(as_text=True)
    assert r.status_code == 200
    assert "Drop-off location is required." in page
    assert "Enter a mobile number" in page
    assert Order.query.count() == 0


def test_checkout_needs_no_payment_tick_and_shows_the_cash_notice(client, world):
    login(client, world["users"]["student"])
    add(client, world["items"]["burger"])
    page = client.get("/checkout").get_data(as_text=True)
    assert "confirm_payment" not in page
    assert "Please pay the rider once they are here." in page
    assert "Missed payments are reported to the admin" in page
    assert place(client).status_code == 302
    assert Order.query.count() == 1


def test_repeat_place_order_creates_one_order(client, world):
    """NFR-REL-02: pressing Place order three times creates one order."""
    login(client, world["users"]["student"])
    add(client, world["items"]["burger"])
    token = checkout_token(client)
    data = {"token": token, "fulfilment": "pickup", "when": "now"}
    responses = [client.post("/checkout", data=data) for _ in range(3)]
    assert all(r.status_code == 302 for r in responses)
    assert Order.query.count() == 1
    ref = latest_order().reference
    assert all(r.headers["Location"].endswith(f"/orders/{ref}") for r in responses)


def test_order_refused_if_item_became_unavailable(client, world):
    login(client, world["users"]["student"])
    add(client, world["items"]["burger"])
    token = checkout_token(client)
    world["items"]["burger"].is_available = False
    db.session.commit()
    r = client.post("/checkout", data={"token": token, "fulfilment": "pickup", "when": "now"})
    assert "Burger is no longer available" in r.get_data(as_text=True)
    assert Order.query.count() == 0


def test_order_refused_if_outlet_paused(client, world):
    login(client, world["users"]["student"])
    add(client, world["items"]["burger"])
    token = checkout_token(client)
    world["a"].is_paused = True
    db.session.commit()
    r = client.post("/checkout", data={"token": token, "fulfilment": "pickup", "when": "now"})
    assert "paused" in r.get_data(as_text=True)
    assert Order.query.count() == 0


# ---- Cart rules ----------------------------------------------------------------

def test_cart_one_outlet_only(client, world):
    """FR-ORD-07 / BR-01."""
    login(client, world["users"]["student"])
    add(client, world["items"]["burger"])
    r = add(client, world["items"]["tea"])
    assert r.status_code == 200 and "Start a new cart?" in r.get_data(as_text=True)
    cart = client.get("/cart").get_data(as_text=True)
    assert "Burger" in cart and "Tea" not in cart
    add(client, world["items"]["tea"], replace="1")
    cart = client.get("/cart").get_data(as_text=True)
    assert "Tea" in cart and "Burger" not in cart


def test_cannot_add_unavailable_or_closed_items(client, world):
    """FR-MKT-05."""
    login(client, world["users"]["student"])
    add(client, world["items"]["gone"])
    add(client, world["items"]["night"])  # Night Owl opens at 22:00; frozen time is 14:00
    assert "Your cart is empty" in client.get("/cart").get_data(as_text=True)


def test_cart_quantity_change_remove_and_validation(client, world):
    login(client, world["users"]["student"])
    burger = world["items"]["burger"]
    add(client, burger, qty=1)
    client.post("/cart/update", data={"item_id": burger.item_id, "qty": 3, "instruction": "no onions"})
    page = client.get("/cart").get_data(as_text=True)
    assert 'value="3"' in page and "no onions" in page
    r = client.post("/cart/update", data={"item_id": burger.item_id, "qty": 0, "instruction": ""}, follow_redirects=True)
    assert "Quantity must be between 1 and 20." in r.get_data(as_text=True)
    r = add(client, burger, qty=1, instruction="x" * 201)
    assert Order.query.count() == 0
    client.post("/cart/remove", data={"item_id": burger.item_id})
    assert "Your cart is empty" in client.get("/cart").get_data(as_text=True)


# ---- Scheduling (BR-03) ------------------------------------------------------------

def test_schedule_too_soon_is_refused(client, world):
    login(client, world["users"]["student"])
    add(client, world["items"]["burger"])
    r = place(client, fulfilment="pickup", when="later", scheduled_time="14:15")
    assert "at least 30 minutes from now" in r.get_data(as_text=True)
    assert Order.query.count() == 0


def test_schedule_after_closing_is_refused(client, world):
    login(client, world["users"]["student"])
    add(client, world["items"]["burger"])
    r = place(client, fulfilment="pickup", when="later", scheduled_time="23:30")
    assert "closes at 23:00" in r.get_data(as_text=True)


def test_valid_scheduled_order(client, world):
    login(client, world["users"]["student"])
    add(client, world["items"]["burger"])
    place(client, fulfilment="pickup", when="later", scheduled_time="18:30")
    order = latest_order()
    assert order.scheduled_for == datetime(2026, 12, 9, 18, 30)


def test_schedule_option_disabled_when_no_slot_left(client, world):
    timeutil.frozen = datetime(2026, 12, 9, 22, 45)   # Alpha closes at 23:00
    login(client, world["users"]["student"])
    add(client, world["items"]["burger"])
    page = client.get("/checkout").get_data(as_text=True)
    assert "No times left today" in page
    assert re.search(r'id="w-later" value="later"\s+disabled', page)
    place(client, fulfilment="pickup", when="later", scheduled_time="23:30")
    assert Order.query.count() == 0
    timeutil.frozen = datetime(2026, 12, 9, 14, 0)
    page = client.get("/checkout").get_data(as_text=True)
    assert "14:30 to 23:00" in page


# ---- Cancel / reject (BR-04) -----------------------------------------------------

def test_student_can_cancel_only_while_pending(client, world):
    order = place_delivery_order(client, world)
    client.post(f"/orders/{order.reference}/cancel")
    assert db.session.get(Order, order.order_id).status == "Cancelled"

    order2 = place_delivery_order(client, world)
    login(client, world["users"]["vendor"])
    vendor_post(client, order2.reference, "accept", prep_minutes=10)
    login(client, world["users"]["student"])
    r = client.post(f"/orders/{order2.reference}/cancel", follow_redirects=True)
    assert "cannot change to Cancelled" in r.get_data(as_text=True)
    assert db.session.get(Order, order2.order_id).status == "Accepted"


def test_vendor_cannot_accept_cancelled_order(client, world):
    order = place_delivery_order(client, world)
    client.post(f"/orders/{order.reference}/cancel")
    login(client, world["users"]["vendor"])
    vendor_post(client, order.reference, "accept", prep_minutes=10)
    assert db.session.get(Order, order.order_id).status == "Cancelled"


def test_reject_requires_reason_and_shows_it(client, world):
    order = place_delivery_order(client, world)
    login(client, world["users"]["vendor"])
    vendor_post(client, order.reference, "reject", reason="")
    assert db.session.get(Order, order.order_id).status == "Pending"
    vendor_post(client, order.reference, "reject", reason="Out of buns")
    assert db.session.get(Order, order.order_id).status == "Rejected"
    login(client, world["users"]["student"])
    assert "Out of buns" in client.get(f"/orders/{order.reference}").get_data(as_text=True)


# ---- Full flows ------------------------------------------------------------------

def test_full_delivery_flow(client, world):
    order = place_delivery_order(client, world)
    ref = order.reference
    login(client, world["users"]["vendor"])
    page = client.get("/vendor/").get_data(as_text=True)
    assert ref in page and "less spicy" in page and "Hostel 7, Room 12" in page
    vendor_post(client, ref, "accept", prep_minutes=20)
    vendor_post(client, ref, "status", status="Preparing")
    vendor_post(client, ref, "assign", rider_id=world["users"]["rider"].user_id)
    vendor_post(client, ref, "status", status="Ready")

    login(client, world["users"]["rider"])
    d = rider_delivery(order)
    page = client.get("/rider/").get_data(as_text=True)
    assert ref in page and "03001112222" in page and "Sara Student" in page
    client.post(f"/rider/deliveries/{d.delivery_id}/respond", data={"decision": "accept"})
    for status in ["Picked Up", "Out for Delivery", "Arrived", "Delivered"]:
        client.post(f"/rider/deliveries/{d.delivery_id}/status", data={"status": status})
        assert db.session.get(Order, order.order_id).status == status

    o = db.session.get(Order, order.order_id)
    assert [h.status for h in o.history] == ["Pending", "Accepted", "Preparing", "Ready", "Picked Up",
                                            "Out for Delivery", "Arrived", "Delivered"]
    assert o.prep_minutes == 20
    assert rider_delivery(o).delivered_at is not None
    login(client, world["users"]["rider"])
    assert ref in client.get("/rider/history").get_data(as_text=True)


def test_full_pickup_flow_and_ready_alert(client, world):
    login(client, world["users"]["student"])
    add(client, world["items"]["fries"])
    place(client, fulfilment="pickup")
    order = latest_order()
    login(client, world["users"]["vendor"])
    vendor_post(client, order.reference, "accept", prep_minutes=5)
    vendor_post(client, order.reference, "status", status="Preparing")
    vendor_post(client, order.reference, "status", status="Ready")
    login(client, world["users"]["student"])
    live = client.get("/orders/live.json").get_json()
    assert any("ready to collect" in a["message"] for a in live["alerts"])
    login(client, world["users"]["vendor"])
    vendor_post(client, order.reference, "status", status="Completed")
    assert db.session.get(Order, order.order_id).status == "Completed"


def test_illegal_transitions_are_refused(client, world):
    order = place_delivery_order(client, world)
    login(client, world["users"]["vendor"])
    vendor_post(client, order.reference, "status", status="Ready")       # skip Accepted/Preparing
    vendor_post(client, order.reference, "status", status="Completed")   # delivery order
    assert db.session.get(Order, order.order_id).status == "Pending"
    vendor_post(client, order.reference, "accept", prep_minutes=5)
    vendor_post(client, order.reference, "assign", rider_id=world["users"]["rider"].user_id)
    login(client, world["users"]["rider"])
    d = rider_delivery(order)
    client.post(f"/rider/deliveries/{d.delivery_id}/status", data={"status": "Delivered"})  # not picked up
    client.post(f"/rider/deliveries/{d.delivery_id}/respond", data={"decision": "accept"})
    client.post(f"/rider/deliveries/{d.delivery_id}/status", data={"status": "Picked Up"})  # order not Ready
    client.post(f"/rider/deliveries/{d.delivery_id}/status", data={"status": "Delivered"})
    assert db.session.get(Order, order.order_id).status == "Accepted"


def test_rider_decline_returns_order_for_reassignment(client, world):
    order = place_delivery_order(client, world)
    login(client, world["users"]["vendor"])
    vendor_post(client, order.reference, "accept", prep_minutes=5)
    vendor_post(client, order.reference, "assign", rider_id=world["users"]["rider"].user_id)
    login(client, world["users"]["rider"])
    d = rider_delivery(order)
    client.post(f"/rider/deliveries/{d.delivery_id}/respond", data={"decision": "decline"})
    o = db.session.get(Order, order.order_id)
    assert o.current_delivery is None
    login(client, world["users"]["vendor"])
    page = client.get("/vendor/").get_data(as_text=True)
    assert "Declined by" in page
    vendor_post(client, order.reference, "assign", rider_id=world["users"]["rider"].user_id)
    assert Delivery.query.filter_by(order_id=order.order_id).count() == 2


def test_assign_only_available_rider_of_same_outlet(client, world):
    order = place_delivery_order(client, world)
    login(client, world["users"]["vendor"])
    vendor_post(client, order.reference, "accept", prep_minutes=5)
    vendor_post(client, order.reference, "assign", rider_id=world["users"]["rider_b"].user_id)
    assert Delivery.query.count() == 0
    world["users"]["rider"].is_available = False
    db.session.commit()
    vendor_post(client, order.reference, "assign", rider_id=world["users"]["rider"].user_id)
    assert Delivery.query.count() == 0


def test_switch_to_pickup_when_no_rider(client, world):
    """FR-VEN-16 / BR-07."""
    order = place_delivery_order(client, world)
    login(client, world["users"]["vendor"])
    vendor_post(client, order.reference, "accept", prep_minutes=5)
    vendor_post(client, order.reference, "to-pickup")   # a rider is available: refused
    assert db.session.get(Order, order.order_id).fulfilment == "delivery"
    world["users"]["rider"].is_available = False
    db.session.commit()
    vendor_post(client, order.reference, "to-pickup")
    o = db.session.get(Order, order.order_id)
    assert o.fulfilment == "pickup" and o.switched_to_pickup
    assert o.delivery_charge == 0 and o.total == Decimal("1000.00") and o.status == "Accepted"
    login(client, world["users"]["student"])
    assert "changed this order to pickup" in client.get(f"/orders/{o.reference}").get_data(as_text=True)


def test_rider_limited_to_five_active_deliveries(client, world):
    """BR-08."""
    rider = world["users"]["rider"]
    orders = []
    for _ in range(6):
        orders.append(place_delivery_order(client, world, qty=1))
    login(client, world["users"]["vendor"])
    for o in orders:
        vendor_post(client, o.reference, "accept", prep_minutes=5)
        vendor_post(client, o.reference, "status", status="Preparing")
        vendor_post(client, o.reference, "status", status="Ready")
        vendor_post(client, o.reference, "assign", rider_id=rider.user_id)
    login(client, rider)
    for o in orders[:5]:
        d = rider_delivery(o)
        client.post(f"/rider/deliveries/{d.delivery_id}/respond", data={"decision": "accept"})
        client.post(f"/rider/deliveries/{d.delivery_id}/status", data={"status": "Picked Up"})
    d6 = rider_delivery(orders[5])
    r = client.post(f"/rider/deliveries/{d6.delivery_id}/respond", data={"decision": "accept"}, follow_redirects=True)
    assert "already have 5 active deliveries" in r.get_data(as_text=True)
    assert rider_delivery(orders[5]).response == "pending"


def test_failed_delivery_requires_br09_steps(client, world):
    order = place_delivery_order(client, world)
    login(client, world["users"]["vendor"])
    for step in [("accept", {"prep_minutes": 5}), ("status", {"status": "Preparing"}), ("status", {"status": "Ready"})]:
        vendor_post(client, order.reference, step[0], **step[1])
    vendor_post(client, order.reference, "assign", rider_id=world["users"]["rider"].user_id)
    login(client, world["users"]["rider"])
    d = rider_delivery(order)
    client.post(f"/rider/deliveries/{d.delivery_id}/respond", data={"decision": "accept"})
    for s in ["Picked Up", "Out for Delivery", "Arrived"]:
        client.post(f"/rider/deliveries/{d.delivery_id}/status", data={"status": s})
    client.post(f"/rider/deliveries/{d.delivery_id}/failed", data={"reason": "no_answer"})
    assert db.session.get(Order, order.order_id).status == "Arrived"
    client.post(f"/rider/deliveries/{d.delivery_id}/failed", data={"reason": "no_answer", "steps_done": "on"})
    o = db.session.get(Order, order.order_id)
    assert o.status == "Failed Delivery" and rider_delivery(o).failure_reason == "Student not answering"


def _ready_and_assigned(client, world):
    order = place_delivery_order(client, world)
    login(client, world["users"]["vendor"])
    for step in [("accept", {"prep_minutes": 5}), ("status", {"status": "Preparing"}), ("status", {"status": "Ready"})]:
        vendor_post(client, order.reference, step[0], **step[1])
    vendor_post(client, order.reference, "assign", rider_id=world["users"]["rider"].user_id)
    login(client, world["users"]["rider"])
    return order, rider_delivery(order)


def test_rider_can_pick_up_without_accepting_and_skip_optional_steps(client, world):
    """FR-DEL-06 and FR-DEL-09, SRS Figures 7 and 10."""
    order, d = _ready_and_assigned(client, world)
    page = client.get("/rider/").get_data(as_text=True)
    assert "Picked up" in page                      # offered on the new request
    client.post(f"/rider/deliveries/{d.delivery_id}/status", data={"status": "Picked Up"})
    o = db.session.get(Order, order.order_id)
    assert o.status == "Picked Up" and rider_delivery(o).response == "accepted"
    page = client.get("/rider/").get_data(as_text=True)
    assert "Handed over and paid" in page           # Out for Delivery and Arrived can be skipped
    client.post(f"/rider/deliveries/{d.delivery_id}/status", data={"status": "Delivered"})
    o = db.session.get(Order, order.order_id)
    assert o.status == "Delivered"
    assert [h.status for h in o.history][-2:] == ["Picked Up", "Delivered"]


def test_rider_can_deliver_from_out_for_delivery(client, world):
    order, d = _ready_and_assigned(client, world)
    for s in ["Picked Up", "Out for Delivery", "Delivered"]:
        client.post(f"/rider/deliveries/{d.delivery_id}/status", data={"status": s})
    assert db.session.get(Order, order.order_id).status == "Delivered"


def test_failed_delivery_can_be_reported_from_picked_up(client, world):
    order, d = _ready_and_assigned(client, world)
    client.post(f"/rider/deliveries/{d.delivery_id}/status", data={"status": "Picked Up"})
    client.post(f"/rider/deliveries/{d.delivery_id}/failed", data={"reason": "location_unclear", "steps_done": "on"})
    assert db.session.get(Order, order.order_id).status == "Failed Delivery"


def test_declined_rider_cannot_pick_up(client, world):
    order, d = _ready_and_assigned(client, world)
    client.post(f"/rider/deliveries/{d.delivery_id}/respond", data={"decision": "decline"})
    client.post(f"/rider/deliveries/{d.delivery_id}/status", data={"status": "Picked Up"})
    assert db.session.get(Order, order.order_id).status == "Ready"


def test_status_json_and_live_endpoints(client, world):
    order = place_delivery_order(client, world)
    data = client.get(f"/orders/{order.reference}/status.json").get_json()
    assert data["status"] == "Pending" and data["history"][0]["status"] == "Pending"
    before = client.get("/orders/live.json").get_json()["stamp"]
    login(client, world["users"]["vendor"])
    v = client.get("/vendor/live.json").get_json()
    assert any(order.reference in a["message"] for a in v["alerts"])
    timeutil.frozen = timeutil.frozen.replace(minute=5)
    vendor_post(client, order.reference, "accept", prep_minutes=5)
    login(client, world["users"]["student"])
    assert client.get("/orders/live.json").get_json()["stamp"] != before


def test_order_history_and_vendor_daily_summary(client, world):
    order = place_delivery_order(client, world)
    login(client, world["users"]["vendor"])
    for step in [("accept", {"prep_minutes": 5}), ("status", {"status": "Preparing"}), ("status", {"status": "Ready"})]:
        vendor_post(client, order.reference, step[0], **step[1])
    world["users"]["rider"].is_available = False
    db.session.commit()
    vendor_post(client, order.reference, "to-pickup")
    vendor_post(client, order.reference, "status", status="Completed")
    page = client.get("/vendor/history?date=2026-12-09").get_data(as_text=True)
    assert order.reference in page and "Rs 1,000" in page
    login(client, world["users"]["student"])
    page = client.get("/orders").get_data(as_text=True)
    assert order.reference in page and "Completed" in page


def test_item_special_price_is_what_the_student_pays(client, world):
    from datetime import timedelta

    from app.models import Offer

    burger = world["items"]["burger"]  # menu price 500
    today = timeutil.now().date()
    db.session.add(Offer(outlet_id=burger.outlet_id, item_id=burger.item_id, special_price=400,
                         title="Tonight's special", starts_on=today, ends_on=today))
    db.session.commit()
    login(client, world["users"]["student"])
    page = client.get("/marketplace").get_data(as_text=True)
    assert "Tonight's specials" in page and "20% off" in page
    add(client, burger, qty=2)
    assert "Rs 800" in client.get("/cart").get_data(as_text=True)
    place(client)
    order = latest_order()
    assert order.subtotal == 800 and order.items[0].unit_price == 400
    # Once the special ends, the menu price applies again.
    timeutil.frozen = timeutil.frozen + timedelta(days=1)
    db.session.expire_all()
    assert db.session.get(type(burger), burger.item_id).current_price == 500


def test_vendor_special_must_be_below_menu_price(client, world):
    from app.models import Offer

    burger = world["items"]["burger"]
    login(client, world["users"]["vendor"])
    base = {"title": "Tonight", "starts_on": "2026-12-09", "ends_on": "2026-12-09", "item_id": burger.item_id}
    r = client.post("/vendor/offers", data={**base, "special_price": "600"})
    assert b"must be below the menu price" in r.data and Offer.query.count() == 0
    r = client.post("/vendor/offers", data={**base, "item_id": "", "special_price": "300"})
    assert b"Choose the dish" in r.data and Offer.query.count() == 0
    other = world["items"]["tea"]  # another outlet's item
    client.post("/vendor/offers", data={**base, "item_id": other.item_id, "special_price": "50"})
    assert Offer.query.count() == 0
    client.post("/vendor/offers", data={**base, "special_price": "450"})
    offer = Offer.query.one()
    assert offer.item_id == burger.item_id and offer.special_price == 450


def test_vendor_sets_delivery_charge_and_admin_cannot(client, world):
    from app.models import Outlet

    a = world["a"]
    login(client, world["users"]["vendor"])
    assert "Delivery charge" in client.get("/vendor/outlet").get_data(as_text=True)
    client.post("/vendor/outlet/charge", data={"delivery_charge": "75"})
    assert db.session.get(Outlet, a.outlet_id).delivery_charge == Decimal("75.00")
    for bad in ["-5", "501", "abc", ""]:
        client.post("/vendor/outlet/charge", data={"delivery_charge": bad})
        assert db.session.get(Outlet, a.outlet_id).delivery_charge == Decimal("75.00"), bad
    client.post("/vendor/outlet/charge", data={"delivery_charge": "0"})
    assert db.session.get(Outlet, a.outlet_id).delivery_charge == 0
    assert db.session.get(Outlet, world["b"].outlet_id).delivery_charge == Decimal("30.00")  # own outlet only

    # Students, riders and admins can't set it.
    for role in ("student", "rider", "admin"):
        login(client, world["users"][role])
        assert client.post("/vendor/outlet/charge", data={"delivery_charge": "999"}).status_code == 403
    client.post(f"/admin/outlets/{a.outlet_id}/edit", data={"name": a.name, "opens_at": "00:00", "closes_at": "00:00",
                                                           "delivery_charge": "999"})
    assert db.session.get(Outlet, a.outlet_id).delivery_charge == 0
    assert 'name="delivery_charge"' not in client.get(f"/admin/outlets/{a.outlet_id}/edit").get_data(as_text=True)


def test_charge_change_during_checkout_is_not_billed_silently(client, world):
    from app.models import Order, Outlet

    login(client, world["users"]["student"])
    add(client, world["items"]["burger"])
    page = client.get("/checkout").get_data(as_text=True)
    assert 'name="charge_seen" value="40' in page
    token = checkout_token(client)
    outlet = db.session.get(Outlet, world["a"].outlet_id)
    outlet.delivery_charge = Decimal("90")  # the vendor raises it while the student is on the page
    db.session.commit()
    r = client.post("/checkout", data={"token": token, "fulfilment": "delivery", "when": "now", "drop_off": "Hostel 3",
                                      "contact_phone": "03001234567", "charge_seen": "40.00"})
    assert "changed its delivery charge to Rs 90" in r.get_data(as_text=True)
    assert Order.query.count() == 0
    r = client.post("/checkout", data={"token": token, "fulfilment": "delivery", "when": "now", "drop_off": "Hostel 3",
                                      "contact_phone": "03001234567", "charge_seen": "90.00"})
    assert r.status_code == 302 and latest_order().delivery_charge == Decimal("90.00")
