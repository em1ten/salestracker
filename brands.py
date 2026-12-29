"""Which brands each shop stocks, for the page's search box."""

import re
import unicodedata
from collections import Counter
from datetime import date

STILL_KNOWN = 14  # days; a brand reduced again this soon after is not news
MOST = 400  # brands kept for one shop


def plain(text):
    text = unicodedata.normalize("NFD", text.replace("&", "and"))
    return "".join(c for c in text if c.isalnum()).lower()


def tidy(names, shop):
    """Brand names as the shop writes them, once each, without its own name and things that aren't names."""
    found = {}
    for name in names:
        name = re.sub(r"\s+", " ", name or "").strip()
        key = plain(name)
        if 2 <= len(key) <= 30 and not key.isdigit() and key != plain(shop):
            found.setdefault(key, name)
    return found


def collect(entries, readings, old):
    """{shop: {"sale": brands reduced there, "other": brands it also stocks}} for shops with several brands.

    Shopify shops name each product's brand. Elsewhere only the homepage's own links to brands are
    used, and a link counts as a brand when at least two Shopify shops stock it.
    """
    result, known = {}, Counter()
    spelling = {}
    for entry, reading in zip(entries, readings):
        if reading.get("feed_kept") and entry["name"] in old:  # only the sale page was read again
            before = old[entry["name"]]
            sale = [*before["sale"], *(reading.get("reduced_brands") or [])]
            reading = {**reading, "reduced_brands": sale, "brands": [*before["other"], *sale]}
        sale, every = tidy(reading.get("reduced_brands") or [], entry["name"]), tidy(reading.get("brands") or [], entry["name"])
        if len(sale | every) < 3:
            continue
        spelling = {**sale, **every, **spelling}
        known.update((sale | every).keys())
        result[entry["name"]] = {"sale": sorted(sale)[:MOST], "other": sorted(every.keys() - sale.keys())[:MOST]}
    common = {key for key, shops in known.items() if shops >= 2}
    for entry, reading in zip(entries, readings):
        name = entry["name"]
        if name in result:
            continue
        linked = tidy(reading.get("links") or [], name).keys() & common
        if len(linked) >= 3:
            result[name] = {"sale": [], "other": sorted(linked)}
        elif not reading["ok"] and name in old:
            result[name] = {part: [plain(b) for b in old[name][part]] for part in ("sale", "other")}
            spelling = {**{plain(b): b for part in ("sale", "other") for b in old[name][part]}, **spelling}
    return {shop: {part: [spelling[key] for key in keys] for part, keys in parts.items()} for shop, parts in result.items()}


def newly_reduced(old, new, day):
    """[(shop, brand)] now reduced where they weren't, noting in new which brands lately stopped being so."""
    news = []
    for shop, parts in new.items():
        before = old.get(shop)
        if not before:
            continue
        had, has = set(before["sale"]), set(parts["sale"])
        gone = {b: d for b, d in before.get("gone", {}).items() if (day - date.fromisoformat(d)).days <= STILL_KNOWN}
        news += [(shop, b) for b in parts["sale"] if b not in had and b not in gone]
        gone = {b: d for b, d in {**gone, **{b: day.isoformat() for b in had - has}}.items() if b not in has}
        if gone:
            parts["gone"] = gone
    return news


def follows(brand, followed):
    """"Carhartt" covers "Carhartt WIP" too. Followed names are written plainly, as by plain()."""
    return any(plain(brand).startswith(name) for name in followed if len(name) > 2)


def for_page(shops):
    """The same, with each brand written once: {"names": [...], "shops": {shop: [[reduced], [other]]}}."""
    names = sorted({b for parts in shops.values() for part in ("sale", "other") for b in parts[part]})
    place = {name: n for n, name in enumerate(names)}
    return {"names": names, "shops": {shop: [[place[b] for b in parts["sale"]], [place[b] for b in parts["other"]]]
                                      for shop, parts in shops.items()}}
