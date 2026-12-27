import pytest
from bs4 import BeautifulSoup

import reader
import salepage
from test_reader import ENTRY, FILLER, HOME, TODAY, reply, shop

ITEM = """<li><a href="/p/{n}"><img src="/{n}.jpg"></a><h3><a href="/p/{n}">Wool overshirt {n}</a></h3>
<div class="price"><span class="price--was">£{was}.00</span> <span>£{now}.00</span></div></li>"""


def soup(html):
    return BeautifulSoup(html, "html.parser")


def items(count, was=100, now=60):
    return "<ul>" + "".join(ITEM.format(n=n, was=was, now=now) for n in range(count)) + "</ul>"


@pytest.mark.parametrize("links,expected", [
    ('<a href="/gb-en/sale">Sale</a><a href="/gb-en/sale/jackets">Sale jackets</a>', "/gb-en/sale"),
    ('<a href="/womens-sale">Women</a><a href="/mens-sale">Men</a>', "/mens-sale"),
    ('<a href="/product-category/outlet/">SALE</a>', "/product-category/outlet/"),
    ('<a href="/terms">Terms of Sale</a><a href="/products/sale-hat">Sale hat</a>', None),
    ('<a href="/sale">OUTLET</a><a href="/book-sale">Book Sale!</a>', None),
    ('<a href="https://other.test/sale">Sale</a>', None),
])
def test_find_link(links, expected):
    assert salepage.find_link(soup(links), HOME)[0] == (expected and HOME + expected)


def test_measure_page_gives_depth_and_an_example():
    found = salepage.measure_page(soup(items(10)), HOME)
    assert (found["items"], found["typical"]) == (10, 40)
    assert found["deal"] == {"title": "Wool overshirt 0", "off": 40, "now": 60, "was": 100,
                             "url": HOME + "/p/0", "picture": HOME + "/0.jpg"}


@pytest.mark.parametrize("text,expected", [
    ("£1,250.00 now £900", [1250, 900]), ("139,00 € 97,30 €", [139, 97.3]), ("Size 10, 20% off", []),
])
def test_amounts(text, expected):
    assert salepage.amounts(text) == expected


def read(home, sale):
    pages = {HOME: reply(body=FILLER + home), HOME + "/sale": sale}
    return reader.read({**ENTRY, "feed": False}, TODAY, shop(pages))


def test_sale_only_in_the_menu_is_found():
    found = read('<a href="/sale">Sale</a>', reply(body=items(10)))
    assert (found["on"], found["source"], found["typical"], found["sale_url"]) == (True, "section", 40, HOME + "/sale")


def test_a_few_leftovers_are_not_a_sale():
    assert not read('<a href="/sale">Sale</a>', reply(body=items(3)))["on"]


def test_a_sale_page_that_shows_no_prices_still_counts_when_the_menu_says_sale():
    assert read('<a href="/sale">Sale</a>', reply(body=FILLER))["on"]
    assert not read('<a href="/sale-info">How our sales work</a>', reply(body=FILLER))["on"]


def test_unreadable_sale_page_is_unknown_not_no_sale():
    assert not read('<a href="/sale">Sale</a>', reply(503))["ok"]
    assert read('<a href="/sale">Winter Sale</a>', reply(503))["on"]


def test_banner_that_is_a_picture():
    assert read('<img alt="970x400-january-sale-banner" src="a.jpg">', reply(404))["on"]


@pytest.mark.parametrize("prices,expected", [
    ("Was £100 now £40 you save £60", (100, 40, True)), ("£500 £400 £100 or £12.50 per month", (500, 400, False)),
])
def test_old_and_new_ignores_savings_and_monthly_payments(prices, expected):
    assert salepage.old_and_new(soup(f"<p>{prices}</p>")) == expected


def test_percent_labels_count_when_old_prices_are_not_marked():
    assert salepage.measure_page(soup("<li><b>-30%</b> Coat £70</li>" * 6), HOME)["items"] == 6


def test_a_sale_page_that_is_gone_is_no_sale():
    found = read('<a href="/sale">Sale</a>', reply(404))
    assert found["ok"] and not found["on"]
