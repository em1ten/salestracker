"""Check which shops can be read, through the Shopify feed and the homepage."""

import json
import re
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup
from protego import Protego

USER_AGENT = "sale-checker/0.1"
TIMEOUT = 25
MIN_DELAY = 2  # seconds between requests to one shop
MAX_DELAY = 30  # a shop asking for a longer gap than this is skipped
MAX_FEED_PAGES = 40
FEED_PAGE_SIZE = 250
# The same choice a visitor makes in a Shopify country picker. GitHub's machines
# are in the US, so without it most shops show their US site.
UK_COOKIES = {"localization": "GB", "cart_currency": "GBP"}

CHALLENGE = re.compile(
    r"<title>\s*(just a moment|access denied|attention required|pardon our interruption"
    r"|robot or human|are you a robot|verify you are human)|px-captcha|/_incapsula_resource"
    r"|captcha-delivery\.com|cf-chl-", re.I)

STRONG_OFFER = re.compile(
    r"\bup to \d{1,2}\s?% (?:off|discount)|\b(?:extra|further|additional) \d{1,2}\s?%"
    r"|\bfurther (?:reductions|markdowns)\b|\bsale (?:is )?(?:now )?(?:on|live)\b(?! orders)"
    r"|\b(?:winter|summer|spring|autumn|mid[- ]season|end of season|seasonal|christmas|boxing day"
    r"|new year|january|archive|black friday|cyber monday) sale\b|\bblack friday\b", re.I)
WEAK_OFFER = re.compile(r"\b\d{1,2}\s?% off\b", re.I)
PERSONAL_OFFER = re.compile(
    r"newsletter|sign(?:ing)?[ -]?up|subscri|mailing list|join (?:us|our|the)|first (?:order|purchase)"
    r"|student|unidays|student beans|refer a friend|welcome offer|blue light|download (?:the|our) app|\bapp (?:orders?|only|exclusive)", re.I)
SMALL_PRINT = re.compile(r"\b(?:not eligible|not applicable|cannot be|can't be|excluded from|excludes)\b", re.I)
# "At least 30% off" is a link to a price band, not a shop-wide offer.
PRICE_BAND = re.compile(r"\bat least \d{1,2}\s?% off\b", re.I)
CODE = re.compile(r"(?i:\bcode)\s*(?i:is\b)?\s*[:\-–]?\s*[\"'“‘]?([A-Z][A-Z0-9]{2,19})\b")
NOT_CODES = {"ALL", "AND", "APPLIED", "BELOW", "CHECKOUT", "FOR", "NEEDED", "NECESSARY", "REQUIRED",
             "THE", "WITH", "YOUR"}

WOMENS = re.compile(r"\b(?:women|womens|women's|womenswear|ladies)\b", re.I)
MENS = re.compile(r"\b(?:men|mens|men's|menswear|unisex)\b", re.I)
NOT_CLOTHES = re.compile(r"gift ?card|voucher|shipping|insurance|homeware|candle|book", re.I)


class Unreadable(Exception):
    """The page gave no usable answer. Never means that there is no sale."""


class Shop:
    """Polite access to one shop: robots.txt first, one request at a time."""

    def __init__(self, session=None, sleep=time.sleep):
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en-GB,en;q=0.9"})
        self.session.cookies.update(UK_COOKIES)
        self.sleep = sleep
        self.robots = {}
        self.requested = False

    def _request(self, url, delay=MIN_DELAY):
        if self.requested:
            self.sleep(delay)
        self.requested = True
        for retry in (True, False):
            try:
                return self.session.get(url, timeout=TIMEOUT, allow_redirects=False)
            except requests.RequestException as error:
                if not retry:
                    raise Unreadable(f"no connection ({type(error).__name__})") from error
                self.sleep(delay)

    def _rules(self, origin):
        if origin not in self.robots:
            try:
                self.robots[origin] = self._read_rules(origin)
            except Unreadable as error:
                self.robots[origin] = error
        rules = self.robots[origin]
        if isinstance(rules, Unreadable):
            raise rules
        return rules

    def _read_rules(self, origin):
        url = origin + "/robots.txt"
        for _ in range(6):
            response = self._request(url)
            if response.is_redirect:
                url = urljoin(url, response.headers["Location"])
                continue
            if response.status_code in (401, 403, 429) or response.status_code >= 500:
                raise Unreadable(f"robots.txt refused (HTTP {response.status_code})")
            if response.status_code >= 400:
                return Protego.parse("")
            if CHALLENGE.search(response.text):
                raise Unreadable("robots.txt refused (bot challenge)")
            return Protego.parse(response.text)
        raise Unreadable("robots.txt redirects too often")

    def get(self, url):
        """Fetch a page, checking robots.txt again at every redirect."""
        for _ in range(6):
            parts = urlsplit(url)
            rules = self._rules(f"{parts.scheme}://{parts.netloc}")
            if not rules.can_fetch(url, USER_AGENT):
                raise Unreadable("robots.txt disallows it")
            delay = max(MIN_DELAY, rules.crawl_delay(USER_AGENT) or 0)
            if delay > MAX_DELAY:
                raise Unreadable(f"robots.txt asks for {delay:.0f}s between requests")
            response = self._request(url, delay)
            if response.is_redirect:
                url = urljoin(url, response.headers["Location"])
                continue
            if response.status_code != 200:
                raise Unreadable(f"HTTP {response.status_code}")
            return response
        raise Unreadable("redirects too often")


def is_menswear(product):
    tags = product.get("tags") or []
    if isinstance(tags, str):
        tags = tags.split(",")
    text = " | ".join([product.get("title") or "", product.get("product_type") or "", *tags])
    if NOT_CLOTHES.search(product.get("product_type") or ""):
        return False
    return bool(MENS.search(text)) or not WOMENS.search(text)


def discount(product):
    """Largest discount in percent on an in-stock variant; None if sold out."""
    found = None
    for variant in product.get("variants") or []:
        if not variant.get("available", True):
            continue
        price = float(variant.get("price") or 0)
        was = float(variant.get("compare_at_price") or 0)
        cut = 100 * (was - price) / was if was > price > 0 else 0
        found = max(found or 0, cut)
    return found


def measure(products):
    cuts = [discount(p) for p in products if is_menswear(p)]
    cuts = [c for c in cuts if c is not None]
    reduced = [c for c in cuts if c >= 1]
    return {
        "in_stock_menswear": len(cuts),
        "reduced": len(reduced),
        "reduced_share": round(100 * len(reduced) / len(cuts)) if cuts else None,
        "typical_discount": round(statistics.median(reduced)) if reduced else None,
    }


def read_feed_page(shop, url):
    try:
        return shop.get(url).json()["products"]
    except (ValueError, KeyError, TypeError) as error:
        raise Unreadable("not a Shopify feed") from error


def read_feed(shop, home):
    parts = urlsplit(home)
    base = f"{parts.scheme}://{parts.netloc}/products.json?limit={FEED_PAGE_SIZE}&page="
    products, complete = [], False
    for page in range(1, MAX_FEED_PAGES + 1):
        try:
            batch = read_feed_page(shop, base + str(page))
        except Unreadable:
            if not products:
                raise
            break  # keep what was read; the result says it is incomplete
        products += batch
        if len(batch) < FEED_PAGE_SIZE:
            complete = True
            break
    if not products:
        raise Unreadable("feed is empty")
    return {"products": len(products), "complete": complete, **measure(products)}


def find_offers(soup):
    """Shop-wide offers in the page's visible text, without personal ones."""
    offers = []
    for node in soup.find_all(string=WEAK_OFFER) + soup.find_all(string=STRONG_OFFER):
        block = node.parent
        while block.parent and block.name in ("span", "strong", "b", "em", "a", "u", "i"):
            if len(block.parent.get_text(" ", strip=True)) > 200:
                break
            block = block.parent
        text = re.sub(r"\s+", " ", block.get_text(" ", strip=True))
        context = text
        if not STRONG_OFFER.search(text):
            # "10% off" alone is often a pop-up whose next line says "when you sign up".
            for parent in block.parents:
                around = parent.get_text(" ", strip=True)
                if len(around) > 250:
                    break
                context = around
        if PERSONAL_OFFER.search(context) or SMALL_PRINT.search(text):
            continue
        if PRICE_BAND.search(text) and not STRONG_OFFER.search(text):
            continue
        if WOMENS.search(text) and not MENS.search(text):
            continue
        if text[:160].casefold() not in (o.casefold() for o in offers):
            offers.append(text[:160])
    return offers


def surroundings(node, limit=250):
    """The text next to a piece of text, up to about a banner's length."""
    around = str(node)
    for parent in node.parents:
        text = re.sub(r"\s+", " ", parent.get_text(" ", strip=True))
        if len(text) > limit:
            break
        around = text
    return around


def find_codes(soup):
    """Discount codes open to everyone, each with the banner it came from."""
    codes = {}
    for node in soup.find_all(string=re.compile(r"\bcode\b", re.I)):
        around = surroundings(node)
        if PERSONAL_OFFER.search(around):
            continue
        for code in CODE.findall(around):
            if code not in NOT_CODES:
                codes.setdefault(code, around[:160])
    return codes


def read_homepage(shop, url):
    response = shop.get(url)
    html = response.text
    if CHALLENGE.search(html):
        raise Unreadable("bot challenge page")
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    for tag in soup(["script", "style", "noscript", "template", "title"]):
        tag.decompose()
    text = soup.get_text(" ", strip=True)
    if len(text) < 500:
        raise Unreadable(f"almost no text without JavaScript ({len(text)} characters)")
    country = re.search(r'Shopify\.country\s*=\s*"(\w+)"', html)
    currency = re.search(r'Shopify\.currency\s*=\s*\{"active":"(\w+)"', html)
    return {
        "final_url": response.url,
        "title": title[:100],
        "text_length": len(text),
        "country": country and country[1],
        "currency": currency and currency[1],
        "offers": find_offers(soup)[:5],
        "codes": find_codes(soup),
    }


def attempt(read, *args):
    try:
        return {"ok": True, **read(*args)}
    except Unreadable as error:
        return {"ok": False, "reason": str(error)}
    except Exception as error:  # one odd shop must not lose the other results
        return {"ok": False, "reason": f"check failed: {type(error).__name__}: {error}"}


def check(entry, shop=None):
    shop = shop or Shop()
    home = attempt(read_homepage, shop, entry["url"])
    result = {"name": entry["name"], "url": entry["url"], "homepage": home, "feed": None}
    if entry["feed"]:
        result["feed"] = attempt(read_feed, shop, home.get("final_url") or entry["url"])
    return result


def feed_cell(feed):
    if feed is None:
        return "not tried"
    if not feed["ok"]:
        return "No: " + feed["reason"]
    share = feed["reduced_share"]
    text = "Yes: nothing in stock" if share is None else (
        f"Yes: {share}% of {feed['in_stock_menswear']} reduced")
    if feed["typical_discount"]:
        text += f", typically {feed['typical_discount']}% off"
    return text if feed["complete"] else text + f" (first {feed['products']} products only)"


def home_cell(home):
    if not home["ok"]:
        return "No: " + home["reason"]
    text = "Yes: " + (" / ".join(home["offers"][:2]) or "no sale wording")
    return text + (f" (codes: {', '.join(home['codes'])})" if home["codes"] else "")


def version_cell(home):
    """Which country's site was served, from the shop's own page or its address."""
    if not home["ok"]:
        return "-"
    if home["country"]:
        return "UK" if home["country"] == "GB" else home["country"]
    if home["currency"]:
        return "UK" if home["currency"] == "GBP" else home["currency"]
    path = urlsplit(home["final_url"]).path.lower().strip("/").split("/")
    return "UK" if {"gb", "uk", "en-gb", "gbp"} & set(path) else "not stated"


def summarise(results):
    feeds = sum(bool(r["feed"] and r["feed"]["ok"]) for r in results)
    homes = sum(r["homepage"]["ok"] for r in results)
    either = sum(bool(r["homepage"]["ok"] or (r["feed"] and r["feed"]["ok"])) for r in results)
    lines = [
        f"{either} of {len(results)} shops can be read: {homes} by homepage, {feeds} by feed.",
        "",
        "| Shop | Site version | Feed | Homepage |",
        "| --- | --- | --- | --- |",
    ]
    for r in results:
        cells = [r["name"], version_cell(r["homepage"]), feed_cell(r["feed"]), home_cell(r["homepage"])]
        lines.append("| " + " | ".join(c.replace("|", "/") for c in cells) + " |")
    return "\n".join(lines) + "\n"


def main():
    path, *names = sys.argv[1:] or ["shops.json"]
    entries = json.loads(Path(path).read_text())
    if names:
        entries = [e for e in entries if e["name"] in names]
    with ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(check, entries))
    summary = summarise(results)
    out = Path("out")
    out.mkdir(exist_ok=True)
    (out / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False))
    (out / "summary.md").write_text(summary)
    print(summary)
    print(json.dumps(results, ensure_ascii=False))


if __name__ == "__main__":
    main()
