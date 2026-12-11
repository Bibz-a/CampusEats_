"""Menu photos uploaded by vendors.

Uploads are never stored as sent: each one is opened with Pillow, cropped to a square, and saved again as a
fresh JPEG. That accepts only real images, drops anything hidden in the file (EXIF, GPS, scripts in
"polyglot" files) and gives every photo the same shape as the bundled ones. Files get random names, so a
vendor can't choose a path or overwrite someone else's photo.
"""
import os
import secrets
import warnings

from flask import current_app
from PIL import Image, ImageOps, UnidentifiedImageError

SIZE = 720
MAX_PIXELS = 40_000_000  # about 7000 x 5700; bigger files are refused before they are decoded
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
UPLOAD_PREFIX = "u"


class PhotoError(ValueError):
    pass


def upload_dir():
    path = current_app.config["UPLOAD_DIR"]
    os.makedirs(path, exist_ok=True)
    return path


def is_upload(name):
    return bool(name) and name.startswith(UPLOAD_PREFIX + "-")


def save_upload(storage, item_id):
    """Check, square and re-encode an uploaded file. Returns the stored file name."""
    if storage is None or not storage.filename:
        raise PhotoError("Choose a photo to upload.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(storage.stream) as probe:
                if probe.format not in ALLOWED_FORMATS:
                    raise PhotoError("Upload a JPG, PNG or WebP photo.")
                if probe.width * probe.height > MAX_PIXELS:
                    raise PhotoError("That photo is too large. Use one under 7000 pixels wide.")
                if min(probe.size) < 200:
                    raise PhotoError("That photo is too small. Use one at least 200 pixels on each side.")
                probe.seek(0)  # first frame only for animated files
                im = ImageOps.exif_transpose(probe)
                im.load()
    except PhotoError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError,
            Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise PhotoError("That file isn't a photo we can read. Upload a JPG, PNG or WebP.")

    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        white = Image.new("RGB", im.size, "white")
        white.paste(im, mask=im.getchannel("A"))
        im = white
    else:
        im = im.convert("RGB")
    im = ImageOps.fit(im, (SIZE, SIZE), Image.LANCZOS)

    name = f"{UPLOAD_PREFIX}-{item_id}-{secrets.token_hex(8)}.jpg"
    im.save(os.path.join(upload_dir(), name), "JPEG", quality=84, optimize=True, progressive=True)
    return name


def delete_upload(name):
    """Remove a vendor-uploaded file. Bundled photos in static/ are never touched."""
    if not is_upload(name) or "/" in name or "\\" in name:
        return
    try:
        os.remove(os.path.join(upload_dir(), name))
    except FileNotFoundError:
        pass
    except OSError as e:  # e.g. Windows while the file is being sent; leaving a spare file is harmless
        current_app.logger.warning("could not delete old photo %s: %s", name, e)
