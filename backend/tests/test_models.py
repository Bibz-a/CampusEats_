"""The user classes match the class diagram (SRS Figure 3) and still share one users table."""
import pytest
from sqlalchemy import text
from sqlalchemy.exc import InvalidRequestError

from app.extensions import db
from app.models import Administrator, DeliveryStaff, Student, User, Vendor


@pytest.mark.parametrize("key, cls, role", [
    ("student", Student, "student"), ("vendor", Vendor, "vendor"),
    ("rider", DeliveryStaff, "rider"), ("admin", Administrator, "admin")])
def test_each_role_loads_as_its_own_class(world, key, cls, role):
    user_id = world["users"][key].user_id
    db.session.expire_all()
    db.session.expunge_all()
    user = db.session.get(User, user_id)
    assert type(user) is cls and isinstance(user, User)
    assert user.role == role
    assert cls.__table__ is User.__table__


def test_user_itself_is_abstract(app):
    with pytest.raises(InvalidRequestError):
        User(name="X", email="x@demo.local", phone="03001234567")


def test_accounts_without_availability_still_store_false(world):
    """is_available belongs to DeliveryStaff, but the shared column does not allow empty values."""
    rows = db.session.execute(text("SELECT role, is_available FROM users WHERE role != 'rider'")).all()
    assert {r for r, _ in rows} == {"student", "vendor", "admin"}
    assert all(value == 0 for _, value in rows)


def test_asking_for_a_rider_never_returns_another_role(world):
    assert db.session.get(DeliveryStaff, world["users"]["vendor"].user_id) is None
    assert {u.role for u in DeliveryStaff.query.all()} == {"rider"}
