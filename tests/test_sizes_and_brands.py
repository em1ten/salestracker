import pytest

import brands
import notify
import page
import reader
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


def test_alerts_use_the_owners_newest_list(monkeypatch):
    class Github:
        def get(self, url, **asked):
            assert asked["params"]["creator"] == "me"
            issues = [{"title": "Other", "body": "x"}, {"title": "Starred shops", "body": "Albam\r\nAndSons\n"}, {"title": "Starred shops", "body": "Old"}]
            return type("Reply", (), {"raise_for_status": lambda _: None, "json": lambda _: issues})()
    monkeypatch.setenv("GITHUB_REPOSITORY", "me/sales")
    monkeypatch.setenv("GH_TOKEN", "t")
    assert notify.starred(Github()) == {"Albam", "AndSons"}
