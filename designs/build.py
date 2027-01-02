"""Three trial designs of the page, made from the same results. To be removed once one is chosen."""

import json
from pathlib import Path

import page
from rating import rate

HERE = Path(__file__).parent


def facts(entry, record, today, pic):
    sale = record["sale"]
    small, big = page.figure(sale)
    labels, lines = page.notes(sale, today)
    score, words, bars = rate(sale)
    deal = sale.get("deal")
    return {"n": entry.get("label", entry["name"]), "id": entry["name"], "t": entry["type"], "u": sale.get("sale_url") or entry["url"],
            "s": small, "b": big, "score": score, "w": words if bars else "", "bars": bars, "d": page.biggest(sale),
            "p": pic and pic[0], "c": pic and pic[1], "e": sale.get("ends_on"), "l": labels, "x": lines, "code": sale["codes"][:2],
            "day": page.changed(sale), "good": not entry.get("everyday"),
            "deal": deal and [deal["title"], page.money(deal["now"]) if deal["now"] else f"{deal['off']}% off", page.money(deal["was"]) if deal["now"] else "", deal["url"]]}


def build(entries, shops, now, pics, folder):
    sales = [facts(e, shops[e["name"]], now.date(), pics.get(e["name"])) for e in entries if shops[e["name"]].get("sale")]
    sales.sort(key=lambda s: (not s["good"], -s["score"], s["n"].casefold()))
    data = json.dumps({"sales": sales, "total": len(entries), "checked": f"{now:%A} {now.day} {now:%B}, {now:%H:%M}", "icons": page.TYPE_ICONS,
                       "short": page.SHORTER}, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    template = Path("template.html").read_text()
    symbols = template[template.index("<svg hidden>"):template.index("</svg>\n<header>") + 6]
    shared = (HERE / "shared.js").read_text()
    for number in (1, 2, 3):
        html = (HERE / f"{number}.html").read_text()
        Path(folder, f"design-{number}.html").write_text(
            html.replace("{{symbols}}", symbols).replace("{{shared}}", shared).replace("{{data}}", data))
