"""Read one shop: is a sale on, how deep is it, and which codes are open to everyone?"""

import re
import statistics
import time
from datetime import date, timedelta
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup, Comment
from protego import Protego

USER_AGENT = "sale-checker/0.1"
TIMEOUT = 20
MIN_DELAY = 2  # seconds between requests to one shop
MAX_DELAY = 30  # a shop asking for a longer gap than this is skipped
# A spread of pages finds the older, reduced stock without reading everything.
FEED_PAGES = (1, 2, 4, 8, 16)
FEED_PAGE_SIZE = 250
# The same choice a visitor makes in a Shopify country picker. GitHub's machines
# are in the US, so without it most shops show their US site.
UK_COOKIES = {"localization": "GB", "cart_currency": "GBP"}

CHALLENGE = re.compile(
    r"<title>\s*(just a moment|access denied|attention required|pardon our interruption"
    r"|robot or human|are you a robot|verify you are human)|px-captcha|/_incapsula_resource"
    r"|captcha-delivery\.com|cf-chl-", re.I)

UP_TO = re.compile(r"\b(?:up ?to (\d{1,2})\s?% (?:off|discount)|save up ?to (\d{1,2})\s?%)", re.I)
EXTRA = re.compile(r"\b(?:extra|further|additional) (\d{1,2})\s?%", re.I)
FLAT = re.compile(r"(?<!\d)(\d{1,2})\s?% off\b", re.I)
FURTHER = re.compile(r"\bfurther (?:reductions|markdowns)\b", re.I)
SALE_ON = re.compile(r"\bsale (?:is )?(?:now )?(?:on|live)\b(?! orders)", re.I)
# "Christmas offers" and "seasonal offers" are often gift pages, so they don't count.
NAMED_SALE = re.compile(
    r"\b(?!(?:christmas|seasonal) offers)(winter|summer|spring|autumn|mid[- ]season|end of season|seasonal|christmas|boxing day"
    r"|new year|january|archive|black friday|cyber monday) (?:sale|offers)\b|\b(black friday)\b", re.I)
# Months in which a sale's name can be true; old links stay on pages for months.
IN_SEASON = {
    "winter": {11, 12, 1, 2, 3}, "christmas": {11, 12, 1}, "boxing day": {12, 1},
    "new year": {12, 1}, "january": {12, 1, 2}, "summer": {5, 6, 7, 8, 9},
    "spring": {3, 4, 5, 6}, "autumn": {8, 9, 10, 11}, "black friday": {11}, "cyber monday": {11, 12},
}
WHOLE_SHOP = re.compile(r"\bsale\b|\beverything\b|\bsite[- ]?wide\b|\bstore[- ]?wide\b|\bselected\b", re.I)
ANY_OFFER = re.compile("|".join(p.pattern for p in (UP_TO, EXTRA, FLAT, FURTHER, SALE_ON, NAMED_SALE)), re.I)

PERSONAL_OFFER = re.compile(
    r"newsletter|sign(?:ing)?[ -]?up|subscri|mailing list|join (?:us|our|the)|first (?:order|purchase)"
    r"|new here|new customers?|student|unidays|student beans|refer a friend|welcome offer|blue light|\bmembers?\b"
    r"|\bapp\b", re.I)
SMALL_PRINT = re.compile(
    r"\b(?:not eligible|not applicable|cannot be|can't be|excluded from|excludes|has (?:now )?ended|outlet|book sale)\b", re.I)
# "At least 30% off" is a link to a price band, not a shop-wide offer.
PRICE_BAND = re.compile(r"\b(?:at least|over) \d{1,2}\s?% off\b", re.I)
PRICE = re.compile(r"[£$€]\s?\d")

MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
DAY = rf"\d{{1,2}}(?:st|nd|rd|th)? (?:of )?{MONTH}|{MONTH} \d{{1,2}}(?!\d)"
STARTS_LATER = re.compile(
    r"\bsale\b[^.|]{0,40}?\b(?:begins?|starts?|starting|launche?s?|launching|coming soon|opens)\b(?! now)[^.|]{0,40}",
    re.I)
ENDS = re.compile(
    rf"\b(?:ends|ending|until|must end)(?: on| at)? ((?:{DAY})|midnight|(?:mon|tues|wednes|thurs|fri|satur|sun)day"
    r"|boxing day|new year's (?:day|eve))", re.I)

OTHER_DEADLINE = re.compile(r"\b(?:delivery|shipping|returns?|exchanges?|dispatch|orders?)\b", re.I)

CODE = re.compile(r"(?i:\bcode)\s*(?i:is\b)?\s*[:\-–]?\s*[\"'“‘]?([A-Z][A-Z0-9]{2,19})\b")
# "50% off any candle" is a deal on one product, not a code for the shop.
ONE_PRODUCT = re.compile(r"\boff any\b", re.I)
# "Up to 75% off RRP" describes a discount shop all year round.
OFF_RRP = re.compile(r"\boff (?:the )?RRP\b", re.I)
NOT_CODES = {"ALL", "AND", "APPLIED", "BELOW", "CHECKOUT", "FOR", "NEEDED", "NECESSARY", "REQUIRED",
             "THE", "WITH", "YOUR"}

JEWELLERY = re.compile(r"\b(?:jewellery|diamonds?|rings|necklaces|earrings)\b", re.I)
WATCHES = re.compile(r"\bwatch(?:es)?\b", re.I)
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
    products = {}
    for page in FEED_PAGES:
        try:
            batch = read_feed_page(shop, base + str(page))
        except Unreadable:
            if not products:
                raise
            break
        products.update((p.get("id", (page, i)), p) for i, p in enumerate(batch))
        if len(batch) < FEED_PAGE_SIZE:
            break
    if not products:
        raise Unreadable("feed is empty")
    return measure(products.values())


def squash(text):
    return re.sub(r"\s+", " ", text).strip()


def surroundings(node, limit=250):
    """The text next to a piece of text, up to about a banner's length."""
    around = squash(str(node))
    for parent in node.parents:
        text = squash(parent.get_text(" ", strip=True))
        if len(text) > limit:
            break
        around = text
    return around


def find_offers(soup, today):
    """Sale wording in the page's visible text, without personal offers and small print."""
    offers = []
    for node in soup.find_all(string=re.compile(r"\bsale\b|%|\boffers\b|reductions|markdowns|black friday", re.I)):
        block = node.parent
        while block.parent and block.name in ("span", "strong", "b", "em", "a", "u", "i"):
            if len(block.parent.get_text(" ", strip=True)) > 200:
                break
            block = block.parent
        text = squash(block.get_text(" ", strip=True))[:300]
        if not ANY_OFFER.search(text) or text in offers:
            continue
        # "10% off" alone is often a pop-up whose next line says "when you sign up".
        plain = not (UP_TO.search(text) or EXTRA.search(text) or NAMED_SALE.search(text) or SALE_ON.search(text))
        if PERSONAL_OFFER.search(surroundings(node) if plain else text) or SMALL_PRINT.search(text):
            continue
        if plain and (PRICE_BAND.search(text) or PRICE.search(text)):
            continue
        if OFF_RRP.search(text) and not re.search(r"\bsale\b", text, re.I):
            continue
        if WOMENS.search(text) and not MENS.search(text):
            continue
        if JEWELLERY.search(text) and not WATCHES.search(text):
            continue
        if NAMED_SALE.search(text) and not sale_name(text, today):
            continue  # left over from another season
        if plain and len(text) > 200:
            continue
        offers.append(text)
    return offers


def find_codes(soup):
    """Discount codes open to everyone, each with the words around it."""
    codes = {}
    for node in soup.find_all(string=re.compile(r"\bcode\b", re.I)):
        if isinstance(node, Comment) or "<" in node:
            continue  # hidden markup, not shown on the page
        around = surroundings(node)
        if PERSONAL_OFFER.search(around) or ONE_PRODUCT.search(around) or not re.search(r"%|\boff\b|\bsale\b", around, re.I):
            continue
        for code in CODE.findall(around):
            if code not in NOT_CODES and len(codes) < 3:
                codes.setdefault(code, around)
    return codes


WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
HOLIDAYS = {"boxing day": "26 december", "christmas eve": "24 december", "christmas day": "25 december",
            "new year's eve": "31 december", "new year's day": "1 january", "new year": "1 january"}


def parse_day(text, today):
    """The date meant by "27th December", "Boxing Day", "tomorrow" or "Sunday", or None.

    A day and month fall in whichever year is nearest to today.
    """
    text = text.lower().replace("’", "'")
    found = re.search(rf"(\d{{1,2}})(?:st|nd|rd|th)? (?:of )?({MONTH})|({MONTH}) (\d{{1,2}})(?!\d)", text)
    if not found:
        for name, day in HOLIDAYS.items():
            if name in text:
                return parse_day(day, today)
        if re.search(r"\btomorrow\b", text):
            return today + timedelta(days=1)
        if re.search(r"\b(?:today|tonight|midnight)\b", text):
            return today
        for n, name in enumerate(WEEKDAYS):
            if name in text:
                return today + timedelta(days=(n - today.weekday()) % 7)
        return None
    day = int(found[1] or found[4])
    month = MONTHS.index((found[2] or found[3])[:3]) + 1
    days = []
    for year in (today.year - 1, today.year, today.year + 1):
        try:
            days.append(date(year, month, day))
        except ValueError:
            pass
    return min(days, key=lambda d: abs(d - today), default=None)


def find_upcoming(soup, today):
    """A sale announced for later: its date, or "soon" when no date is given."""
    for node in soup.find_all(string=re.compile(r"\bsale\b", re.I)):
        found = STARTS_LATER.search(squash(node.parent.get_text(" ", strip=True))[:300])
        if found and not PERSONAL_OFFER.search(found[0]):
            day = parse_day(found[0], today)
            if day is None:
                return "soon"
            if day > today:
                return day.isoformat()
    return None


def sale_name(text, today):
    for found in NAMED_SALE.finditer(text):
        if found[0].lower().endswith("offers") and len(text) > 60:
            continue  # "see our seasonal offers" in a paragraph is not a sale
        season = (found[1] or found[2]).lower()
        if today.month in IN_SEASON.get(season, {today.month}):
            return found[0].lower().capitalize()
    return None


def judge(soup, today):
    """Turn the homepage's wording into one answer about the shop."""
    offers = find_offers(soup, today)
    codes = find_codes(soup)
    upcoming = find_upcoming(soup, today)
    up_to = [int(a or b) for text in offers for a, b in UP_TO.findall(text)]
    # "Clearance up to 85% off" further down is not the size of the sale itself.
    of_sale = [int(a or b) for text in offers if re.search(r"\bsale\b", text, re.I)
               for a, b in UP_TO.findall(text)]
    up_to = of_sale or up_to
    extra = [int(n) for text in offers for n in EXTRA.findall(text)]
    names = [name for text in offers if (name := sale_name(text, today))]
    flat = [int(n) for text in offers if WHOLE_SHOP.search(text) or codes or names
            for n in FLAT.findall(EXTRA.sub("", UP_TO.sub("", text)))]
    flat = [n for n in flat if n >= (10 if codes else 15)]
    further = any(FURTHER.search(text) for text in offers)
    worded = names or further or any(SALE_ON.search(text) for text in offers)
    boxing_day = date(today.year, 12, 26)
    if names and all(name == "Boxing day sale" for name in names) and date(today.year, 12, 1) <= today < boxing_day:
        upcoming = upcoming or boxing_day.isoformat()  # with no discount shown, the name is an announcement
    on = bool(up_to or extra or flat or (worded and not upcoming))
    parts = [part for text in offers for part in re.split(r"[|•/]|\. ", text) if not OTHER_DEADLINE.search(part)]
    ends = next((found[1] for part in parts if (found := ENDS.search(part))), None)
    ends_on = parse_day(ends, today) if ends else None
    return {
        "on": on,
        "up_to": max(up_to, default=None),
        "flat": max(flat, default=None),
        "extra": max(extra, default=None),
        "further": further,
        "name": names[0] if names else None,
        "ends": ends if on else None,
        "ends_on": ends_on.isoformat() if on and ends_on else None,
        "codes": list(codes),
        "upcoming": None if on else upcoming,
        "wording": offers[:5] + list(codes.values()),
    }


SALE_WORD = re.compile(r"\b(?:sale|clearance|reduc|markdown|offers?|discount|soldes|archive|last chance|up to|% off)\b|\d%", re.I)


def look_for_clues(shop, url, soup, today):
    """Temporary: what a shop with no detected sale shows elsewhere."""
    links = {}
    for a in soup.find_all("a", href=True):
        words = squash(a.get_text(" ", strip=True))[:60]
        path = urlsplit(urljoin(url, a["href"])).path
        if re.search(r"\bsale\b|clearance|outlet|offers|reduc", words + " " + re.sub(r"[-_/]", " ", path), re.I):
            links.setdefault(urljoin(url, a["href"]).split("?")[0], words)
    alts = [i.get("alt")[:80] for i in soup.find_all(alt=True) if SALE_WORD.search(i.get("alt"))][:4]
    texts = []
    for node in soup.find_all(string=SALE_WORD):
        words = squash(str(node))[:90]
        if words not in texts:
            texts.append(words)
    found = {"links": list(links.items())[:8], "alts": alts, "texts": texts[:10]}
    best = next((u for u, w in links.items() if re.fullmatch(r"(?:shop |view |the |all |mens? |winter |boxing day |christmas )*sale(?: now on)?", w, re.I)), None) \
        or next((u for u in links if re.search(r"/(?:mens-|winter-|all-)?sale/?$", u)), None)
    if best and urlsplit(best).netloc == urlsplit(url).netloc:
        try:
            page = shop.get(best)
            s2 = BeautifulSoup(page.text, "html.parser")
            for tag in s2(["script", "style", "noscript", "template"]):
                tag.decompose()
            body = s2.get_text(" ", strip=True)
            found["page"] = {"url": page.url, "h1": [squash(h.get_text(" ", strip=True))[:60] for h in s2.find_all("h1")][:2],
                "offers": [o[:80] for o in find_offers(s2, today)[:4]], "chars": len(body),
                "count": re.findall(r"\b\d[\d,]* (?:products?|items?|results?|styles?)\b", body, re.I)[:3],
                "struck": len(s2.find_all(["s", "del", "strike"])),
                "was": len(s2.find_all(class_=re.compile(r"compare|was-?price|old-?price|price-?-?old|rrp|strike|line-through|on-sale", re.I))),
                "prices": len(re.findall(r"£\s?\d", body)), "badges": len(re.findall(r"\d\d?% ?off|-\d\d?%", body, re.I))}
        except Unreadable as error:
            found["page"] = {"url": best, "error": str(error)}
    return found


def read_homepage(shop, url, today):
    response = shop.get(url)
    html = response.text
    if CHALLENGE.search(html):
        raise Unreadable("bot challenge page")
    soup = BeautifulSoup(html, "html.parser")
    title = squash(soup.title.get_text())[:80] if soup.title else None
    for tag in soup(["script", "style", "noscript", "template", "title"]):
        tag.decompose()
    clues = look_for_clues(shop, response.url, soup, today)
    text = soup.get_text(" ", strip=True)
    if len(text) < 500:
        raise Unreadable(f"almost no text without JavaScript ({len(text)} characters)")
    country = re.search(r'Shopify\.country\s*=\s*"(\w+)"', html)
    return {"final_url": response.url, "country": country and country[1], "title": title, "clues": clues, **judge(soup, today)}


def read(entry, today, shop=None):
    """One reading. "ok" is false when nothing can be concluded, which never means "no sale"."""
    shop = shop or Shop()
    try:
        found = {"ok": True, "source": "banner", "share": None, "typical": None,
                 **read_homepage(shop, entry["url"], today)}
        if entry["feed"] is True and not found["on"]:
            try:
                feed = read_feed(shop, found["final_url"])
            except Unreadable as error:
                return {**found, "ok": False, "reason": f"feed: {error}"}
            found.update(source="feed", share=feed["reduced_share"], typical=feed["typical_discount"])
        elif entry["feed"] and found["on"]:
            try:
                feed = read_feed(shop, found["final_url"])
                found.update(share=feed["reduced_share"], typical=feed["typical_discount"])
            except Unreadable:
                pass  # the sale is known; it only goes without these two figures
        return found
    except Unreadable as error:
        return {"ok": False, "reason": str(error)}
    except Exception as error:  # one odd shop must not lose the other results
        return {"ok": False, "reason": f"check failed: {type(error).__name__}: {error}"}
