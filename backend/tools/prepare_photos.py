"""Normalise food photos to 720x720 square JPEGs.

Usage (needs Pillow: pip install pillow):  python backend/tools/prepare_photos.py frontend/photo_sources frontend/static/img/food
Add new photos to PLAN below: source file name -> (output name, mode).
"""
import sys, os
from collections import deque
from PIL import Image, ImageChops

SRC, DST = sys.argv[1], sys.argv[2]
W, H = 720, 720
# source file -> (output name, mode)
#   trim: white background, trim to content and centre on white
#   crop: full-frame photo, centre-crop to a square
#   pad:  keep the whole picture (it carries a watermark or credit), centre on white
PLAN = {
    "biryani.jpg": ("biryani.jpg", "trim"), "burgers.jpg": ("burgers.jpg", "trim"),
    "butterchicken.jpg": ("butterchicken.jpg", "trim"), "chickennoodlesoup.jpg": ("chickennoodlesoup.jpg", "trim"),
    "chinese_chickenschewan.jpg": ("chickenschezwan.jpg", "trim"), "fries.jpg": ("fries.jpg", "trim"),
    "icecream.jpg": ("icecream.jpg", "trim"), "muttonsalan.jpg": ("muttonsalan.jpg", "trim"),
    "pizza.jpg": ("pizza.jpg", "trim"), "seekhkebab.jpg": ("seekhkebab.jpg", "trim"),
    "capuucino.jpg": ("cappuccino.jpg", "trim"), "crispychickenburger.jpg": ("crispychickenburger.jpg", "trim"),
    "doodhpatti.jpg": ("doodhpatti.jpg", "trim"), "loadedfries.jpg": ("loadedfries.jpg", "trim"),
    "margharitapizza.jpg": ("margheritapizza.jpg", "trim"),
    "chickenclubsandwich.jpg": ("chickenclubsandwich.jpg", "pad"), "chickentikka.jpg": ("chickentikka.jpg", "pad"),
    "chickencornsoup.jpg": ("chickencornsoup.jpg", "pad"), "daalchawal.jpg": ("daalchawal.jpg", "pad"),
    "chickenyakhnisoup.jpg": ("chickenyakhni.jpg", "crop"), "eggsandwich.jpg": ("eggsandwich.jpg", "crop"),
    "garlicnaan.jpg": ("garlicnaan.jpg", "crop"), "mintlemonade.jpg": ("mintlemonade.jpg", "crop"),
    "oatsporridge.jpg": ("oatsporridge.jpg", "crop"), "roghninaan.jpg": ("roghninaan.jpg", "crop"),
    "vegertablesoup.jpg": ("vegetablesoup.jpg", "crop"),
}

def whiten_background(im):
    """Flood-fill near-white/grey from the edges to pure white (removes fake checkerboards and grey tints)."""
    im = im.copy(); w, h = im.size; px = im.load()
    q = deque([(x, y) for x in range(w) for y in (0, h - 1)] + [(x, y) for y in range(h) for x in (0, w - 1)])
    seen = bytearray(w * h)
    while q:
        x, y = q.popleft()
        if not (0 <= x < w and 0 <= y < h) or seen[y * w + x]: continue
        seen[y * w + x] = 1; r, g, b = px[x, y]
        if min(r, g, b) > 215 and max(r, g, b) - min(r, g, b) < 16:
            px[x, y] = (255, 255, 255); q.extend([(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)])
    return im

def on_white(im, margin=0.07):
    canvas = Image.new("RGB", (W, H), "white")
    box_w, box_h = int(W * (1 - 2 * margin)), int(H * (1 - 2 * margin))
    im = im.copy(); im.thumbnail((box_w, box_h), Image.LANCZOS)
    if im.width < box_w and im.height < box_h:  # small source: scale up to fill the box
        s = min(box_w / im.width, box_h / im.height); im = im.resize((int(im.width * s), int(im.height * s)), Image.LANCZOS)
    canvas.paste(im, ((W - im.width) // 2, (H - im.height) // 2)); return canvas

for src, (out, mode) in PLAN.items():
    im = Image.open(os.path.join(SRC, src)).convert("RGB")
    if mode == "trim":
        im = whiten_background(im)
        bbox = ImageChops.difference(im, Image.new("RGB", im.size, "white")).point(lambda v: 255 if v > 18 else 0).getbbox()
        if bbox: im = im.crop(bbox)
        res = on_white(im)
    elif mode == "pad":
        res = on_white(im, margin=0.03)
    else:
        w, h = im.size; target = W / H
        if w / h > target: nw = int(h * target); im = im.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
        else: nh = int(w / target); top = (h - nh) // 2; im = im.crop((0, top, w, top + nh))
        res = im.resize((W, H), Image.LANCZOS)
    res.save(os.path.join(DST, out), quality=82, optimize=True, progressive=True)
print(len(PLAN), "photos written")
