import io
import os

from PIL import Image

from app.extensions import db
from app.models import MenuItem

from conftest import login


def _image(fmt="PNG", size=(900, 600), color=(200, 60, 40), exif=False):
    buf = io.BytesIO()
    im = Image.new("RGB", size, color)
    kwargs = {}
    if exif:
        e = Image.Exif()
        e[0x010F] = "SecretCam"  # camera maker; must not survive re-encoding
        kwargs["exif"] = e.tobytes()
    im.save(buf, fmt, **kwargs)
    buf.seek(0)
    return buf


def _fresh(model, pk):
    db.session.expire_all()  # requests commit through their own session; re-read the row
    return db.session.get(model, pk)


def _form(item, **extra):
    data = {"name": item.name, "description": item.description or "", "category": item.category,
            "price": str(item.price), "is_available": "on"}
    data.update(extra)
    return data


def test_vendor_uploads_replaces_and_removes_a_photo(app, client, world):
    burger = world["items"]["burger"]
    login(client, world["users"]["vendor"])
    url = f"/vendor/menu/{burger.item_id}/edit"

    r = client.post(url, data=_form(burger, photo=(_image(exif=True), "my burger.png")),
                    content_type="multipart/form-data")
    assert r.status_code == 302
    first = _fresh(MenuItem, burger.item_id).image
    assert first.startswith(f"u-{burger.item_id}-") and first.endswith(".jpg")
    path = os.path.join(app.config["UPLOAD_DIR"], first)
    with Image.open(path) as saved:
        assert saved.format == "JPEG" and saved.size == (720, 720)
        assert 0x010F not in saved.getexif()  # metadata stripped

    served = client.get(f"/media/food/{first}")
    assert served.status_code == 200 and served.mimetype == "image/jpeg"
    assert "immutable" in served.headers["Cache-Control"]
    served.close()  # release the file (Windows can't delete a file that is still open)
    assert f"/media/food/{first}" in client.get(url).get_data(as_text=True)

    # A new upload replaces the file; the old one is deleted.
    client.post(url, data=_form(burger, photo=(_image("JPEG"), "b.jpg")), content_type="multipart/form-data")
    second = _fresh(MenuItem, burger.item_id).image
    assert second != first and not os.path.exists(path)

    client.post(url, data=_form(burger, remove_photo="1"), content_type="multipart/form-data")
    assert _fresh(MenuItem, burger.item_id).image is None
    assert not os.path.exists(os.path.join(app.config["UPLOAD_DIR"], second))


def test_new_item_can_have_a_photo(app, client, world):
    login(client, world["users"]["vendor"])
    data = {"name": "Club Sandwich", "category": "Sandwiches", "price": "450", "is_available": "on",
            "photo": (_image("WEBP"), "club.webp")}
    assert client.post("/vendor/menu", data=data, content_type="multipart/form-data").status_code == 302
    item = MenuItem.query.filter_by(name="Club Sandwich").one()
    with app.test_request_context():
        assert item.image and item.image_url == f"/media/food/{item.image}"


def test_bad_uploads_are_refused_and_keep_the_old_photo(app, client, world):
    burger = world["items"]["burger"]
    burger.image = "burgers.jpg"
    db.session.commit()
    login(client, world["users"]["vendor"])
    url = f"/vendor/menu/{burger.item_id}/edit"
    for upload, why in [
        ((io.BytesIO(b"<?php echo 'hi'; ?>"), "shell.php.jpg"), "a photo we can read"),
        ((io.BytesIO(b"GIF89a" + b"\0" * 200), "x.gif"), "a photo we can read"),
        ((_image("GIF"), "anim.gif"), "JPG, PNG or WebP"),
        ((_image(size=(120, 120)), "tiny.png"), "too small"),
    ]:
        r = client.post(url, data=_form(burger, price="499", photo=upload), content_type="multipart/form-data",
                        follow_redirects=True)
        assert why in r.get_data(as_text=True), why
        assert _fresh(MenuItem, burger.item_id).image == "burgers.jpg"
    assert _fresh(MenuItem, burger.item_id).price == 499  # the rest of the form still saved
    # Removing a bundled photo never deletes the file shipped with the app.
    client.post(url, data=_form(burger, remove_photo="1"), content_type="multipart/form-data")
    assert os.path.exists(os.path.join(app.static_folder, "img", "food", "burgers.jpg"))


def test_photo_rules_for_other_accounts(client, world):
    tea = world["items"]["tea"]  # outlet B
    login(client, world["users"]["vendor"])
    r = client.post(f"/vendor/menu/{tea.item_id}/edit", data=_form(tea, photo=(_image(), "t.png")),
                    content_type="multipart/form-data")
    assert r.status_code in (403, 404)
    assert _fresh(MenuItem, tea.item_id).image is None
    login(client, world["users"]["student"])
    assert client.post(f"/vendor/menu/{tea.item_id}/edit", data=_form(tea)).status_code == 403


def test_media_route_only_serves_uploaded_names(client):
    for bad in ["../config.py", "..%2Fconfig.py", "burgers.jpg", "u-1-..jpg", "u-x.exe", "secret_key"]:
        assert client.get(f"/media/food/{bad}").status_code == 404, bad


def test_oversized_upload_is_refused(app, client, world):
    app.config["MAX_CONTENT_LENGTH"] = 1024
    burger = world["items"]["burger"]
    login(client, world["users"]["vendor"])
    r = client.post(f"/vendor/menu/{burger.item_id}/edit", headers={"Referer": f"http://localhost/vendor/menu/{burger.item_id}/edit"},
                    data=_form(burger, photo=(io.BytesIO(b"x" * 5000), "big.jpg")), content_type="multipart/form-data")
    assert r.status_code == 302 and r.headers["Location"].endswith(f"/vendor/menu/{burger.item_id}/edit")
