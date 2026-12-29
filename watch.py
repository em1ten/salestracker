"""Watch single products for a lower price or a size coming back.

The list is private: it comes from the MY_LIST secret, never from this repository. What is kept between
runs goes in data/watched.json under a scrambled key, without the product's name or address, and nothing
about it is printed.
"""

import hashlib
import hmac
import json
import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

import sizes
from reader import Shop, Unreadable

LEAST_DROP = 2  # percent


def key(url, secret):
    return hmac.new(secret.encode(), url.encode(), hashlib.sha256).hexdigest()[:20]


def same_size(label, wanted, uk_shop=True):
    tidy = lambda text: re.sub(r"[^a-z0-9.]", "", text.lower())
    if tidy(label) == tidy(wanted) or tidy(label) == "uk" + tidy(wanted):
        return True
    return any((found := sizes.one_size(label, kind, uk_shop)) and found == sizes.one_size(wanted, kind, True) for kind in (None, "trousers", "shoes"))


def from_shopify(shop, url, size):
    parts = urlsplit(url)
    handle = re.search(r"/products/([^/?#]+)", parts.path)
    if not handle:
        return None
    try:
        product = shop.get(f"{parts.scheme}://{parts.netloc}/products/{handle[1]}.js").json()
        variants = product["variants"]
    except (Unreadable, ValueError, KeyError, TypeError):
        return None  # not a Shopify shop; its page is read instead
    if size:
        variants = [v for v in variants if any(same_size(v.get(f"option{n}") or "", size) for n in (1, 2, 3))]
        if not variants:
            raise Unreadable("that size isn't listed")
    for_sale = [v for v in variants if v.get("available")]
    return {"title": product["title"], "price": min(v["price"] for v in for_sale or variants) / 100, "stock": bool(for_sale)}


def offers_in(data):
    """Every product with a price in a page's structured data."""
    if isinstance(data, list):
        for part in data:
            yield from offers_in(part)
    elif isinstance(data, dict):
        kind = data.get("@type")
        if "Product" in (kind if isinstance(kind, list) else [kind]) and data.get("offers"):
            yield data
        for part in data.values():
            if isinstance(part, (dict, list)):
                yield from offers_in(part)


def from_page(shop, url):
    """The price that a page gives to search engines. It doesn't say which sizes are left."""
    soup = BeautifulSoup(shop.get(url).text, "html.parser")
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            products = list(offers_in(json.loads(script.string or "")))
        except ValueError:
            continue
        for product in products:
            offers = product["offers"] if isinstance(product["offers"], list) else [product["offers"]]
            prices = [float(str(p).replace(",", "")) for o in offers if isinstance(o, dict)
                      if (p := o.get("price") or o.get("lowPrice")) and re.fullmatch(r"[\d,.]+", str(p))]
            if prices:
                return {"title": str(product.get("name") or "Your item"), "price": min(prices),
                        "stock": not all("OutOfStock" in str(o) or "SoldOut" in str(o) for o in offers)}
    raise Unreadable("no price found on the page")


def look(item, shop=None):
    shop = shop or Shop()
    return from_shopify(shop, item["url"], item.get("size")) or from_page(shop, item["url"])


def compare(item, now, before):
    """What to say about an item, or None. The first look only sets what later ones are compared with."""
    if not before or "price" not in before:
        return None
    size = f" in {item['size']}" if item.get("size") else ""
    if now["stock"] and not before["stock"]:
        return f"Back in stock{size}", f"{now['title']}, £{now['price']:,.2f}"
    if now["stock"] and now["price"] <= before["price"] * (1 - LEAST_DROP / 100):
        return "Price drop", f"{now['title']}{size}: now £{now['price']:,.2f}, was £{before['price']:,.2f}"
    return None


def check(items, old, secret, shop=None):
    """(new notes, alerts) for the watched items."""
    notes, alerts = {}, []
    for item in items:
        name = key(item["url"] + "|" + (item.get("size") or ""), secret)
        before = old.get(name)
        try:
            now = look(item, shop)
        except Exception as error:  # one odd page must not stop the others
            why = str(error) if isinstance(error, Unreadable) else "the page couldn't be understood"
            notes[name] = {**(before or {}), "failed": (before or {}).get("failed", 0) + 1}
            if notes[name]["failed"] == 3:
                alerts.append({"kind": "item", "title": "Can't check an item you're watching",
                               "message": f"{item['url']} ({why}). Its shop may not allow checks.", "url": item["url"]})
            continue
        if found := compare(item, now, before):
            alerts.append({"kind": "item", "title": found[0], "message": found[1], "url": item["url"]})
        notes[name] = {"price": now["price"], "stock": now["stock"]}
    return notes, alerts
