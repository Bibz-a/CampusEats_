"""Data model from SRS Section 7.4 (data dictionary)."""
import re
from datetime import time
from decimal import Decimal

from flask_login import UserMixin
from sqlalchemy import CheckConstraint, func
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db
from .timeutil import now

IMAGE_NAME = re.compile(r"[a-z0-9_-]{1,60}\.(jpg|jpeg|png|webp)")

# --- Order statuses (Table 1) ---------------------------------------------
PENDING = "Pending"
ACCEPTED = "Accepted"
REJECTED = "Rejected"
CANCELLED = "Cancelled"
PREPARING = "Preparing"
READY = "Ready"
PICKED_UP = "Picked Up"
OUT_FOR_DELIVERY = "Out for Delivery"
ARRIVED = "Arrived"
DELIVERED = "Delivered"
COMPLETED = "Completed"
FAILED_DELIVERY = "Failed Delivery"
MISSED = "Missed"  # not accepted by the outlet in time; set by the system, not a person

ORDER_STATUSES = [PENDING, ACCEPTED, REJECTED, CANCELLED, PREPARING, READY,
                  PICKED_UP, OUT_FOR_DELIVERY, ARRIVED, DELIVERED, COMPLETED, FAILED_DELIVERY, MISSED]
FINAL_STATUSES = {REJECTED, CANCELLED, DELIVERED, COMPLETED, FAILED_DELIVERY, MISSED}
RIDER_ACTIVE_STATUSES = {PICKED_UP, OUT_FOR_DELIVERY, ARRIVED}
COMPLAINABLE_STATUSES = {DELIVERED, COMPLETED, FAILED_DELIVERY}
RATEABLE_STATUSES = {DELIVERED, COMPLETED}

ROLES = ("student", "vendor", "rider", "admin")

COMPLAINT_CATEGORIES = ["Missing item", "Wrong item", "Late delivery",
                        "Food quality or hygiene", "Payment dispute", "Other"]
COMPLAINT_OPEN = "Open"
COMPLAINT_REVIEW = "Under Review"
COMPLAINT_RESOLVED = "Resolved"
COMPLAINT_REJECTED = "Rejected"
COMPLAINT_STATUSES = [COMPLAINT_OPEN, COMPLAINT_REVIEW, COMPLAINT_RESOLVED, COMPLAINT_REJECTED]

MONEY = db.Numeric(8, 2)


def _quoted(values):
    return ", ".join("'%s'" % v for v in values)


class User(UserMixin, db.Model):
    """What every account has. Abstract: each account is one of the four classes below.

    All four share the users table; the role column says which class a row is."""
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN (%s)" % _quoted(ROLES), name="ck_users_role"),)
    # with_polymorphic loads the subclasses' columns in the same query.
    __mapper_args__ = {"polymorphic_on": "role", "polymorphic_abstract": True, "with_polymorphic": "*"}

    user_id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), nullable=False, unique=True, index=True)
    phone = db.Column(db.String(15), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(10), nullable=False)
    # The outlet that employs a vendor or rider; empty for students and administrators.
    outlet_id = db.Column(db.Integer, db.ForeignKey("outlets.outlet_id"))
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=now)

    outlet = db.relationship("Outlet", back_populates="staff")

    def get_id(self):
        return str(self.user_id)

    def set_password(self, password):
        # NFR-SEC-03: salted hash from Werkzeug.
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    @property
    def role_label(self):
        return {"student": "Student", "vendor": "Vendor",
                "rider": "Rider", "admin": "Administrator"}[self.role]


class Student(User):
    __mapper_args__ = {"polymorphic_identity": "student"}

    reg_no = db.Column(db.String(10), unique=True)


class Vendor(User):
    __mapper_args__ = {"polymorphic_identity": "vendor"}


class DeliveryStaff(User):
    __mapper_args__ = {"polymorphic_identity": "rider"}

    is_available = db.Column(db.Boolean, nullable=False, default=False)


class Administrator(User):
    __mapper_args__ = {"polymorphic_identity": "admin"}


USER_CLASSES = {"student": Student, "vendor": Vendor, "rider": DeliveryStaff, "admin": Administrator}


class Outlet(db.Model):
    __tablename__ = "outlets"
    __table_args__ = (CheckConstraint("delivery_charge >= 0", name="ck_outlet_charge"),)

    outlet_id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False, unique=True)
    location = db.Column(db.String(120))
    opens_at = db.Column(db.Time, nullable=False)
    closes_at = db.Column(db.Time, nullable=False)
    is_paused = db.Column(db.Boolean, nullable=False, default=False)
    delivery_charge = db.Column(db.Numeric(6, 2), nullable=False, default=0)
    is_active = db.Column(db.Boolean, nullable=False, default=True)

    staff = db.relationship("User", back_populates="outlet")
    menu_items = db.relationship("MenuItem", back_populates="outlet", order_by="MenuItem.name")
    offers = db.relationship("Offer", back_populates="outlet")

    def is_within_hours(self, t: time) -> bool:
        if self.opens_at == self.closes_at:
            return True  # open all day
        if self.opens_at < self.closes_at:
            return self.opens_at <= t < self.closes_at
        # Closes after midnight, e.g. 18:00 - 02:00.
        return t >= self.opens_at or t < self.closes_at

    def is_open_now(self) -> bool:
        return self.is_active and self.is_within_hours(now().time())

    @property
    def state(self):
        """FR-MKT-04: Open, Closed or Paused at the current time."""
        if not self.is_open_now():
            return "Closed"
        return "Paused" if self.is_paused else "Open"

    @property
    def hours_label(self):
        if self.opens_at == self.closes_at:
            return "Open 24 hours"
        return f"{self.opens_at:%H:%M}–{self.closes_at:%H:%M}"

    @property
    def accepts_orders(self):
        return self.state == "Open"

    @property
    def riders(self):
        return [u for u in self.staff if u.role == "rider" and u.is_active]

    def rating_summary(self):
        avg, count = (db.session.query(func.avg(Review.rating), func.count(Review.review_id))
                      .filter(Review.outlet_id == self.outlet_id, Review.is_hidden.is_(False)).one())
        return (round(float(avg), 1) if avg is not None else None), count

    def active_offers(self):
        today = now().date()
        return [o for o in self.offers if o.is_active and o.starts_on <= today <= o.ends_on]


class MenuItem(db.Model):
    __tablename__ = "menu_items"
    __table_args__ = (CheckConstraint("price > 0", name="ck_item_price"),)

    item_id = db.Column(db.Integer, primary_key=True)
    outlet_id = db.Column(db.Integer, db.ForeignKey("outlets.outlet_id"), nullable=False, index=True)
    name = db.Column(db.String(80), nullable=False)
    description = db.Column(db.String(255))
    category = db.Column(db.String(40), nullable=False)
    price = db.Column(db.Numeric(7, 2), nullable=False)
    is_available = db.Column(db.Boolean, nullable=False, default=True)
    is_sick_food = db.Column(db.Boolean, nullable=False, default=False)
    is_removed = db.Column(db.Boolean, nullable=False, default=False)
    # Photo file under static/img/food/ (None: a placeholder is drawn).
    image = db.Column(db.String(80))

    outlet = db.relationship("Outlet", back_populates="menu_items")
    specials = db.relationship("Offer", back_populates="item")

    @property
    def has_photo(self):
        return bool(self.image and IMAGE_NAME.fullmatch(self.image))

    @property
    def image_url(self):
        """URL of the dish photo: one a vendor uploaded, or one bundled in static/img/food."""
        if not self.has_photo:
            return None
        from flask import url_for
        if self.image.startswith("u-"):
            return url_for("media_food", name=self.image)
        return url_for("static", filename="img/food/" + self.image)

    @property
    def special(self):
        """The running item offer with the lowest price below the menu price, if any."""
        running = [o for o in self.specials if o.is_running and o.special_price is not None
                   and o.special_price < self.price]
        return min(running, key=lambda o: o.special_price) if running else None

    @property
    def current_price(self):
        """What a student pays right now: the special price while one runs, else the menu price."""
        special = self.special
        return special.special_price if special else self.price

    @property
    def percent_off(self):
        special = self.special
        if not special:
            return 0
        return int(round((1 - special.special_price / self.price) * 100))


class Order(db.Model):
    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint("fulfilment IN ('pickup', 'delivery')", name="ck_order_fulfilment"),
        CheckConstraint("status IN (%s)" % _quoted(ORDER_STATUSES), name="ck_order_status"),
        CheckConstraint("subtotal >= 0 AND delivery_charge >= 0 AND credit_applied >= 0 AND total >= 0",
                        name="ck_order_amounts"),
        CheckConstraint("prep_minutes IS NULL OR prep_minutes > 0", name="ck_order_prep"),
    )

    order_id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(12), nullable=False, unique=True, index=True)
    student_id = db.Column(db.Integer, db.ForeignKey("users.user_id"), nullable=False, index=True)
    outlet_id = db.Column(db.Integer, db.ForeignKey("outlets.outlet_id"), nullable=False, index=True)
    fulfilment = db.Column(db.String(10), nullable=False)
    drop_off = db.Column(db.String(120))
    contact_phone = db.Column(db.String(15))
    scheduled_for = db.Column(db.DateTime)
    status = db.Column(db.String(20), nullable=False, default=PENDING)
    prep_minutes = db.Column(db.Integer)
    reject_reason = db.Column(db.String(200))
    switched_to_pickup = db.Column(db.Boolean, nullable=False, default=False)
    # One-time checkout token: a repeated "Place order" finds the existing order (NFR-REL-02).
    checkout_token = db.Column(db.String(64), unique=True)
    subtotal = db.Column(MONEY, nullable=False, default=0)
    delivery_charge = db.Column(MONEY, nullable=False, default=0)
    credit_applied = db.Column(MONEY, nullable=False, default=0)
    total = db.Column(MONEY, nullable=False, default=0)
    placed_at = db.Column(db.DateTime, nullable=False, default=now)
    updated_at = db.Column(db.DateTime, nullable=False, default=now)

    student = db.relationship("Student", foreign_keys=[student_id])
    outlet = db.relationship("Outlet")
    items = db.relationship("OrderItem", back_populates="order", cascade="all, delete-orphan")
    history = db.relationship("StatusChange", back_populates="order",
                              order_by="StatusChange.history_id", cascade="all, delete-orphan")
    deliveries = db.relationship("Delivery", back_populates="order", order_by="Delivery.delivery_id")
    complaint = db.relationship("Complaint", back_populates="order", uselist=False)
    review = db.relationship("Review", back_populates="order", uselist=False)

    @property
    def is_final(self):
        return self.status in FINAL_STATUSES

    @property
    def is_delivery(self):
        return self.fulfilment == "delivery"

    @property
    def current_delivery(self):
        """The latest assignment that the rider has not declined."""
        for d in reversed(self.deliveries):
            if d.response != "declined":
                return d
        return None

    def status_time(self, status):
        times = [h.changed_at for h in self.history if h.status == status]
        return times[-1] if times else None

    @property
    def final_at(self):
        return self.status_time(self.status) if self.is_final else None

    @property
    def amount_paid(self):
        """What the student paid for the order: cash total plus any credit used.
        No delivery charge is collected for a failed delivery (BR-09)."""
        paid = Decimal(self.total) + Decimal(self.credit_applied)
        if self.status == FAILED_DELIVERY:
            paid -= Decimal(self.delivery_charge)
        return max(paid, Decimal("0"))

    @property
    def payment_label(self):
        if Decimal(self.credit_applied or 0) > 0 and Decimal(self.total) <= 0:
            return "Paid in full with refund credit"
        return "Cash on delivery" if self.is_delivery else "Cash at the counter"


class OrderItem(db.Model):
    __tablename__ = "order_items"
    __table_args__ = (CheckConstraint("quantity > 0", name="ck_order_item_qty"),)

    order_item_id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.order_id"), nullable=False, index=True)
    item_id = db.Column(db.Integer, db.ForeignKey("menu_items.item_id"), nullable=False)
    item_name = db.Column(db.String(80), nullable=False)
    unit_price = db.Column(db.Numeric(7, 2), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    instruction = db.Column(db.String(200))

    order = db.relationship("Order", back_populates="items")
    menu_item = db.relationship("MenuItem")

    @property
    def line_total(self):
        return Decimal(self.unit_price) * self.quantity


class StatusChange(db.Model):
    __tablename__ = "order_status_history"

    history_id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.order_id"), nullable=False, index=True)
    status = db.Column(db.String(20), nullable=False)
    note = db.Column(db.String(200))
    changed_at = db.Column(db.DateTime, nullable=False, default=now)
    # Empty when the system made the change (an order Missed because nobody accepted it).
    changed_by = db.Column(db.Integer, db.ForeignKey("users.user_id"))

    order = db.relationship("Order", back_populates="history")
    user = db.relationship("User")


class Delivery(db.Model):
    __tablename__ = "deliveries"
    __table_args__ = (CheckConstraint("response IN ('pending', 'accepted', 'declined')",
                                      name="ck_delivery_response"),)

    delivery_id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.order_id"), nullable=False, index=True)
    rider_id = db.Column(db.Integer, db.ForeignKey("users.user_id"), nullable=False, index=True)
    response = db.Column(db.String(10), nullable=False, default="pending")
    assigned_at = db.Column(db.DateTime, nullable=False, default=now)
    responded_at = db.Column(db.DateTime)
    picked_up_at = db.Column(db.DateTime)
    delivered_at = db.Column(db.DateTime)
    failure_reason = db.Column(db.String(200))

    order = db.relationship("Order", back_populates="deliveries")
    rider = db.relationship("DeliveryStaff")


class Complaint(db.Model):
    __tablename__ = "complaints"
    __table_args__ = (
        CheckConstraint("status IN (%s)" % _quoted(COMPLAINT_STATUSES), name="ck_complaint_status"),
        CheckConstraint("requested_refund IS NULL OR requested_refund >= 0", name="ck_complaint_refund"),
    )

    complaint_id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.order_id"), nullable=False, unique=True)
    student_id = db.Column(db.Integer, db.ForeignKey("users.user_id"), nullable=False, index=True)
    category = db.Column(db.String(30), nullable=False)
    description = db.Column(db.Text, nullable=False)
    requested_refund = db.Column(MONEY)
    status = db.Column(db.String(15), nullable=False, default=COMPLAINT_OPEN)
    vendor_response = db.Column(db.Text)
    admin_response = db.Column(db.Text)
    submitted_at = db.Column(db.DateTime, nullable=False, default=now)
    decided_at = db.Column(db.DateTime)
    updated_at = db.Column(db.DateTime, nullable=False, default=now)

    order = db.relationship("Order", back_populates="complaint")
    student = db.relationship("Student")
    refund = db.relationship("Refund", back_populates="complaint", uselist=False)


class Refund(db.Model):
    __tablename__ = "refunds"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_refund_amount"),
        CheckConstraint("method IN ('cash', 'credit')", name="ck_refund_method"),
    )

    refund_id = db.Column(db.Integer, primary_key=True)
    complaint_id = db.Column(db.Integer, db.ForeignKey("complaints.complaint_id"), nullable=False, unique=True)
    amount = db.Column(MONEY, nullable=False)
    method = db.Column(db.String(6), nullable=False)
    is_paid = db.Column(db.Boolean, nullable=False, default=False)
    approved_by = db.Column(db.Integer, db.ForeignKey("users.user_id"), nullable=False)
    approved_at = db.Column(db.DateTime, nullable=False, default=now)

    complaint = db.relationship("Complaint", back_populates="refund")


class CreditBalance(db.Model):
    __tablename__ = "credit_balances"
    __table_args__ = (CheckConstraint("balance >= 0", name="ck_credit_balance"),)

    student_id = db.Column(db.Integer, db.ForeignKey("users.user_id"), primary_key=True)
    outlet_id = db.Column(db.Integer, db.ForeignKey("outlets.outlet_id"), primary_key=True)
    balance = db.Column(MONEY, nullable=False, default=0)

    outlet = db.relationship("Outlet")


class Review(db.Model):
    __tablename__ = "reviews"
    __table_args__ = (CheckConstraint("rating BETWEEN 1 AND 5", name="ck_review_rating"),)

    review_id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.order_id"), nullable=False, unique=True)
    outlet_id = db.Column(db.Integer, db.ForeignKey("outlets.outlet_id"), nullable=False, index=True)
    rating = db.Column(db.SmallInteger, nullable=False)
    comment = db.Column(db.String(500))
    is_hidden = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=now)

    order = db.relationship("Order", back_populates="review")
    outlet = db.relationship("Outlet")


class Offer(db.Model):
    __tablename__ = "offers"
    __table_args__ = (
        CheckConstraint("ends_on >= starts_on", name="ck_offer_dates"),
        CheckConstraint("special_price IS NULL OR special_price > 0", name="ck_offer_special_price"),
        CheckConstraint("(item_id IS NULL) = (special_price IS NULL)", name="ck_offer_item_price"),
    )

    offer_id = db.Column(db.Integer, primary_key=True)
    outlet_id = db.Column(db.Integer, db.ForeignKey("outlets.outlet_id"), nullable=False, index=True)
    title = db.Column(db.String(80), nullable=False)
    description = db.Column(db.String(255))
    starts_on = db.Column(db.Date, nullable=False)
    ends_on = db.Column(db.Date, nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    # Item specials: one dish at a lower price for the offer period. Both set, or both empty.
    item_id = db.Column(db.Integer, db.ForeignKey("menu_items.item_id"), index=True)
    special_price = db.Column(db.Numeric(7, 2))

    outlet = db.relationship("Outlet", back_populates="offers")
    item = db.relationship("MenuItem", back_populates="specials")

    @property
    def is_running(self):
        return self.is_active and self.starts_on <= now().date() <= self.ends_on

    @property
    def status_label(self):
        today = now().date()
        if not self.is_active:
            return "Ended early"
        if today < self.starts_on:
            return "Scheduled"
        if today > self.ends_on:
            return "Finished"
        return "Running"
