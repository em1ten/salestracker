import json
from datetime import date

import pytest
import requests
from bs4 import BeautifulSoup

import reader

HOME = "https://shop.test"
TODAY = date(2026, 12, 24)
ENTRY = {"name": "x", "url": HOME, "feed": True}
FILLER = "<p>" + "Good clothes for men. " * 40 + "</p>"


def reply(status=200, body="", location=None):
    r = requests.Response()
    r.status_code = status
    r._content = body.encode()
    r.encoding = "utf-8"
    if location:
        r.headers["Location"] = location
    return r


class FakeSession:
    def __init__(self, pages):
        self.pages, self.headers, self.cookies, self.seen = pages, {}, {}, []

    def get(self, url, **_):
        self.seen.append(url)
        r = self.pages.get(url, reply(404))
        r.url = url
        return r


def shop(pages):
    return reader.Shop(FakeSession(pages), sleep=lambda _: None)


def product(price, was, available=True, **extra):
    return {"title": "Shirt", "variants": [
        {"price": price, "compare_at_price": was, "available": available}], **extra}


def judge(html, today=TODAY):
    return reader.judge(BeautifulSoup(html, "html.parser"), today)


@pytest.mark.parametrize("html,expected", [
    ("<div>Up to <b>50% off</b></div>", {"up_to": 50}),
    ("<p>WINTER SALE - UP TO 40% OFF - ends Boxing Day</p>", {"up_to": 40, "name": "Winter sale", "ends": "Boxing Day"}),
    ("<p>UP TO 50% OFF SALE | FREE UK DELIVERY UNTIL 28 DEC</p>", {"up_to": 50, "ends": None, "ends_on": None}),
    ("<p>Extra 20% off with code EXTRA20</p>", {"extra": 20, "codes": ["EXTRA20"], "flat": None}),
    ("<div><p>Use code</p><b>WINTER</b><p>for 15% off</p></div>", {"flat": 15, "codes": ["WINTER"]}),
    ("<p>The Winter Sale: Further Reductions</p>", {"further": True}),
    ("<p>SALE | Furniture 15% Off</p>", {"flat": 15}),
    ("<p>SHOP WINTER SALE. SAVE UP TO 50%.</p>", {"up_to": 50}),
    ("<p>Sale | Rugs up to 30% off</p><p>Clearance up to 85% off</p>", {"up_to": 30}),
    ("<p>Now on sale, upto 50% off</p>", {"up_to": 50}),
    ("<h2>Winter Sale</h2><p>20% off all lamps</p>", {"flat": 20, "up_to": None}),
    ("<p>Up to 20% off selected | Use code: TREAT</p>", {"up_to": 20, "codes": ["TREAT"]}),
    ("<p>Boxing Day Sale up to 70% off RRP</p>", {"up_to": 70}),
    ("<p>Sales are live | Up to -50% off</p>", {"up_to": 50, "flat": None}),
    ("<p>Winter offers. NO CODE NEEDED</p>", {"codes": []}),
    ("<div><p>Up to 40% off</p><p>Sign up to our newsletter</p></div>", {"up_to": 40}),
])
def test_sale_wording(html, expected):
    found = judge(html)
    assert found["on"] and expected.items() <= found.items()


@pytest.mark.parametrize("html", [
    "<a>Sale</a>",
    "<p>Sign up for 10% off</p>",
    "<div><h2>20% off everything</h2><p>when you join our newsletter</p></div>",
    "<p>15% off everything for students</p>",
    "<p>Get 15% off everything on your first order</p>",
    "<div><p>Join our newsletter</p><p>Use code HELLO10 for 10% off</p></div>",
    "<p>Use code APP15 for 15% off your next app order</p>",
    "<a>At least 30% off sale</a>",
    "<p>Shirt £111 £185 40% off sale</p>",
    "<p>Bundles are not eligible for further reductions.</p>",
    "<a>Women's: up to 50% off</a>",
    "<a>Summer Sale</a>",
    "<p>Outlet: up to 60% off factory seconds</p>",
    "<p>Up to 50% off jewellery</p>",
    "<p>Enjoy 50% off any reeds when you spend £60. Use code: REEDS</p>",
    "<a>Christmas offers</a>",
    "<p>Up to 0% off</p>",
    "<p>20% off platinum wedding rings, use code WED20</p>",
    "<p>We stock hundreds of brands with up to 75% off RRP</p>",
    "<p>New here? Enjoy 20% off. Code: CBNEW</p>",
    "<!-- 20% off with code HIDDEN20 -->",
    "<textarea>&lt;p&gt;20% off with code HIDDEN20&lt;/p&gt;</textarea>",
    "<p>Black Friday sale: up to 50% off</p>",
    "<p>Need help? Message, call or email us about delivery, returns and any of our seasonal offers</p>",
    "<p>10% off* App! Code: APP10</p>",
    "<a>Black Friday</a>",
    "<p>One brand 20% off</p>",
    "<p>The winter sale has now ended</p>",
])
def test_not_a_sale(html):
    found = judge(html)
    assert not found["on"] and not found["codes"]


def test_announced_sale_is_not_on_until_its_day():
    html = "<h2>Retail Winter Sale 2026</h2><p>The Winter Sale begins from Sunday 27th December onward.</p>"
    found = judge(html)
    assert (found["on"], found["upcoming"]) == (False, "2026-12-27")
    found = judge(html, date(2026, 12, 27))
    assert (found["on"], found["upcoming"]) == (True, None)


def test_measure_ignores_womenswear_and_sold_out():
    products = [product("50", "100"), product("100", None), product("10", "100", available=False),
                product("10", "100", tags=["Women"]), product("80", "100", tags=["Women", "Men"])]
    assert reader.measure(products) == {
        "in_stock_menswear": 3, "reduced": 2, "reduced_share": 67, "typical_discount": 35}


def test_robots_disallow_stops_the_request():
    s = shop({HOME + "/robots.txt": reply(body="User-agent: *\nDisallow: /")})
    assert reader.read(ENTRY, TODAY, s)["reason"] == "robots.txt disallows it"
    assert s.session.seen == [HOME + "/robots.txt"]


def test_refusal_is_not_retried():
    s = shop({HOME + "/robots.txt": reply(403)})
    assert "robots.txt refused" in reader.read(ENTRY, TODAY, s)["reason"]
    assert len(s.session.seen) == 1


def test_redirect_checks_robots_on_the_new_host():
    s = shop({HOME: reply(302, location="https://other.test/"),
              "https://other.test/robots.txt": reply(body="User-agent: *\nDisallow: /")})
    assert not reader.read(ENTRY, TODAY, s)["ok"]
    assert "https://other.test/" not in s.session.seen


@pytest.mark.parametrize("body", ["<title>Just a moment...</title>" + FILLER, "<div id=root></div>"])
def test_challenge_and_empty_pages_are_unreadable(body):
    assert not reader.read(ENTRY, TODAY, shop({HOME: reply(body=body)}))["ok"]


def test_feed_decides_only_when_the_homepage_mentions_no_sale():
    feed = HOME + "/products.json?limit=250&page=1"
    pages = {feed: reply(body=json.dumps({"products": [product("50", "100")]}))}
    s = shop({**pages, HOME: reply(body=FILLER + "<p>Up to 50% off</p>")})
    found = reader.read(ENTRY, TODAY, s)
    assert (found["source"], found["on"], found["share"], found["typical"]) == ("banner", True, 100, 50)
    found = reader.read(ENTRY, TODAY, shop({**pages, HOME: reply(body=FILLER)}))
    assert (found["source"], found["share"], found["typical"]) == ("feed", 100, 50)


def test_rating_only_feed_never_starts_a_sale():
    feed = HOME + "/products.json?limit=250&page=1"
    pages = {feed: reply(body=json.dumps({"products": [product("50", "100")]}))}
    pages[HOME] = reply(body=FILLER)
    assert not reader.read({**ENTRY, "feed": "rating"}, TODAY, shop(pages))["on"]


def test_announced_sale_survives_an_unreadable_feed():
    found = reader.read(ENTRY, TODAY, shop({HOME: reply(body=FILLER + "<p>Up to 50% off</p>")}))
    assert found["ok"] and found["on"] and found["share"] is None


def test_unreadable_feed_is_unknown_not_no_sale():
    assert not reader.read(ENTRY, TODAY, shop({HOME: reply(body=FILLER)}))["ok"]


@pytest.mark.parametrize("text,expected", [
    ("Sunday 27th December", date(2026, 12, 27)), ("January 2", date(2027, 1, 2)),
    ("Boxing Day", date(2026, 12, 26)), ("New Year’s Day", date(2027, 1, 1)),
    ("tomorrow", date(2026, 12, 25)), ("Sunday", date(2026, 12, 27)), ("a while", None),
])
def test_parse_day(text, expected):
    assert reader.parse_day(text, TODAY) == expected


@pytest.mark.parametrize("html,expected", [
    ("<p>Our winter sale starts Boxing Day</p>", "2026-12-26"),
    ("<h2>Boxing Day Sale</h2>", "2026-12-26"),
    ("<p>Winter sale coming soon</p>", "soon"),
])
def test_announcements(html, expected):
    found = judge(html)
    assert (found["on"], found["upcoming"]) == (False, expected)


def test_example_deal_is_in_stock_and_hides_prices_without_tax():
    def item(was, now, title="Wool coat", **extra):
        return {**product(str(now), str(was), **extra), "title": title, "handle": "coat"}
    deal = reader.pick_deal([item(100, 60), item(20, 5, "Gift set"), item(100, 40, available=False)], HOME, "GBP")
    assert (deal["title"], deal["off"], deal["now"], deal["url"]) == ("Wool coat", 40, 60, HOME + "/products/coat")
    assert reader.pick_deal([item(354.17, 208.33)], HOME, "GBP")["now"] is None
    assert reader.pick_deal([item(100, 60)], HOME, "EUR")["now"] is None


@pytest.mark.parametrize("html, expected", [
    ("<p>The selection changes on December 31st, and the full sale will end on January 10th</p>", {"on": True, "ends_on": "2027-01-10"}),
    ("<div><h2>January Sale</h2><p>First wave until January 8. New deals run until January 20.</p></div>", {"on": True, "ends_on": "2027-01-20"}),
    ("<p>CHRISTMAS SALE Ends 23 December</p>", {"on": False}),
    ("<p>CHRISTMAS SALE Ends 23 December · JANUARY SALE Ends 31 January</p>", {"on": True, "ends_on": "2027-01-31"}),
    ("<p>Our holiday sale ends today!</p>", {"on": True, "ends_on": "2026-12-27"}),
    ("<h2>Winter Sale</h2><p>90% Off or More</p>", {"on": True, "flat": None}),
    ("<h2>Winter Sale</h2><p>Buy one get one 50% off</p>", {"on": True, "flat": None}),
    ("<p>WINTER SALE UP TO 40%* OFF</p>", {"on": True, "up_to": 40, "flat": None}),
])
def test_named_sales_and_their_last_day(html, expected):
    found = judge(html, date(2026, 12, 27))
    assert {key: found[key] for key in expected} == expected


def test_a_store_that_always_has_deals_needs_a_named_sale():
    items = "".join(f"<li><h3>Good game {n}</h3><s>£20</s> <b>£10</b></li>" for n in range(9))
    for words, on in (("Winter Sale", True), ("Specials", False)):
        body = f'<p>{words}</p><a href="/sale">Sale</a>' + "All about our store. " * 40
        found = reader.read({"url": "https://shop.example/", "feed": False, "named": True}, date(2026, 12, 27),
                            shop({"https://shop.example/": reply(body=body), "https://shop.example/sale": reply(body=items)}))
        assert found["ok"] and found["on"] is on


def test_a_free_size_is_never_the_example():
    item = product("80", "100", handle="jacket", images=[])
    item["variants"].append({"price": "0.00", "compare_at_price": None, "available": True})
    assert reader.pick_deal([item], "https://shop.example/", "GBP")["now"] == 80


def test_a_code_named_for_a_first_order_is_left_out():
    assert judge("<p>Save 15% off with code FIRST15</p><p>Extra 10% off sale with code EXTRA10</p>")["codes"] == ["EXTRA10"]
