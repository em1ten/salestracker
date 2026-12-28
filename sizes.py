"""Which sizes a product has in stock, written one way: "L", "W34" (waist) and "UK9" (shoes)."""

import re

LETTERS = {"xs": "XS", "x small": "XS", "s": "S", "small": "S", "m": "M", "medium": "M", "l": "L", "large": "L",
           "xl": "XL", "x large": "XL", "xxl": "XXL", "2xl": "XXL", "xx large": "XXL"}
TROUSERS = re.compile(r"\b(?:trousers?|jeans?|chinos?|pants?|shorts|cords)\b", re.I)
SHOES = re.compile(r"\b(?:shoes?|boots?|trainers?|sneakers?|loafers?|footwear|derby|derbies|brogues?|oxfords|sandals?)\b", re.I)


def one_size(text, kind, uk_shop):
    """The size that a shop's label means, or None if that isn't certain."""
    label = re.sub(r"[^a-z0-9./]+", " ", text.lower()).strip()
    if label in LETTERS:
        return LETTERS[label]
    if kind == "trousers":
        found = (re.match(r"(?:w ?(\d\d)|(\d\d) ?w)\b", label)
                 or re.fullmatch(r"(\d\d)()(?: ?[/x] ?\d\d| ?(?:short|regular|long|r|s|l))?", label))
        waist = int(found[1] or found[2]) if found else 0
        return f"W{waist}" if 26 <= waist <= 44 else None
    if kind == "shoes":
        found = re.search(r"\buk ?(\d\d?(?:\.5)?)\b|\b(\d\d?(?:\.5)?) ?uk\b", label)
        if not found and uk_shop:
            found = re.fullmatch(r"(\d\d?(?:\.5)?)()", label)  # a bare number is a UK size only in a UK shop
        size = float(found[1] or found[2]) if found else 0
        return f"UK{size:g}" if 5 <= size <= 14 else None
    return None


def in_stock(product, uk_shop):
    tags = product.get("tags") or []
    words = " ".join([product.get("title") or "", product.get("product_type") or "", *(tags if isinstance(tags, list) else [tags])])
    title = f'{product.get("title") or ""} {product.get("product_type") or ""}'
    kind = "shoes" if SHOES.search(title) else "trousers" if TROUSERS.search(title) else "shoes" if SHOES.search(words) else None
    place = next((n for n, option in enumerate(product.get("options") or [], 1)
                  if re.search(r"\bsize|\bwaist", option.get("name") or "", re.I)), None)
    if not place:
        return []
    found = [one_size(v.get(f"option{place}") or "", kind, uk_shop) for v in product.get("variants") or [] if v.get("available", True)]
    return list(dict.fromkeys(size for size in found if size))
