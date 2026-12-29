import json
from datetime import date, datetime

import pytest

import brands
import notify
import watch
import page
import reader
import scan
import sizes


def item(title, labels, price="50", was="100", vendor="Maker", option="Size"):
    return {"id": title, "title": title, "vendor": vendor, "handle": title.lower().replace(" ", "-"), "images": [],
            "options": [{"name": "Colour"}, {"name": option}],
            "variants": [{"option1": "Navy", "option2": label, "price": price, "compare_at_price": was, "available": True} for label in labels]}


@pytest.mark.parametrize("title, label, expected", [
    ("Work Jacket", "Large", ["L"]), ("Work Jacket", "XX-Large", ["XXL"]), ("Work Jacket", "42", []),
    ("Slim Jeans", "W36 L32", ["W36"]), ("Slim Jeans", "36/32", ["W36"]), ("Pleated Trousers", "36", ["W36"]),
    ("Pleated Trousers", "36R", ["W36"]), ("Suede Boot", "9", ["UK9"]), ("Suede Boot", "UK 9.5 / EU 44", ["UK9.5"]),
    ("Suede Boot", "43", []), ("Suede Boot", "US 10 / UK 9", ["UK9"]), ("Candle", "9", []),
])
def test_sizes_are_read_only_when_certain(title, label, expected):
    assert sizes.in_stock(item(title, [label]), True) == expected


def test_a_bare_shoe_size_means_nothing_outside_a_uk_shop():
    assert sizes.in_stock(item("Suede Boot", ["9"]), False) == []


def test_other_examples_cover_other_sizes():
    products = [item("Best Coat", ["S"], price="20"), item("Good Coat", ["L", "S"], price="40"), item("Dull Coat", ["S"], price="45")]
    deal = reader.pick_deal(products, "https://shop.example/", "GBP")
    assert deal["title"] == "Best Coat" and deal["sizes"] == ["S"]
    assert [(d["title"], d["sizes"]) for d in deal["others"]] == [("Good Coat", ["L", "S"])]


def test_brands_come_from_the_feed_or_from_links_that_other_shops_confirm():
    entries = [{"name": n} for n in ("One", "Two", "Three", "Down")]
    stock = ["Carhartt WIP", "Edwin", "Folk"]
    readings = [{"ok": True, "brands": [*stock, "One"], "reduced_brands": ["Edwin"]}, {"ok": True, "brands": stock},
                {"ok": True, "links": ["CARHARTT WIP", "Edwin", "folk", "Delivery"]}, {"ok": False}]
    found = brands.collect(entries, readings, {"Down": {"sale": ["Edwin"], "other": []}})
    assert found["One"] == {"sale": ["Edwin"], "other": ["Carhartt WIP", "Folk"]}
    assert found["Three"] == {"sale": [], "other": ["Carhartt WIP", "Edwin", "Folk"]}
    assert found["Down"] == {"sale": ["Edwin"], "other": []}
    assert brands.for_page(found)["shops"]["Down"] == [[brands.for_page(found)["names"].index("Edwin")], []]


@pytest.mark.parametrize("label, expected", [
    ("9-12 months", "B9"), ("9-12m", "B9"), ("9m-12m", "B9"), ("12 Months", "B9"), ("12 - 18 mths", "B12"), ("1-2 years", "B12"),
    ("2-3 yrs", "B24"), ("2 years", "B24"), ("Newborn", "B0"), ("9-12 years", None), ("9-12", None), ("Large", None),
])
def test_baby_sizes(label, expected):
    assert sizes.baby_size(label) == expected


def test_a_baby_shop_shows_baby_things():
    products = [item("Kids Romper", ["9-12 months"], price="40"), item("Maternity Dress", ["9-12 months"], price="30")]
    assert reader.pick_deal(products[:1], "https://shop.example/", "GBP") is None
    assert reader.pick_deal(products, "https://shop.example/", "GBP", True)["title"] == "Kids Romper"
    assert reader.measure(products, True)["reduced"] == 1


def test_a_brand_is_news_once():
    day = date(2027, 1, 10)
    old = {"One": {"sale": ["Edwin"], "other": ["Folk", "Carhartt WIP"], "gone": {"Folk": "2027-01-05"}}}
    new = {"One": {"sale": ["Carhartt WIP", "Folk"], "other": ["Edwin"]}, "Added": {"sale": ["Edwin"], "other": []}}
    assert brands.newly_reduced(old, new, day) == [("One", "Carhartt WIP")]
    assert new["One"]["gone"] == {"Edwin": "2027-01-10"}
    assert brands.follows("Carhartt WIP", ["carhartt"]) and not brands.follows("Carhartt WIP", ["wip"])


def sale(shop, strong=False):
    return {"kind": "sale", "shop": shop, "title": shop, "message": "up to 50% off", "url": "u", "strong": strong}


def test_which_alerts_are_sent():
    alerts = [sale("Starred"), sale("Dull"), sale("Great", True), {"kind": "brand", "shop": "Any", "brand": "Folk", "url": "u"},
              {"kind": "brand", "shop": "Any", "brand": "Other", "url": "u"}, {"kind": "item", "title": "Price drop", "message": "m", "url": "u"}]
    sent = notify.choose(alerts, {"shops": ["Starred"], "brands": ["Folk"], "items": []})
    assert [m["title"] for m in sent] == ["Price drop", "Starred", "Folk reduced at Any", "Great"]
    assert len(notify.choose([sale(str(n), True) for n in range(9)], {"shops": [], "brands": [], "items": []})) == 1


def test_summary_puts_starred_shops_first_and_babies_apart():
    news = [{"shop": s, "text": "sale on", "score": n, "everyday": False, "baby": s == "Tots"} for n, s in enumerate(["Mine", "Tots", "Big"])]
    found = notify.summary({"slot": "Morning summary", "news": news}, {"shops": ["Mine"]})
    assert found["message"] == "★ Mine: sale on\nBig: sale on\nBaby: Tots"


def test_summary_is_due_once_and_late_is_fine():
    news = [{"at": "2027-01-10T06:00+00:00", "shop": "A"}, {"at": "2027-01-10T08:00+00:00", "shop": "A"}]
    state = {"summaries": {}, "summed": "2027-01-10T05:00+00:00", "news": news}
    assert scan.due_summary(state, datetime(2027, 1, 10, 7, 0)) is None
    assert scan.due_summary(state, datetime(2027, 1, 10, 11, 0)) == {"slot": "Morning summary", "news": news[1:]}
    state["summaries"]["Morning summary"] = "2027-01-10"
    assert scan.due_summary(state, datetime(2027, 1, 10, 11, 0)) is None


class Reply:
    def __init__(self, text):
        self.text = text

    def json(self):
        return json.loads(self.text)


class FakeShop:
    def __init__(self, pages):
        self.pages = pages

    def get(self, url):
        if url not in self.pages:
            raise reader.Unreadable("HTTP 404")
        return Reply(self.pages[url])


def test_a_watched_item_drops_or_comes_back():
    url = "https://shop.example/products/coat"
    data = lambda price, left: json.dumps({"title": "Coat", "variants": [{"option1": "Large", "price": price, "available": left}, {"option1": "S", "price": 1, "available": True}]})
    items, page = [{"url": url, "size": "L"}], lambda *a: FakeShop({url + ".js": data(*a)})
    notes, alerts = watch.check(items, {}, "secret", page(10000, False))
    assert not alerts and url not in json.dumps(notes)
    notes, alerts = watch.check(items, notes, "secret", page(10000, True))
    assert alerts[0]["title"] == "Back in stock in L"
    notes, alerts = watch.check(items, notes, "secret", page(8000, True))
    assert alerts[0]["message"] == "Coat in L: now £80.00, was £100.00"
    assert watch.check(items, notes, "secret", page(8000, True))[1] == []


def test_a_watched_item_outside_shopify_is_read_from_its_page():
    page = '<script type="application/ld+json">{"@graph": [{"@type": "Product", "name": "Phone", "offers": {"price": "499.00", "availability": "InStock"}}]}</script>'
    assert watch.look({"url": "https://a.example/p"}, FakeShop({"https://a.example/p": page})) == {"title": "Phone", "price": 499.0, "stock": True}
    notes = {}
    for _ in range(3):
        notes, alerts = watch.check([{"url": "https://b.example/p"}], notes, "s", FakeShop({}))
    assert "HTTP 404" in alerts[0]["message"]


def test_the_feed_is_not_read_again_within_hours():
    now = datetime.fromisoformat("2027-01-10T12:00+00:00")
    record = {"feed": {"at": "2027-01-10T09:00+00:00", "share": 40, "typical": 30}}
    assert scan.known_feed(record, now) == {"share": 40, "typical": 30, "deal": None}
    assert scan.known_feed({"feed": {**record["feed"], "at": "2027-01-10T05:00+00:00"}}, now) is None
    old = {"One": {"sale": ["Edwin"], "other": ["Folk", "Nudie"]}}
    kept = brands.collect([{"name": "One"}], [{"ok": True, "feed_kept": True, "reduced_brands": ["Folk"]}], old)
    assert kept == {"One": {"sale": ["Edwin", "Folk"], "other": ["Nudie"]}}
