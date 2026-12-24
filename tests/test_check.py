import json

import pytest
import requests
from bs4 import BeautifulSoup

import check

HOME = "https://shop.test"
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
    return check.Shop(FakeSession(pages), sleep=lambda _: None)


def product(price, was, available=True, **extra):
    return {"title": "Shirt", "variants": [
        {"price": price, "compare_at_price": was, "available": available}], **extra}


def offers(html):
    return check.find_offers(BeautifulSoup(html, "html.parser"))


@pytest.mark.parametrize("html,expected", [
    ("<div>Up to <b>50% off</b></div>", ["Up to 50% off"]),
    ("<p>Extra 20% off with code EXTRA20</p>", ["Extra 20% off with code EXTRA20"]),
    ("<p>The Winter Sale</p>", ["The Winter Sale"]),
    ("<p>30% off knitwear</p>", ["30% off knitwear"]),
    ("<p>Sign up for 10% off</p>", []),
    ("<div><h2>10% off</h2><p>when you join our newsletter</p></div>", []),
    ("<p>15% off for students</p>", []),
    ("<p>Get 10% off your first order</p>", []),
    ("<a>Sale</a>", []),
    ("<a>At least 30% off</a>", []),
    ("<p>Bundles are not eligible for further reductions.</p>", []),
    ("<p>Use code APP15 for 15% off your next app order</p>", []),
    ("<a>Women's: up to 50% off</a>", []),
    ("<div><p>Up to 40% off</p><p>Sign up to our newsletter</p></div>", ["Up to 40% off"]),
])
def test_offers(html, expected):
    assert offers(html) == expected


def test_measure_ignores_womenswear_and_sold_out():
    products = [product("50", "100"), product("100", None), product("10", "100", available=False),
                product("10", "100", tags=["Women"]), product("80", "100", tags=["Women", "Men"])]
    assert check.measure(products) == {
        "in_stock_menswear": 3, "reduced": 2, "reduced_share": 67, "typical_discount": 35}


def test_robots_disallow_stops_the_request():
    s = shop({HOME + "/robots.txt": reply(body="User-agent: *\nDisallow: /")})
    result = check.check({"name": "x", "url": HOME, "feed": True}, s)
    assert result["homepage"]["reason"] == "robots.txt disallows it"
    assert result["feed"]["reason"] == "robots.txt disallows it"
    assert s.session.seen == [HOME + "/robots.txt"]


def test_refusal_is_not_retried():
    s = shop({HOME + "/robots.txt": reply(403)})
    result = check.check({"name": "x", "url": HOME, "feed": True}, s)
    assert "robots.txt refused" in result["homepage"]["reason"]
    assert len(s.session.seen) == 1


def test_redirect_checks_robots_on_the_new_host():
    s = shop({HOME: reply(302, location="https://other.test/"),
              "https://other.test/robots.txt": reply(body="User-agent: *\nDisallow: /")})
    assert not check.attempt(check.read_homepage, s, HOME)["ok"]
    assert "https://other.test/" not in s.session.seen


def test_challenge_and_empty_pages_are_unreadable():
    for body in ("<title>Just a moment...</title>" + FILLER, "<div id=root></div>"):
        assert not check.attempt(check.read_homepage, shop({HOME: reply(body=body)}), HOME)["ok"]


def test_whole_check_and_summary():
    feed = json.dumps({"products": [product("50", "100")]})
    s = shop({HOME: reply(body=FILLER + "<p>Up to 50% off</p>"),
              HOME + "/products.json?limit=250&page=1": reply(body=feed)})
    summary = check.summarise([check.check({"name": "x", "url": HOME, "feed": True}, s)])
    assert "| x | not stated | Yes: 100% of 1 reduced, typically 50% off | Yes: Up to 50% off |" in summary


def test_feed_that_fails_part_way_is_kept_as_incomplete(monkeypatch):
    monkeypatch.setattr(check, "FEED_PAGE_SIZE", 1)
    url = HOME + "/products.json?limit=1&page="
    s = shop({url + "1": reply(body=json.dumps({"products": [product("50", "100")]})),
              url + "2": reply(429)})
    feed = check.read_feed(s, HOME)
    assert (feed["products"], feed["complete"]) == (1, False)


@pytest.mark.parametrize("home,expected", [
    ({"country": "GB", "currency": "GBP", "final_url": HOME}, "UK"),
    ({"country": "US", "currency": "USD", "final_url": HOME + "/en-us"}, "US"),
    ({"country": None, "currency": None, "final_url": HOME + "/GB/en/"}, "UK"),
    ({"country": None, "currency": None, "final_url": HOME}, "not stated"),
])
def test_site_version(home, expected):
    assert check.version_cell({"ok": True, **home}) == expected


@pytest.mark.parametrize("html,expected", [
    ("<p>Extra 20% off sale. Use code: EXTRA20</p>", ["EXTRA20"]),
    ("<div><p>Use code</p><b>WINTER</b><p>for 15% off</p></div>", ["WINTER"]),
    ("<p>NO CODE NEEDED</p>", []),
    ("<p>Enter your code at checkout</p>", []),
    ("<div><p>Join our newsletter</p><p>Use code HELLO10</p></div>", []),
    ("<p>Use code APP15 for 15% off your next app order</p>", []),
])
def test_codes(html, expected):
    assert list(check.find_codes(BeautifulSoup(html, "html.parser"))) == expected
