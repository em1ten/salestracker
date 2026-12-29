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
    r"|points? of sale|sales? (?:enquir|partner|team|rep)|retailer|contact|womens?\b|women's|ladies|black friday", re.I)
ONE_ITEM = re.compile(r"/(?:products?|blogs?|news|articles?|policies)/", re.I)

STRUCK = ["s", "del", "strike"]
WAS_CLASS = re.compile(
    r"compare|(?:^|[-_])was(?:$|[-_])|was-?price|old[-_]*price|original[-_]*price|price[-_]*old|price[-_]*was|(?:^|[-_])rrp|strike|line-through", re.I)
MONEY = re.compile(r"(?:£|€|\$|GBP|EUR)\s?(\d[\d,.]*\d|\d)|(\d[\d,.]*\d|\d)\s?(?:£|€|GBP|EUR)|(?<![\d.,])(\d{1,4}\.\d\d)(?![\d%])")
LABEL = re.compile(r"(?:-|–|save |sale )?(\d\d?)\s?%(?: ?off)?", re.I)
# Fewer reduced items than this is a leftover corner, not a sale.
FEWEST_ITEMS = 5


# Reduced, but not what anyone comes to a sale for.
POOR_EXAMPLE = re.compile(
    r"second\b|seconds\b|refurb|ex[- ]display|open box|sample|gift|swatch|\bstraps?\b|cable|voucher|\bset\b|\bsocks?\b|mystery|pendant|earrings?|necklace|bracelet"
    r"|\bwomen|\bladies|\bgirls?\b|\bboys\b|\bkids\b|toddler", re.I)


# In a baby shop, sets, socks and clothes for boys or girls are the point.
POOR_BABY_EXAMPLE = re.compile(
    r"second\b|seconds\b|refurb|ex[- ]display|open box|sample|gift|swatch|spare|replacement|voucher|mystery|maternity|nursing|\bwomen|\bladies|advent", re.I)


def words_of(link):
    return re.sub(r"\s+", " ", link.get_text(" ", strip=True)).strip()


def find_link(soup, home, baby=False):
    """The homepage's link to its sale and that link's words, or (None, ""). A plain "Sale" comes first."""
    best, best_score, best_words = None, 0, ""
    unwanted = re.compile(NOT_THE_SALE.pattern.replace("|kids|child", "|maternity"), re.I) if baby else NOT_THE_SALE
    host = urlsplit(home).netloc.removeprefix("www.")
    outlets = {link["href"] for link in soup.find_all("a", href=True) if re.search(r"\boutlet\b", words_of(link), re.I)}
    for link in soup.find_all("a", href=True):
        url = urldefrag(urljoin(home, link["href"].strip()))[0]
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not f".{parts.netloc}".endswith(f".{host}"):
            continue
        if parts.path.strip("/") in ("", urlsplit(home).path.strip("/")) or ONE_ITEM.search(parts.path) or link["href"] in outlets:
            continue
        words = words_of(link)
        path = re.sub(r"[-_/.]+", " ", parts.path)
        said, addressed = len(words) < 60 and SALE.search(words), SALE.search(path)
        if not said and not addressed or unwanted.search(words) or not said and unwanted.search(path):
            continue
        score = 10 - min(len(parts.path.strip("/").split("/")), 5) - bool(parts.query)
        score += 6 * bool(SIMPLE.fullmatch(words)) + 4 * bool(re.search(r"/sale/?$", parts.path))
        score += 2 * bool(re.search(r"\bbaby\b" if baby else r"\bmens?\b", f"{words} {path}", re.I)) - 5 * bool(re.search(r"\bwomens?\b", path, re.I))
        if score > best_score:
            best, best_score, best_words = url, score, words
    return best, best_words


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


def old_and_new(box):
    """(was, now) from the prices in one item, or None, and whether that is certain. The "you save" amount and monthly payments are not prices."""
    text = re.sub(r"£\s?[\d.,]+\s?(?:/|x|per|a|p)\s?(?:month|mth|mo|m)\b", " ", box.get_text(" ", strip=True), flags=re.I)
    text = re.sub(r"\b(?:save|saving)\W{0,3}£\s?[\d.,]+", " ", text, flags=re.I)
    prices = set(amounts(text))
    if len(prices) < 2:
        return None
    was = max(prices)
    lower = prices - {was}
    saved = [n for n in lower if any(abs(was - n - other) < 0.02 for other in lower)]
    return was, max(saved or lower), len(prices) == 2


def reductions(soup):
    """[(percent off, element)] for each item that shows an old and a new price, or a "-20%" label."""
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
        pair = old_and_new(box)
        if not pair:
            continue
        cut = 100 * (pair[0] - pair[1]) / pair[0]
        if 5 <= cut <= 90 and not any(id(parent) in seen for parent in box.parents):
            found.append((cut, box))
    if len(found) < FEWEST_ITEMS:
        labels = [(node, LABEL.fullmatch(re.sub(r"\s+", " ", node).strip())) for node in soup.find_all(string=re.compile("%"))]
        labels = [(int(label[1]), node.parent) for node, label in labels if label and 5 <= int(label[1]) <= 90]
        found = max(found, labels, key=len)
    return found


def good_name(words):
    return (8 <= len(words) <= 90 and " " in words and words[0].isalnum() and not MONEY.search(words)
            and not re.search(r"% ?off|add to|quick|wish|view|sale|colou?rs?\b|review|previous|next\b|from ", words, re.I))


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
        names = parent.find_all(["h2", "h3", "h4", "h5"]) + parent.find_all("a", href=True)
        item["title"] = item["title"] or next((w for tag in names if good_name(w := words_of(tag))), None)
        link = parent.find("a", href=True)
        if link and not re.match(r"#|javascript", link["href"]):
            item["url"] = item["url"] or urljoin(base, link["href"])
        if item["title"] and item["picture"]:
            break
    return item


def measure_page(soup, url, baby=False):
    """What a sale page in plain HTML shows: how many reduced items, how deep, and one example."""
    found = reductions(soup)
    known = []
    for cut, box in found[:60]:
        pair = old_and_new(box)
        item = item_around(box, url)
        if pair and pair[2] and 10 <= cut <= 80 and item["title"] and not (POOR_BABY_EXAMPLE if baby else POOR_EXAMPLE).search(item["title"]) and "£" in box.get_text():
            known.append({"title": item["title"], "off": round(cut), "now": pair[1], "was": pair[0],
                          "url": item["url"], "picture": item["picture"]})
    usual = statistics.median(d["was"] for d in known) if known else 0
    return {"items": len(found),
            "typical": round(statistics.median(cut for cut, _ in found)) if found else None,
            "picture": item_around(found[0][1], url)["picture"] if found else None,
            "deal": max((d for d in known if d["was"] >= usual), key=lambda d: (d["off"], d["was"]), default=None)}
