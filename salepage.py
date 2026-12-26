"""Find a shop's sale page from its homepage, and measure what is reduced there."""

import re
import statistics
from urllib.parse import urldefrag, urljoin, urlsplit

SALE = re.compile(r"\bsales?\b|\bsoldes\b", re.I)
SIMPLE = re.compile(
    r"(?:shop |view |see |the |all |our |men'?s |winter |boxing day |christmas |holiday |big |final |up to \d\d% off )*"
    r"sale(?: now on| on now| now live)?[!.]*", re.I)
NOT_THE_SALE = re.compile(
    r"terms|conditions|policy|policies|outlet|pre[- ]?sale|pre[- ]?owned|after[- ]?sales?|for sale|book|gift|kids|child"
    r"|points? of sale|womens?\b|women's|ladies|black friday", re.I)
ONE_ITEM = re.compile(r"/(?:products?|blogs?|news|articles?|policies)/", re.I)

STRUCK = ["s", "del", "strike"]
WAS_CLASS = re.compile(
    r"compare|(?:^|[-_])was(?:$|[-_])|was-?price|old[-_]*price|price[-_]*old|price[-_]*was|(?:^|[-_])rrp|strike|line-through", re.I)
MONEY = re.compile(r"(?:£|€|\$|GBP|EUR)\s?(\d[\d,.]*\d|\d)|(\d[\d,.]*\d|\d)\s?(?:£|€|GBP|EUR)|(?<![\d.,])(\d{1,4}\.\d\d)(?![\d%])")
# Fewer reduced items than this is a leftover corner, not a sale.
FEWEST_ITEMS = 8


def words_of(link):
    return re.sub(r"\s+", " ", link.get_text(" ", strip=True)).strip()


def find_link(soup, home):
    """The homepage's link to its sale, or None. A plain "Sale" for everyone or men comes first."""
    best, best_score = None, 0
    host = urlsplit(home).netloc.removeprefix("www.")
    for link in soup.find_all("a", href=True):
        url = urldefrag(urljoin(home, link["href"].strip()))[0]
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or parts.netloc.removeprefix("www.") != host or ONE_ITEM.search(parts.path):
            continue
        words = words_of(link)
        path = re.sub(r"[-_/.]+", " ", parts.path)
        said, addressed = len(words) < 60 and SALE.search(words), SALE.search(path)
        if not said and not addressed or NOT_THE_SALE.search(words) or not said and NOT_THE_SALE.search(path):
            continue
        score = 10 - min(len(parts.path.strip("/").split("/")), 5) - bool(parts.query)
        score += 6 * bool(SIMPLE.fullmatch(words)) + 4 * bool(re.search(r"/sale/?$", parts.path))
        score += 2 * bool(re.search(r"\bmens?\b", f"{words} {path}", re.I)) - 5 * bool(re.search(r"\bwomens?\b", path, re.I))
        if score > best_score:
            best, best_score = url, score
    return best


def amounts(text):
    found = []
    for groups in MONEY.findall(text):
        number = next(g for g in groups if g).rstrip(".,")
        if re.search(r"[.,]\d\d$", number):
            number = re.sub(r"[.,]", "", number[:-3]) + "." + number[-2:]
        else:
            number = re.sub(r"[.,]", "", number)
        found.append(float(number))
    return [n for n in found if n > 0]


def reductions(soup):
    """[(percent off, element)] for each item that shows an old and a new price."""
    found, seen = [], set()
    for old in soup.find_all(lambda t: t.name in STRUCK or any(WAS_CLASS.search(c) for c in t.get("class") or [])):
        box = old
        for _ in range(4):
            prices = amounts(box.get_text(" ", strip=True))
            if len(set(prices)) > 1 or box.parent is None:
                break
            box = box.parent
        if id(box) in seen or not 1 < len(set(prices)) or len(prices) > 6:
            continue  # more prices than one item has
        seen.add(id(box))
        cut = 100 * (max(prices) - min(prices)) / max(prices)
        if 5 <= cut <= 90 and not any(id(parent) in seen for parent in box.parents):
            found.append((cut, box))
    return found


def item_around(box, base):
    """The product that a pair of prices belongs to: its name, page and photo, as far as the page shows them."""
    item = {"title": None, "url": None, "picture": None}
    for parent in [box, *box.parents][:8]:
        if len(parent.find_all(lambda t: t.name in STRUCK or any(WAS_CLASS.search(c) for c in t.get("class") or []))) > 6:
            break  # now it holds other products too
        for image in parent.find_all("img"):
            source = image.get("data-src") or image.get("src") or (image.get("srcset") or "").split(" ")[0]
            if source and not source.startswith("data:") and ".svg" not in source:
                item["picture"] = item["picture"] or urljoin(base, source.replace("{width}", "400"))
        for link in parent.find_all("a", href=True):
            words = words_of(link)
            if 8 <= len(words) <= 90 and not MONEY.search(words) and not re.search(r"% ?off|add to|quick|wish|view|sale", words, re.I):
                item["title"] = item["title"] or words
                item["url"] = item["url"] or urljoin(base, link["href"])
        if item["title"] and item["picture"]:
            break
    return item


def measure_page(soup, url):
    """What a sale page in plain HTML shows: how many reduced items, how deep, and one example."""
    found = reductions(soup)
    known = []
    for cut, box in found[:60]:
        prices = amounts(box.get_text(" ", strip=True))
        item = item_around(box, url)
        if 10 <= cut <= 80 and item["title"] and "£" in box.get_text():
            known.append({"title": item["title"], "off": round(cut), "now": min(prices), "was": max(prices),
                          "url": item["url"], "picture": item["picture"]})
    usual = statistics.median(d["was"] for d in known) if known else 0
    return {"items": len(found),
            "typical": round(statistics.median(cut for cut, _ in found)) if found else None,
            "picture": item_around(found[0][1], url)["picture"] if found else None,
            "deal": max((d for d in known if d["was"] >= usual), key=lambda d: (d["off"], d["was"]), default=None)}
