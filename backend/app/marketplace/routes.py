"""Marketplace component: outlets, menus, search, Sick Food Section (F1, F5)."""
from collections import OrderedDict

from flask import Blueprint, abort, render_template, request

from ..extensions import db
from ..models import MenuItem, Outlet, Review
from ..security import role_required

bp = Blueprint("marketplace", __name__)

STATE_ORDER = {"Open": 0, "Paused": 1, "Closed": 2}


def _active_outlets():
    outlets = Outlet.query.filter_by(is_active=True).order_by(Outlet.name).all()
    return sorted(outlets, key=lambda o: STATE_ORDER[o.state])


def _live_items(outlet):
    return [i for i in outlet.menu_items if not i.is_removed]


def _specials(outlets):
    """Dishes with a running special price at open-for-browsing outlets, biggest saving first."""
    items = [i for o in outlets for i in _live_items(o) if i.is_available and i.special]
    return sorted(items, key=lambda i: (-i.percent_off, i.name))


def _cards(outlets):
    cards = []
    for o in outlets:
        live = _live_items(o)
        with_photo = sorted((i for i in live if i.has_photo), key=lambda i: (i.special is None, i.name))
        cards.append({
            "outlet": o,
            "photos": [i.image_url for i in with_photo[:3]],
            "dishes": len(live),
            "specials": sum(1 for i in live if i.is_available and i.special),
            "offers": [x for x in o.active_offers() if x.item_id is None],
        })
    return cards


@bp.route("/marketplace")
@role_required("student")
def index():
    outlets = _active_outlets()
    return render_template("marketplace/index.html", cards=_cards(outlets), specials=_specials(outlets))


@bp.route("/outlets/<int:outlet_id>")
@role_required("student")
def outlet(outlet_id):
    outlet = db.session.get(Outlet, outlet_id)
    if outlet is None or not outlet.is_active:
        abort(404)
    items = (MenuItem.query.filter_by(outlet_id=outlet_id, is_removed=False)
             .order_by(MenuItem.category, MenuItem.name).all())
    menu = OrderedDict()
    for item in items:
        menu.setdefault(item.category, []).append(item)
    # Sections with specials and photos first, so the page opens on something worth looking at.
    menu = OrderedDict(sorted(menu.items(), key=lambda kv: (
        not any(i.special for i in kv[1]), -sum(1 for i in kv[1] if i.has_photo), kv[0])))
    reviews = (Review.query.filter_by(outlet_id=outlet_id, is_hidden=False)
               .order_by(Review.created_at.desc()).limit(10).all())
    photos = [i.image_url for i in sorted(items, key=lambda i: (i.special is None, i.name)) if i.has_photo][:3]
    return render_template("marketplace/outlet.html", outlet=outlet, menu=menu, reviews=reviews, photos=photos)


@bp.route("/sick-food")
@role_required("student")
def sick_food():
    open_outlets = [o for o in _active_outlets() if o.state == "Open"]
    selected = request.args.get("outlet", type=int)
    shown = [o for o in open_outlets if selected in (None, o.outlet_id)]
    items = []
    if shown:
        items = (MenuItem.query.filter(MenuItem.outlet_id.in_([o.outlet_id for o in shown]),
                                       MenuItem.is_sick_food.is_(True), MenuItem.is_available.is_(True),
                                       MenuItem.is_removed.is_(False))
                 .order_by(MenuItem.name).all())
    return render_template("marketplace/sick_food.html", items=items, outlets=open_outlets, selected=selected)


@bp.route("/search")
@role_required("student")
def search():
    q = (request.args.get("q") or "").strip()[:80]
    items = []
    if q:
        open_ids = [o.outlet_id for o in _active_outlets() if o.state == "Open"]
        if open_ids:
            pattern = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            items = (MenuItem.query.filter(MenuItem.outlet_id.in_(open_ids), MenuItem.is_removed.is_(False),
                                           MenuItem.name.ilike(pattern, escape="\\"))
                     .order_by(MenuItem.name).limit(60).all())
    return render_template("marketplace/search.html", q=q, items=items)
