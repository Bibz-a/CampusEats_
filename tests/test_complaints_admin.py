"""Complaints and refunds (F6), administration (F7), marketplace (F1, F5), ratings and offers (F8)."""
from datetime import timedelta
from decimal import Decimal

from conftest import PASSWORD, add, latest_order, login, place
from app import timeutil
from app.extensions import db
from app.models import Complaint, CreditBalance, MenuItem, Offer, Order, Outlet, Review, User


def completed_pickup(client, world, item="burger", qty=2):
    login(client, world["users"]["student"])
    add(client, world["items"][item], qty=qty)
    place(client, fulfilment="pickup")
    order = latest_order()
    login(client, world["users"]["vendor"])
    client.post(f"/vendor/orders/{order.reference}/accept", data={"prep_minutes": 5})
    for s in ["Preparing", "Ready", "Completed"]:
        client.post(f"/vendor/orders/{order.reference}/status", data={"status": s})
    login(client, world["users"]["student"])
    return db.session.get(Order, order.order_id)


# ---- Complaints ------------------------------------------------------------------

def test_complaint_only_after_order_finishes(client, world):
    login(client, world["users"]["student"])
    add(client, world["items"]["burger"])
    place(client, fulfilment="pickup")
    order = latest_order()
    r = client.get(f"/orders/{order.reference}/report", follow_redirects=True)
    assert "once the order is delivered" in r.get_data(as_text=True)


def test_complaint_refund_limit_and_one_per_order(client, world):
    order = completed_pickup(client, world)   # paid Rs 1000
    r = client.post(f"/orders/{order.reference}/report",
                    data={"category": "Wrong item", "description": "Got fries", "requested_refund": "5000"})
    assert "cannot be more than 1000.00" in r.get_data(as_text=True)
    r = client.post(f"/orders/{order.reference}/report",
                    data={"category": "Wrong item", "description": "<script>x</script>"})
    assert "cannot contain HTML tags" in r.get_data(as_text=True)
    client.post(f"/orders/{order.reference}/report",
                data={"category": "Wrong item", "description": "Got fries instead", "requested_refund": "500"})
    c = Complaint.query.one()
    assert c.status == "Open" and c.requested_refund == Decimal("500.00") and c.submitted_at is not None
    r = client.post(f"/orders/{order.reference}/report",
                    data={"category": "Other", "description": "again"}, follow_redirects=True)
    assert "already reported" in r.get_data(as_text=True)
    assert Complaint.query.count() == 1


def test_complaint_window_is_24_hours(client, world):
    order = completed_pickup(client, world)
    timeutil.frozen = timeutil.frozen + timedelta(hours=24, minutes=1)
    r = client.post(f"/orders/{order.reference}/report",
                    data={"category": "Other", "description": "late"}, follow_redirects=True)
    assert "within 24 hours" in r.get_data(as_text=True)
    assert Complaint.query.count() == 0


def test_complaint_resolved_with_credit_then_used(client, world):
    """UC-15 + FR-ORD-12: credit refund lands in the balance and pays for the next order."""
    order = completed_pickup(client, world)
    client.post(f"/orders/{order.reference}/report",
                data={"category": "Missing item", "description": "One burger missing", "requested_refund": "500"})
    c = Complaint.query.one()

    login(client, world["users"]["vendor"])
    client.post(f"/vendor/complaints/{c.complaint_id}/respond", data={"vendor_response": "Sorry, our mistake"})
    assert db.session.get(Complaint, c.complaint_id).vendor_response == "Sorry, our mistake"

    login(client, world["users"]["admin"])
    client.post(f"/admin/complaints/{c.complaint_id}", data={"action": "review"})
    assert db.session.get(Complaint, c.complaint_id).status == "Under Review"
    r = client.post(f"/admin/complaints/{c.complaint_id}",
                    data={"action": "resolve", "admin_response": "Refunded", "give_refund": "on",
                          "refund_amount": "1500", "refund_method": "credit"})
    assert "cannot be more than 1000.00" in r.get_data(as_text=True)
    client.post(f"/admin/complaints/{c.complaint_id}",
                data={"action": "resolve", "admin_response": "Refunded one burger", "give_refund": "on",
                      "refund_amount": "500", "refund_method": "credit"})
    c = db.session.get(Complaint, c.complaint_id)
    assert c.status == "Resolved" and c.refund.amount == Decimal("500.00") and c.refund.method == "credit"
    student = world["users"]["student"]
    bal = db.session.get(CreditBalance, (student.user_id, world["a"].outlet_id))
    assert bal.balance == Decimal("500.00")

    login(client, student)
    page = client.get("/complaints").get_data(as_text=True)
    assert "Refunded one burger" in page and "Rs 500" in page

    # use the credit on a Rs 200 pickup order
    add(client, world["items"]["fries"])
    assert "refund credit" in client.get("/checkout").get_data(as_text=True)
    place(client, fulfilment="pickup", use_credit="on")
    new = latest_order()
    assert new.credit_applied == Decimal("200.00") and new.total == Decimal("0.00")
    db.session.expire_all()
    assert db.session.get(CreditBalance, (student.user_id, world["a"].outlet_id)).balance == Decimal("300.00")

    # cancelling gives the credit back
    client.post(f"/orders/{new.reference}/cancel")
    db.session.expire_all()
    assert db.session.get(CreditBalance, (student.user_id, world["a"].outlet_id)).balance == Decimal("500.00")


def test_cash_refund_marked_paid_by_vendor(client, world):
    order = completed_pickup(client, world)
    client.post(f"/orders/{order.reference}/report", data={"category": "Food quality or hygiene", "description": "Cold"})
    c = Complaint.query.one()
    login(client, world["users"]["admin"])
    client.post(f"/admin/complaints/{c.complaint_id}",
                data={"action": "resolve", "admin_response": "Cash back", "give_refund": "on",
                      "refund_amount": "300", "refund_method": "cash"})
    login(client, world["users"]["vendor_b"])
    assert client.post(f"/vendor/complaints/{c.complaint_id}/refund-paid").status_code == 403
    login(client, world["users"]["vendor"])
    client.post(f"/vendor/complaints/{c.complaint_id}/refund-paid")
    assert db.session.get(Complaint, c.complaint_id).refund.is_paid


def test_reject_complaint_needs_response(client, world):
    order = completed_pickup(client, world)
    client.post(f"/orders/{order.reference}/report", data={"category": "Other", "description": "Meh"})
    c = Complaint.query.one()
    login(client, world["users"]["admin"])
    r = client.post(f"/admin/complaints/{c.complaint_id}", data={"action": "reject", "admin_response": ""})
    assert "Written response is required." in r.get_data(as_text=True)
    client.post(f"/admin/complaints/{c.complaint_id}", data={"action": "reject", "admin_response": "Not supported"})
    assert db.session.get(Complaint, c.complaint_id).status == "Rejected"
    r = client.post(f"/admin/complaints/{c.complaint_id}",
                    data={"action": "resolve", "admin_response": "x"}, follow_redirects=True)
    assert "already been decided" in r.get_data(as_text=True)


# ---- Ratings and offers --------------------------------------------------------------

def test_rating_once_per_completed_order_and_moderation(client, world):
    order = completed_pickup(client, world)
    client.post(f"/orders/{order.reference}/rate", data={"rating": "6"})
    assert Review.query.count() == 0
    client.post(f"/orders/{order.reference}/rate", data={"rating": "4", "comment": "<b>great</b>"})
    assert Review.query.count() == 0
    client.post(f"/orders/{order.reference}/rate", data={"rating": "4", "comment": "Tasty"})
    client.post(f"/orders/{order.reference}/rate", data={"rating": "1"})
    assert Review.query.count() == 1
    page = client.get("/marketplace").get_data(as_text=True)
    assert "4.0 (1)" in page
    review = Review.query.one()
    login(client, world["users"]["admin"])
    client.post(f"/admin/reviews/{review.review_id}/hidden")
    login(client, world["users"]["student"])
    assert "Tasty" not in client.get(f"/outlets/{world['a'].outlet_id}").get_data(as_text=True)
    assert "No ratings" in client.get("/marketplace").get_data(as_text=True)


def test_vendor_offers_show_and_end(client, world):
    login(client, world["users"]["vendor"])
    r = client.post("/vendor/offers", data={"title": "Exam deal", "starts_on": "2026-12-09", "ends_on": "2026-12-01"})
    assert "End date cannot be before the start date." in r.get_data(as_text=True)
    client.post("/vendor/offers", data={"title": "Exam deal", "description": "Fries cheaper",
                                        "starts_on": "2026-12-09", "ends_on": "2026-12-20"})
    offer = Offer.query.one()
    login(client, world["users"]["student"])
    assert "Exam deal" in client.get("/marketplace").get_data(as_text=True)
    assert "Exam deal" in client.get(f"/outlets/{world['a'].outlet_id}").get_data(as_text=True)
    login(client, world["users"]["vendor"])
    client.post(f"/vendor/offers/{offer.offer_id}/end")
    login(client, world["users"]["student"])
    assert "Exam deal" not in client.get("/marketplace").get_data(as_text=True)


# ---- Marketplace ---------------------------------------------------------------------

def test_marketplace_states_menu_and_search(client, world):
    login(client, world["users"]["student"])
    page = client.get("/marketplace").get_data(as_text=True)
    assert "Alpha Grill" in page and "Beta Cafe" in page and "Night Owl" in page
    assert "state-open" in page and "state-closed" in page
    world["b"].is_paused = True
    db.session.commit()
    assert "state-paused" in client.get("/marketplace").get_data(as_text=True)
    menu = client.get(f"/outlets/{world['a'].outlet_id}").get_data(as_text=True)
    for text in ["Burgers", "Sides", "Rs 500", "Available", "Unavailable", "Gone Wrap"]:
        assert text in menu
    res = client.get("/search?q=bur").get_data(as_text=True)
    assert "Burger" in res and "Tea" not in res
    assert "Paratha" not in client.get("/search?q=para").get_data(as_text=True)  # closed outlet


def test_sick_food_section(client, world):
    login(client, world["users"]["student"])
    page = client.get("/sick-food").get_data(as_text=True)
    assert "Soup" in page and "Burger" not in page and "not medical treatment" in page
    page = client.get(f"/sick-food?outlet={world['b'].outlet_id}").get_data(as_text=True)
    assert "Soup" not in page


def test_removed_item_keeps_past_orders(client, world):
    order = completed_pickup(client, world)
    login(client, world["users"]["vendor"])
    client.post(f"/vendor/menu/{world['items']['burger'].item_id}/remove")
    assert db.session.get(MenuItem, world["items"]["burger"].item_id).is_removed
    login(client, world["users"]["student"])
    assert "Burger" in client.get(f"/orders/{order.reference}").get_data(as_text=True)
    assert "Burger" not in client.get(f"/outlets/{world['a'].outlet_id}").get_data(as_text=True).split("Reviews")[0]


def test_vendor_menu_hours_and_pause(client, world):
    login(client, world["users"]["vendor"])
    client.post("/vendor/menu", data={"name": "Khichdi", "category": "Light Meals", "price": "300",
                                      "is_available": "on", "is_sick_food": "on"})
    item = MenuItem.query.filter_by(name="Khichdi").one()
    assert item.outlet_id == world["a"].outlet_id and item.is_sick_food
    client.post(f"/vendor/menu/{item.item_id}/edit", data={"name": "Daal Khichdi", "category": "Light Meals",
                                                           "price": "320", "is_available": "on"})
    item = db.session.get(MenuItem, item.item_id)
    assert item.name == "Daal Khichdi" and item.price == Decimal("320.00") and not item.is_sick_food
    client.post(f"/vendor/menu/{item.item_id}/availability")
    assert not db.session.get(MenuItem, item.item_id).is_available
    client.post("/vendor/outlet", data={"opens_at": "10:00", "closes_at": "13:00"})
    assert world["a"].state == "Closed"
    client.post("/vendor/outlet", data={"opens_at": "10:00", "closes_at": "22:00"})
    client.post("/vendor/outlet/pause")
    assert db.session.get(Outlet, world["a"].outlet_id).state == "Paused"


# ---- Administration -------------------------------------------------------------------

def test_admin_creates_outlet_and_staff_accounts(client, world):
    login(client, world["users"]["admin"])
    r = client.post("/admin/outlets", data={"name": "Alpha Grill", "opens_at": "09:00", "closes_at": "22:00",
                                            "delivery_charge": "20"})
    assert "already exists" in r.get_data(as_text=True)
    client.post("/admin/outlets", data={"name": "Gamma Kitchen", "location": "Gate", "opens_at": "09:00",
                                        "closes_at": "22:00", "delivery_charge": "25"})
    outlet = Outlet.query.filter_by(name="Gamma Kitchen").one()
    client.post("/admin/accounts", data={"role": "vendor", "outlet_id": outlet.outlet_id, "name": "Gamma Vendor",
                                         "email": "gv@demo.local", "phone": "03001230000", "password": "vendorpass"})
    client.post("/admin/accounts", data={"role": "rider", "outlet_id": outlet.outlet_id, "name": "Gamma Rider",
                                         "email": "gr@demo.local", "phone": "03001230001", "password": "riderpass"})
    r = client.post("/admin/accounts", data={"role": "admin", "outlet_id": outlet.outlet_id, "name": "X",
                                             "email": "x@demo.local", "phone": "03001230002", "password": "password1"})
    assert "Choose a valid role." in r.get_data(as_text=True)
    vendor = User.query.filter_by(email="gv@demo.local").one()
    assert vendor.role == "vendor" and vendor.outlet_id == outlet.outlet_id
    client.post("/signout")
    r = client.post("/signin", data={"email": "gv@demo.local", "password": "vendorpass"})
    assert r.headers["Location"].endswith("/vendor/")


def test_admin_deactivates_and_reactivates(client, world):
    login(client, world["users"]["admin"])
    rider = world["users"]["rider"]
    client.post(f"/admin/accounts/{rider.user_id}/active")
    rider = db.session.get(User, rider.user_id)
    assert not rider.is_active and not rider.is_available
    r = client.post(f"/admin/accounts/{world['users']['admin'].user_id}/active", follow_redirects=True)
    assert "cannot deactivate your own account" in r.get_data(as_text=True)
    client.post("/signout")
    r = client.post("/signin", data={"email": rider.email, "password": PASSWORD})
    assert "deactivated" in r.get_data(as_text=True)
    login(client, world["users"]["admin"])
    client.post(f"/admin/accounts/{rider.user_id}/active")
    assert db.session.get(User, rider.user_id).is_active


def test_admin_order_list_filters_and_dashboard(client, world):
    order = completed_pickup(client, world)
    login(client, world["users"]["student"])
    add(client, world["items"]["tea"])
    place(client, fulfilment="pickup")
    login(client, world["users"]["admin"])
    page = client.get(f"/admin/orders?outlet={world['a'].outlet_id}").get_data(as_text=True)
    assert order.reference in page and latest_order().reference not in page
    page = client.get("/admin/orders?status=Pending").get_data(as_text=True)
    assert latest_order().reference in page and order.reference not in page
    page = client.get("/admin/orders?date=2026-12-08").get_data(as_text=True)
    assert "No orders match" in page
    dash = client.get("/admin/").get_data(as_text=True)
    assert ">2<" in dash.replace(" ", "")
    assert client.get(f"/admin/orders/{order.reference}").status_code == 200


def test_hidden_outlet_not_listed(client, world):
    login(client, world["users"]["admin"])
    client.post(f"/admin/outlets/{world['b'].outlet_id}/active")
    login(client, world["users"]["student"])
    assert "Beta Cafe" not in client.get("/marketplace").get_data(as_text=True)
    assert client.get(f"/outlets/{world['b'].outlet_id}").status_code == 404
