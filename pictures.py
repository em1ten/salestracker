"""Make one small picture per sale for the page, so that it loads fast and asks the shops for nothing."""

import re
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps

from reader import Shop

FOLDER = Path("site/pics")
SIZE = (480, 480)


def file_name(shop_name):
    return re.sub(r"[^a-z0-9]+", "-", shop_name.lower()).strip("-") + ".webp"


def shrink(data):
    image = ImageOps.exif_transpose(Image.open(BytesIO(data))).convert("RGBA")
    if min(image.size) < 120 or max(image.size) > 4 * min(image.size):
        return None  # an icon or a strip, not a photo
    paper = Image.new("RGBA", image.size, "white")
    paper.alpha_composite(image)
    small = paper.convert("RGB")
    small.thumbnail(SIZE)
    if small.convert("L").resize((40, 40)).getextrema()[0] > 235:
        return None  # nothing but white
    out = BytesIO()
    small.save(out, "WEBP", quality=70)
    return out.getvalue()


def backdrop(path):
    """The plain colour behind a product photo, or None for a photo that fills its frame."""
    image = Image.open(path).convert("RGB")
    wide, high = image.size
    edge = [image.getpixel((x, y)) for x in (2, wide - 3) for y in range(0, high, 4)]
    edge += [image.getpixel((x, 2)) for x in range(0, wide, 4)]
    usual = tuple(sorted(channel)[len(edge) // 2] for channel in zip(*edge))
    same = sum(max(abs(a - b) for a, b in zip(pixel, usual)) <= 16 for pixel in edge)
    # A wide banner often has words on it, so it is shown whole too.
    return "#%02x%02x%02x" % usual if same >= 0.8 * len(edge) or wide >= 1.6 * high else None


def fetch(name, url):
    if re.match(r"https?://cdn\.shopify\.com/|https?://[^/]+/cdn/shop/", url):
        url = re.sub(r"(?<=[?&])(?:width|height|crop)=[^&]*&?", "", url).rstrip("?&")
        url += ("&" if "?" in url else "?") + f"width={SIZE[0]}"
    try:
        small = shrink(Shop().get(url.replace(" ", "%20")).content)
    except Exception as error:  # a missing picture is only a plainer tile
        return f"{name}: {type(error).__name__}: {error}"
    if small is None:
        return f"{name}: not usable"
    (FOLDER / file_name(name)).write_bytes(small)
    return None


def fetch_all(shops):
    FOLDER.mkdir(parents=True, exist_ok=True)
    wanted = [(name, record["sale"]["picture"]) for name, record in shops.items()
              if record.get("sale") and record["sale"].get("picture")]
    with ThreadPoolExecutor(max_workers=32) as pool:
        problems = [p for p in pool.map(lambda pair: fetch(*pair), wanted) if p]
    print(f"{len(wanted) - len(problems)} of {len(wanted)} pictures made")
    print("\n".join(problems))
