"""Sample order history for demos and the presentation: `flask seed-sample`.

Adds students, extra riders and about two weeks of orders on top of the demo outlets, with
deliveries, complaints, refunds, outlet credit and reviews. Every order follows a legal path
through TRANSITIONS (Figure 10) and gets one order_status_history row per change, so the data
looks exactly like data the app itself would have produced. The random seed is fixed, so the
same data is generated every time.
"""
import random
from datetime import timedelta
from decimal import Decimal

from .extensions import db
from .models import (ACCEPTED, ARRIVED, CANCELLED, COMPLAINT_OPEN, COMPLAINT_REJECTED, COMPLAINT_RESOLVED,
                     COMPLAINT_REVIEW, COMPLETED, DELIVERED, FAILED_DELIVERY, OUT_FOR_DELIVERY, PENDING,
                     PICKED_UP, PREPARING, READY, REJECTED, USER_CLASSES, Administrator, Complaint, CreditBalance,
                     Delivery, DeliveryStaff, MenuItem, Order, OrderItem, Outlet, Refund, Review, StatusChange,
                     Student, User, Vendor)
from .services.orders import FAILURE_REASONS, _new_reference
from .timeutil import now

STUDENTS = [
    ("Ayesha Khan", "2024101"), ("Hamza Tariq", "2024102"), ("Fatima Noor", "2024103"),
    ("Ali Raza", "2024104"), ("Zara Ahmed", "2024105"), ("Usman Javed", "2024106"),
    ("Mahnoor Iqbal", "2024107"), ("Saad Malik", "2024108"), ("Hira Shah", "2024109"),
    ("Bilal Hussain", "2024110"),
]
RIDERS = [  # outlets that had no rider (or only one) in the demo data
    ("Usman Rider", "rider.ayaan@demo.local", "03000000009", "Ayaan Gardens"),
    ("Ali Rider", "rider.gikcafe@demo.local", "03000000010", "GIKCafe"),
    ("Zain Rider", "rider2.raju@demo.local", "03000000011", "Raju Restaurant"),
]
DROP_OFFS = ["Hostel 1, Room 112", "Hostel 3, Room 204", "Hostel 4, common room", "Hostel 6, Room 318",
             "Hostel 9, gate", "Hostel 11, Room 021", "FCSE, ground floor lobby", "FES, main entrance",
             "Library, front steps", "Girls Hostel, reception"]
INSTRUCTIONS = ["Less spicy please", "Extra raita", "No onions", "Sauce on the side", "Well done", None, None, None]
REJECT_REASONS = ["Kitchen closing early tonight", "Item ran out after the order was placed",
                  "Too many orders right now, please try again in 30 minutes"]
REVIEWS = {
    5: ["Hot and on time. Will order again.", "Best biryani on campus.", "Rider was very polite.",
        "Packed well, nothing spilled.", None],
    4: ["Good food, delivery took a bit longer than shown.", "Tasty, portion could be bigger.", None],
    3: ["Food was fine but arrived lukewarm.", "Okay, a little too salty."],
    2: ["Took almost an hour."],
}


class _Builder:
    def __init__(self, password):
        self.rng = random.Random(42)
        self.password = password
        self.outlets = {o.name: o for o in Outlet.query.all()}
        self.vendors = {u.outlet_id: u for u in Vendor.query.all()}
        self.admin = Administrator.query.first()
        self.items = {}
        for item in MenuItem.query.filter_by(is_removed=False).all():
            self.items.setdefault(item.outlet_id, []).append(item)
        self.finished = []   # (order, finished_at) for complaints and reviews

    # --- people -------------------------------------------------------------
    def add_people(self):
        for name, email, phone, outlet_name in RIDERS:
            self._user(name=name, email=email, phone=phone, role="rider",
                       outlet_id=self.outlets[outlet_name].outlet_id, is_available=True)
        self.students = []
        for i, (name, reg) in enumerate(STUDENTS):
            self.students.append(self._user(name=name, email=f"u{reg}@giki.edu.pk", phone=f"0301123450{i}",
                                             role="student", reg_no=reg))
        db.session.flush()
        self.riders = {}
        for r in DeliveryStaff.query.all():
            self.riders.setdefault(r.outlet_id, []).append(r)

    def _user(self, role, **kw):
        u = USER_CLASSES[role](**kw)
        u.set_password(self.password)
        db.session.add(u)
        return u

    # --- one order ----------------------------------------------------------
    def order(self, student, outlet, placed, fulfilment, scheduled=None, credit=Decimal("0")):
        picks = self.rng.sample(self.items[outlet.outlet_id], k=self.rng.randint(1, 3))
        order = Order(reference=_new_reference(), student_id=student.user_id, outlet_id=outlet.outlet_id,
                      fulfilment=fulfilment, status=PENDING, placed_at=placed, updated_at=placed,
                      scheduled_for=scheduled)
        if fulfilment == "delivery":
            order.drop_off = self.rng.choice(DROP_OFFS)
            order.contact_phone = student.phone
        subtotal = Decimal("0")
        for item in picks:
            qty = self.rng.choice([1, 1, 1, 2, 2, 3])
            order.items.append(OrderItem(item_id=item.item_id, item_name=item.name, unit_price=item.price,
                                         quantity=qty, instruction=self.rng.choice(INSTRUCTIONS)))
            subtotal += Decimal(item.price) * qty
        charge = Decimal(outlet.delivery_charge) if fulfilment == "delivery" else Decimal("0")
        credit = min(credit, subtotal + charge)
        order.subtotal, order.delivery_charge, order.credit_applied = subtotal, charge, credit
        order.total = subtotal + charge - credit
        db.session.add(order)
        self._log(order, PENDING, student, placed)
        return order

    def _log(self, order, status, user, at, note=None):
        order.status = status
        order.updated_at = at
        db.session.add(StatusChange(order=order, status=status, changed_by=user.user_id,
                                          changed_at=at, note=note))

    # --- paths through the state machine ------------------------------------
    def kitchen(self, order, t, upto=READY):
        """Pending -> Accepted -> Preparing -> Ready. Returns the time of the last step."""
        vendor = self.vendors[order.outlet_id]
        order.prep_minutes = self.rng.choice([15, 20, 25, 30])
        t += timedelta(minutes=self.rng.randint(1, 4))
        self._log(order, ACCEPTED, vendor, t, note=f"Ready in about {order.prep_minutes} min")
        if upto == ACCEPTED:
            return t
        t += timedelta(minutes=self.rng.randint(2, 6))
        self._log(order, PREPARING, vendor, t)
        if upto == PREPARING:
            return t
        t += timedelta(minutes=order.prep_minutes)
        self._log(order, READY, vendor, t)
        return t

    def assign(self, order, t, decline_first=False):
        riders = self.riders[order.outlet_id]
        if decline_first and len(riders) > 1:
            first = riders[1]
            db.session.add(Delivery(order=order, rider_id=first.user_id, response="declined",
                                    assigned_at=t, responded_at=t + timedelta(minutes=2)))
            t += timedelta(minutes=3)
        rider = riders[0]
        d = Delivery(order=order, rider_id=rider.user_id, response="accepted", assigned_at=t,
                     responded_at=t + timedelta(minutes=1))
        db.session.add(d)
        return d, rider

    def ride(self, order, d, rider, t, end=DELIVERED, optional_steps=True):
        t += timedelta(minutes=self.rng.randint(2, 6))
        self._log(order, PICKED_UP, rider, t)
        d.picked_up_at = t
        if optional_steps:
            t += timedelta(minutes=self.rng.randint(1, 3))
            self._log(order, OUT_FOR_DELIVERY, rider, t)
            if end == OUT_FOR_DELIVERY:
                return t
            t += timedelta(minutes=self.rng.randint(5, 12))
            self._log(order, ARRIVED, rider, t)
        if end == PICKED_UP:
            return t
        if end == FAILED_DELIVERY:
            t += timedelta(minutes=self.rng.randint(11, 15))   # BR-09: waited 10 minutes, called twice
            reason = FAILURE_REASONS["no_answer"] + ": waited 10 min, called twice, no answer"
            self._log(order, FAILED_DELIVERY, rider, t, note=reason)
            d.failure_reason = reason
        else:
            t += timedelta(minutes=self.rng.randint(1, 4))
            self._log(order, DELIVERED, rider, t)
            d.delivered_at = t
        return t

    def complete(self, outcome, student, outlet, placed, credit=Decimal("0")):
        """Build one finished order. Returns the order."""
        vendor = self.vendors[outlet.outlet_id]
        if outcome == "completed":
            order = self.order(student, outlet, placed, "pickup")
            t = self.kitchen(order, placed)
            t += timedelta(minutes=self.rng.randint(3, 15))
            self._log(order, COMPLETED, vendor, t)
        elif outcome in ("delivered", "failed"):
            order = self.order(student, outlet, placed, "delivery", credit=credit)
            t = self.kitchen(order, placed, upto=PREPARING)
            d, rider = self.assign(order, t + timedelta(minutes=2), decline_first=self.rng.random() < 0.5)
            t = self.kitchen_ready(order, t)
            t = self.ride(order, d, rider, t, end=DELIVERED if outcome == "delivered" else FAILED_DELIVERY,
                          optional_steps=self.rng.random() < 0.7)
        elif outcome == "switched":   # BR-07: no rider free, vendor switches to pickup
            order = self.order(student, outlet, placed, "delivery")
            t = self.kitchen(order, placed, upto=ACCEPTED)
            order.fulfilment, order.switched_to_pickup = "pickup", True
            order.delivery_charge = Decimal("0")
            order.total = order.subtotal - order.credit_applied
            t += timedelta(minutes=1)
            self._log(order, ACCEPTED, vendor, t,
                      note="Switched to pickup: no rider available. Delivery charge removed.")
            t += timedelta(minutes=3)
            self._log(order, PREPARING, vendor, t)
            t += timedelta(minutes=order.prep_minutes)
            self._log(order, READY, vendor, t)
            t += timedelta(minutes=self.rng.randint(5, 20))
            self._log(order, COMPLETED, vendor, t)
        elif outcome == "cancelled":   # BR-04: only while Pending
            order = self.order(student, outlet, placed, self.rng.choice(["pickup", "delivery"]))
            t = placed + timedelta(minutes=self.rng.randint(1, 3))
            self._log(order, CANCELLED, student, t)
            return order
        elif outcome == "rejected":
            order = self.order(student, outlet, placed, self.rng.choice(["pickup", "delivery"]))
            reason = self.rng.choice(REJECT_REASONS)
            t = placed + timedelta(minutes=self.rng.randint(1, 4))
            order.reject_reason = reason
            self._log(order, REJECTED, vendor, t, note=reason)
            return order
        self.finished.append((order, t))
        return order

    def kitchen_ready(self, order, t):
        t += timedelta(minutes=order.prep_minutes)
        self._log(order, READY, self.vendors[order.outlet_id], t)
        return t

    # --- history --------------------------------------------------------------
    def history(self, days=13):
        outcomes = (["delivered"] * 9 + ["completed"] * 5 + ["switched"] * 2 + ["cancelled"] * 2
                    + ["rejected"] * 1 + ["failed"] * 1)
        outlets = list(self.outlets.values())
        today = now().replace(hour=0, minute=0, second=0)
        for day in range(days, 0, -1):
            for _ in range(self.rng.randint(2, 4)):
                placed = today - timedelta(days=day) + timedelta(hours=self.rng.randint(13, 21),
                                                                  minutes=self.rng.randint(0, 59))
                self.complete(self.rng.choice(outcomes), self.rng.choice(self.students),
                              self.rng.choice(outlets), placed)
        # One scheduled order (BR-03: at least 30 minutes ahead, same day).
        placed = today - timedelta(days=4) + timedelta(hours=14)
        order = self.order(self.students[2], self.outlets["GIKCafe"], placed, "pickup",
                           scheduled=placed + timedelta(hours=2))
        t = self.kitchen(order, placed + timedelta(hours=1, minutes=30))
        t += timedelta(minutes=10)
        self._log(order, COMPLETED, self.vendors[order.outlet_id], t)
        self.finished.append((order, t))

    def live_orders(self):
        """Orders still in progress, so the vendor and rider dashboards are not empty."""
        t0 = now()
        raju, spicy, ayaan, cafe = (self.outlets[n] for n in
                                    ("Raju Restaurant", "Hot & Spicy", "Ayaan Gardens", "GIKCafe"))
        s = self.students
        self.order(s[0], raju, t0 - timedelta(minutes=2), "delivery")                     # Pending
        self.order(s[1], spicy, t0 - timedelta(minutes=4), "pickup")                      # Pending
        o = self.order(s[3], ayaan, t0 - timedelta(minutes=12), "delivery")
        self.kitchen(o, o.placed_at, upto=ACCEPTED)                                        # Accepted
        o = self.order(s[4], raju, t0 - timedelta(minutes=18), "pickup")
        self.kitchen(o, o.placed_at, upto=PREPARING)                                       # Preparing
        o = self.order(s[5], cafe, t0 - timedelta(minutes=35), "pickup")
        self.kitchen(o, o.placed_at)                                                       # Ready (pickup)
        o = self.order(s[6], ayaan, t0 - timedelta(minutes=40), "delivery")
        t = self.kitchen(o, o.placed_at)
        db.session.add(Delivery(order=o, rider_id=self.riders[o.outlet_id][0].user_id,
                                response="pending", assigned_at=t + timedelta(minutes=1)))  # waiting for rider
        o = self.order(s[7], raju, t0 - timedelta(minutes=45), "delivery")
        t = self.kitchen(o, o.placed_at, upto=PREPARING)
        d, rider = self.assign(o, t + timedelta(minutes=1))
        t = self.kitchen_ready(o, t)
        self.ride(o, d, rider, t, end=PICKED_UP, optional_steps=False)                     # Picked Up
        o = self.order(s[8], spicy, t0 - timedelta(minutes=50), "delivery")
        t = self.kitchen(o, o.placed_at, upto=PREPARING)
        d, rider = self.assign(o, t + timedelta(minutes=1))
        t = self.kitchen_ready(o, t)
        self.ride(o, d, rider, t, end=OUT_FOR_DELIVERY)                                    # Out for Delivery

    # --- complaints, refunds, credit, reviews -----------------------------------
    def complaints(self):
        """One of each kind (BR-10, BR-11). Submitted within 24 h of the final status."""
        done = sorted(self.finished, key=lambda pair: pair[1])
        delivered = [p for p in done if p[0].status == DELIVERED]
        completed = [p for p in done if p[0].status == COMPLETED]
        failed = [p for p in done if p[0].status == FAILED_DELIVERY]
        used = set()

        def pick(pool, index):
            for order, at in pool[index:] + pool[:index]:
                if order.order_id not in used:
                    used.add(order.order_id)
                    return order, at
            return None, None

        plans = [
            (delivered, 1, "Missing item", "The raita and one naan were missing from the bag.", "credit"),
            (completed, 2, "Food quality or hygiene", "The chicken was undercooked in the middle.", "cash"),
            (delivered, 4, "Late delivery", "Order arrived 50 minutes after the time shown.", "none"),
            (failed or delivered, 0, "Payment dispute", "I was in the hostel the whole time. Nobody called me.",
             "reject"),
            (delivered, -3, "Wrong item", "Got chicken tikka instead of seekh kebab.", "review"),
            (delivered, -1, "Missing item", "Fries were missing.", "open"),
        ]
        credit_case = None
        for pool, index, category, text, outcome in plans:
            order, finished_at = pick(pool, index)
            if order is None:
                continue
            vendor = self.vendors[order.outlet_id]
            submitted = finished_at + timedelta(hours=self.rng.randint(1, 6))
            asked = None if outcome in ("none", "reject") else min(Decimal("250"), order.total)
            c = Complaint(order_id=order.order_id, student_id=order.student_id, category=category,
                          description=text, requested_refund=asked, status=COMPLAINT_OPEN,
                          submitted_at=submitted, updated_at=submitted)
            db.session.add(c)
            if outcome == "open":
                continue
            c.vendor_response = "Sorry about this. We have spoken to the kitchen staff."
            decided = submitted + timedelta(hours=self.rng.randint(2, 20))
            c.status, c.updated_at = COMPLAINT_REVIEW, decided
            if outcome == "review":
                continue
            c.decided_at = decided
            if outcome == "reject":
                c.status = COMPLAINT_REJECTED
                c.admin_response = "The rider's call log shows two calls and a 12-minute wait (BR-09)."
                continue
            c.status = COMPLAINT_RESOLVED
            if outcome == "none":
                c.admin_response = "Apologies for the delay. The outlet has been reminded of its prep times."
                continue
            c.admin_response = "Refund approved for the missing or spoiled items."
            db.session.add(Refund(complaint=c, amount=asked, method=outcome, is_paid=(outcome == "cash"),
                                  approved_by=self.admin.user_id, approved_at=decided))
            if outcome == "credit":
                credit_case = (order, asked, decided)
        db.session.flush()

        if credit_case:   # Credit goes into the balance, and part of it is spent on a later order.
            order, amount, decided = credit_case
            student = db.session.get(Student, order.student_id)
            outlet = db.session.get(Outlet, order.outlet_id)
            spent = Decimal("0")
            later = (decided + timedelta(days=1)).replace(hour=19, minute=10)
            if later < now() - timedelta(hours=6):
                spent = self.complete("delivered", student, outlet, later,
                                      credit=min(Decimal("150"), amount)).credit_applied
            db.session.add(CreditBalance(student_id=student.user_id, outlet_id=outlet.outlet_id,
                                         balance=amount - spent))

    def reviews(self):
        """BR-14: once per Delivered or Completed order. One abusive review is hidden by the admin."""
        rateable = [(o, at) for o, at in self.finished if o.status in (DELIVERED, COMPLETED)]
        hidden_done = False
        for order, finished_at in rateable:
            if self.rng.random() > 0.6:
                continue
            rating = self.rng.choice([5, 5, 5, 4, 4, 4, 3, 2])
            review = Review(order_id=order.order_id, outlet_id=order.outlet_id, rating=rating,
                            comment=self.rng.choice(REVIEWS[rating]),
                            created_at=finished_at + timedelta(minutes=self.rng.randint(10, 300)))
            if not hidden_done and rating == 2:
                review.comment, review.is_hidden, hidden_done = "Worst food ever, these people are useless!!", True, True
            db.session.add(review)


def populate(password):
    """Adds the sample data. Returns a summary string."""
    b = _Builder(password)
    b.add_people()
    b.history()
    db.session.flush()
    b.complaints()
    b.live_orders()
    b.reviews()
    db.session.commit()
    return (f"Added {len(STUDENTS)} students, {len(RIDERS)} riders, {Order.query.count()} orders, "
            f"{Complaint.query.count()} complaints, {Refund.query.count()} refunds and "
            f"{Review.query.count()} reviews.")


def already_loaded():
    return User.query.filter_by(email=f"u{STUDENTS[0][1]}@giki.edu.pk").first() is not None
