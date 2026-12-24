"""Flask CLI commands: init-db, seed-demo, create-admin."""
import getpass
import os
from datetime import time, timedelta
from decimal import Decimal

import click

from .extensions import db
from .models import USER_CLASSES, Administrator, MenuItem, Offer, Outlet, User
from .timeutil import now

def _upgrade_existing_tables():
    """create_all() never changes a table that already exists, so bring older databases up to date:
    allow the Missed status, and history rows with no user (changes made by the system)."""
    from sqlalchemy import text

    from .models import ORDER_STATUSES, _quoted
    if db.engine.dialect.name == "postgresql":
        with db.engine.begin() as conn:
            rule = conn.execute(text("SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                                     "WHERE conname = 'ck_order_status'")).scalar()
            if rule is not None and "Missed" not in rule:
                conn.execute(text("ALTER TABLE orders DROP CONSTRAINT ck_order_status"))
                conn.execute(text("ALTER TABLE orders ADD CONSTRAINT ck_order_status "
                                  f"CHECK (status IN ({_quoted(ORDER_STATUSES)}))"))
            conn.execute(text("ALTER TABLE order_status_history ALTER COLUMN changed_by DROP NOT NULL"))
    elif db.engine.dialect.name == "sqlite":
        with db.engine.connect() as conn:
            table = conn.execute(text("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'orders'")).scalar()
        if table and "Missed" not in table:
            click.echo("This database file was made by an older version and can't store Missed orders. "
                       "Run reset-demo to rebuild it (this deletes its data).")


def demo_password():
    """Local default is demo1234; a hosted deployment must set DEMO_PASSWORD to something secret."""
    return os.environ.get("DEMO_PASSWORD") or "demo1234"


def register(app):
    @app.cli.command("init-db")
    def init_db():
        """Create all tables (safe to run more than once)."""
        db.create_all()
        _upgrade_existing_tables()
        click.echo("Database tables are ready.")

    @app.cli.command("create-admin")
    @click.option("--email", prompt=True)
    @click.option("--name", default="Administrator")
    @click.option("--phone", default="03000000000")
    def create_admin(email, name, phone):
        """Create an administrator account."""
        db.create_all()
        if User.query.filter_by(email=email.lower()).first():
            raise click.ClickException("An account with this email already exists.")
        password = getpass.getpass("Password (8+ characters): ")
        if len(password) < 8:
            raise click.ClickException("Password must be at least 8 characters.")
        user = Administrator(name=name, email=email.lower(), phone=phone)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        click.echo(f"Administrator {email} created.")

    @app.cli.command("seed-demo")
    def seed_demo():
        """Load demo outlets, menus and one account per role. Skips if data exists."""
        db.create_all()
        if Outlet.query.first():
            click.echo("Data already exists; nothing seeded.")
            return
        seed()
        click.echo("Demo data loaded. Demo accounts use DEMO_PASSWORD (demo1234 if unset).")

    @app.cli.command("sync-photos")
    def sync_photos():
        """Attach the bundled food photos to menu items with matching names. Photos vendors uploaded are kept."""
        changed = 0
        for item in MenuItem.query.filter(MenuItem.name.in_(list(PHOTOS))).all():
            if item.image and item.image.startswith("u-"):
                continue
            if item.image != PHOTOS[item.name]:
                item.image = PHOTOS[item.name]
                changed += 1
        db.session.commit()
        click.echo(f"Photos updated on {changed} menu item(s).")

    @app.cli.command("seed-sample")
    def seed_sample():
        """Add sample students, riders and two weeks of orders, complaints and reviews."""
        from .sample_data import already_loaded, populate
        db.create_all()
        if Outlet.query.count() == 0:
            seed()
        if already_loaded():
            click.echo("Sample data is already loaded; nothing added. Run reset-demo first to start over.")
            return
        click.echo(populate(demo_password()))
        click.echo("Sample students sign in as u2024101@giki.edu.pk ... u2024110@giki.edu.pk "
                   "with the demo password.")

    @app.cli.command("reset-demo")
    @click.option("--yes", is_flag=True, help="Skip the confirmation prompt.")
    def reset_demo(yes):
        """Delete ALL data and load the demo data again. For demo databases only."""
        if not yes:
            click.confirm(f"This deletes every order, account and outlet in {db.engine.url.render_as_string()}. "
                          "Continue?", abort=True)
        db.drop_all()
        db.create_all()
        seed()
        click.echo("Demo data reloaded. Demo accounts use DEMO_PASSWORD (demo1234 if unset).")


def _user(role, **kw):
    u = USER_CLASSES[role](**kw)
    u.set_password(demo_password())
    db.session.add(u)
    return u


# Photos in static/img/food/, matched to demo dishes by name.
PHOTOS = {
    "Chicken Biryani": "biryani.jpg",
    "Butter Chicken": "butterchicken.jpg",
    "Mutton Salan": "muttonsalan.jpg",
    "Daal Chawal": "daalchawal.jpg",
    "Chicken Yakhni": "chickenyakhni.jpg",
    "Roghni Naan": "roghninaan.jpg",
    "Seekh Kebab (4 pcs)": "seekhkebab.jpg",
    "Chicken Tikka": "chickentikka.jpg",
    "Schezwan Chicken with Rice": "chickenschezwan.jpg",
    "Chicken Noodle Soup": "chickennoodlesoup.jpg",
    "Chicken Corn Soup": "chickencornsoup.jpg",
    "Garlic Naan": "garlicnaan.jpg",
    "Smash Burger": "burgers.jpg",
    "Crispy Chicken Burger": "crispychickenburger.jpg",
    "Fajita Pizza (small)": "pizza.jpg",
    "Margherita Pizza (small)": "margheritapizza.jpg",
    "Loaded Fries": "loadedfries.jpg",
    "Plain Fries": "fries.jpg",
    "Mint Lemonade": "mintlemonade.jpg",
    "Chicken Club Sandwich": "chickenclubsandwich.jpg",
    "Egg Sandwich": "eggsandwich.jpg",
    "Oats Porridge": "oatsporridge.jpg",
    "Vegetable Soup": "vegetablesoup.jpg",
    "Chocolate Ice Cream Cup": "icecream.jpg",
    "Doodh Patti": "doodhpatti.jpg",
    "Cappuccino": "cappuccino.jpg",
}


def seed():
    """Demo outlets, menus and one account per role."""
    raju = Outlet(name="Raju Restaurant", location="Near Hostel 4", opens_at=time(12, 0), closes_at=time(2, 0),
                  delivery_charge=Decimal("40"))
    ayaan = Outlet(name="Ayaan Gardens", location="Behind the Sports Complex", opens_at=time(13, 0),
                   closes_at=time(0, 0), delivery_charge=Decimal("50"))
    spicy = Outlet(name="Hot & Spicy", location="Main Market", opens_at=time(0, 0), closes_at=time(0, 0),
                   delivery_charge=Decimal("40"))
    gikcafe = Outlet(name="GIKCafe", location="Academic Block foyer", opens_at=time(8, 0),
                     closes_at=time(23, 0), delivery_charge=Decimal("30"))
    db.session.add_all([raju, ayaan, spicy, gikcafe])
    db.session.flush()

    menu = {
        raju: [
            ("Chicken Biryani", "Spiced rice with chicken, raita on the side", "Rice", 420, False),
            ("Butter Chicken", "Chicken in a mild tomato and butter gravy", "Curries", 750, False),
            ("Mutton Salan", "Slow-cooked mutton curry", "Curries", 950, False),
            ("Daal Chawal", "Yellow lentils with plain rice, mildly spiced", "Rice", 300, True),
            ("Chicken Yakhni", "Clear chicken broth", "Soups", 200, True),
            ("Roghni Naan", "Tandoor naan with sesame", "Breads", 80, False),
        ],
        ayaan: [
            ("Seekh Kebab (4 pcs)", "Charcoal-grilled beef kebabs, mint chutney", "BBQ", 650, False),
            ("Chicken Tikka", "Leg piece, charcoal grilled", "BBQ", 480, False),
            ("Schezwan Chicken with Rice", "Wok-fried chicken in schezwan sauce, egg fried rice", "Chinese", 820, False),
            ("Chicken Noodle Soup", "Light broth with noodles and shredded chicken", "Soups", 350, True),
            ("Chicken Corn Soup", "Chicken broth with corn and egg", "Soups", 300, True),
            ("Garlic Naan", "Tandoor naan with garlic butter", "Breads", 120, False),
        ],
        spicy: [
            ("Smash Burger", "Double smashed beef patty, cheese, pickles", "Burgers", 650, False),
            ("Crispy Chicken Burger", "Fried chicken fillet, slaw, garlic mayo", "Burgers", 550, False),
            ("Fajita Pizza (small)", "Chicken fajita, peppers, onion, mozzarella", "Pizza", 900, False),
            ("Margherita Pizza (small)", "Tomato, mozzarella, basil", "Pizza", 750, False),
            ("Loaded Fries", "Fries, cheese sauce, jalapeños", "Sides", 300, False),
            ("Plain Fries", "Salted fries", "Sides", 220, False),
            ("Mint Lemonade", "Fresh lemon, mint, crushed ice", "Drinks", 180, False),
        ],
        gikcafe: [
            ("Chicken Club Sandwich", "Grilled chicken, egg, lettuce, tomato", "Sandwiches", 520, False),
            ("Egg Sandwich", "Boiled egg, mayo, white bread", "Sandwiches", 250, False),
            ("Oats Porridge", "Oats cooked in milk, honey on the side", "Light Meals", 220, True),
            ("Vegetable Soup", "Clear soup with seasonal vegetables", "Light Meals", 240, True),
            ("Chocolate Ice Cream Cup", "Two scoops with chocolate sauce", "Desserts", 280, False),
            ("Doodh Patti", "Milk tea", "Hot Drinks", 90, False),
            ("Cappuccino", "Espresso with steamed milk", "Hot Drinks", 320, False),
        ],
    }
    added = {}
    for outlet, items in menu.items():
        for name, desc, cat, price, sick in items:
            added[name] = MenuItem(outlet_id=outlet.outlet_id, name=name, description=desc, category=cat,
                                   price=Decimal(price), is_sick_food=sick, image=PHOTOS.get(name))
            db.session.add(added[name])
    db.session.flush()

    today = now().date()
    specials = [("Chicken Biryani", 350), ("Smash Burger", 520), ("Seekh Kebab (4 pcs)", 550),
                ("Chocolate Ice Cream Cup", 220)]
    for name, price in specials:
        item = added[name]
        db.session.add(Offer(outlet_id=item.outlet_id, item_id=item.item_id, special_price=Decimal(price),
                             title="Tonight's special", description=f"{name} at a special price.",
                             starts_on=today, ends_on=today + timedelta(days=14)))

    _user(name="Admin", email="admin@demo.local", phone="03000000001", role="admin")
    _user(name="Raju Counter", email="vendor.raju@demo.local", phone="03000000002", role="vendor",
          outlet_id=raju.outlet_id)
    _user(name="Ayaan Counter", email="vendor.ayaan@demo.local", phone="03000000003", role="vendor",
          outlet_id=ayaan.outlet_id)
    _user(name="Hot & Spicy Counter", email="vendor.hotspicy@demo.local", phone="03000000004", role="vendor",
          outlet_id=spicy.outlet_id)
    _user(name="GIKCafe Counter", email="vendor.gikcafe@demo.local", phone="03000000008", role="vendor",
          outlet_id=gikcafe.outlet_id)
    _user(name="Bilal Rider", email="rider.hotspicy@demo.local", phone="03000000005", role="rider",
          outlet_id=spicy.outlet_id, is_available=True)
    _user(name="Hamza Rider", email="rider.raju@demo.local", phone="03000000006", role="rider",
          outlet_id=raju.outlet_id, is_available=True)
    _user(name="Demo Student", email="student@giki.edu.pk", phone="03000000007", role="student",
          reg_no="2024999")
    db.session.commit()
