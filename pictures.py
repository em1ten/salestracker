"""Make one small picture per sale for the page, so that it loads fast and asks the shops for nothing."""

import re
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps

from reader import Shop

FOLDER = Path("site/pics")
SIZE = (420, 420)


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


def fetch(name, url):
    if re.match(r"https?://cdn\.shopify\.com/|https?://[^/]+/cdn/shop/", url) and "width=" not in url:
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
    import base64  # temporary: a sheet of all pictures in the log, to look them over
    files = sorted(FOLDER.glob("*.webp"))
    sheet = Image.new("RGB", (15 * 100, 100 * (len(files) // 15 + 1)))
    for n, file in enumerate(files):
        sheet.paste(ImageOps.fit(Image.open(file), (98, 70), centering=(0.5, 0.3)), (n % 15 * 100, n // 15 * 100))
    out = BytesIO()
    sheet.save(out, "JPEG", quality=60)
    print("SHEET", base64.b64encode(out.getvalue()).decode())
    print("NAMES", " ".join(file.stem for file in files))
