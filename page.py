"""Build the phone page."""

import json
import re
from collections import Counter
from datetime import date, timedelta
from html import escape
from pathlib import Path

import brands
import tracker
from rating import rate

RECENT_DAYS = 3
OLD_DAYS = 7
TYPE_ICONS = {"Menswear": "shirt", "Music": "record", "Tech": "headphones", "Fragrance & skincare": "bottle", "Games": "gamepad", "Computers": "laptop", "Phones": "phone", "Baby": "baby",
              "Watches": "watch", "Department store": "store"}
APART = ("Baby",)  # shown only when asked for, so that these never crowd out the rest
SHORTER = {"Department store": "Dept stores", "Fragrance & skincare": "Scent & skin"}  # to fit the bar


def icon(name, css="icon"):
    return f'<svg class="{css}" aria-hidden="true"><use href="#{name}"/></svg>'


def short(day):
    day = date.fromisoformat(day)
    return f"{day.day}\u00a0{day:%b}"


def depth_shown(sale):
    return sale["up_to"] or sale["flat"]


def figure(sale):
    """The big number and the small word above it."""
    if sale["up_to"]:
        return "up to", f"{sale['up_to']}%"
    if sale["flat"]:
        return "save", f"{sale['flat']}%"
    if sale["extra"]:
        return "extra", f"{sale['extra']}%"
    if sale["typical"]:
        return "about", f"{sale['typical']}%"
    return "", "Sale"


def changed(sale):
    """The day the sale last started or got deeper; empty if it was on before tracking began."""
    return max([sale["started"] or ""] + [d["day"] for d in sale["deeper"]])


def breadth(share):
    """How much of the shop is reduced, in words."""
    for least, words in ((90, "Nearly everything"), (65, "Most of the shop"), (42, "Half the shop"),
                         (28, "A third of the shop"), (15, "Part of the shop")):
        if share >= least:
            return words
    return "A few items"


def next_moment(today):
    """The next date on which many shops start or deepen sales, if it is within a month."""
    thursdays = [date(today.year, 11, d) for d in range(1, 31) if date(today.year, 11, d).weekday() == 3]
    moments = [(thursdays[3] + timedelta(days=1), "Black Friday"), (date(today.year, 12, 26), "Boxing Day"),
               (date(today.year + 1, 1, 1), "New Year's Day")]
    for day, name in moments:
        if timedelta(0) <= day - today <= timedelta(days=30):
            return (f"Next date to watch: {name}, {day:%A} {short(day.isoformat())}. Many shops start or deepen"
                    " sales around then. That's the usual pattern, not an announcement.")
    return ""


def biggest(sale):
    """The headline discount in percent, for filtering and sorting."""
    return depth_shown(sale) or sale["typical"] or sale["extra"] or 0


def notes(sale, today):
    """(labels, lines): short labels for what is special about a sale, then the plain facts."""
    labels, lines = [], []
    if sale["ends"]:
        when = short(sale["ends_on"]) if sale.get("ends_on") and re.search(r"\d|to", sale["ends"]) else sale["ends"]
        labels.append(f"Ends {when}")
    if sale["extra"] and depth_shown(sale) and not any("Extra" in d["what"] for d in sale["deeper"]):
        labels.append(f"Extra {sale['extra']}% off")
    if sale["further"] and not any("Further" in d["what"] for d in sale["deeper"]):
        labels.append("Further reductions")
    if sale["share"] and sale["typical"]:
        lines.append(f"{breadth(sale['share'])}, usually {sale['typical']}%\u00a0off")
    elif sale["typical"] and depth_shown(sale):
        lines.append(f"Usually {sale['typical']}%\u00a0off")
    if sale["started"]:
        lines.append(f"Started {short(sale['started'])}")
    elif (today - date.fromisoformat(sale["since"])).days >= OLD_DAYS:
        lines.append(f"On since before {short(sale['since'])}")
    lines += [f"{d['what']} since {short(d['day'])}" for d in sale["deeper"]]
    return labels, lines


def against_past(sale, record):
    """How this sale compares with the shop's earlier ones, once there are any to compare with."""
    depths = [past["depth"] for past in tracker.past_sales(record) if past["depth"]]
    if not depths or not depth_shown(sale):
        return []
    if depth_shown(sale) > max(depths):
        return [f"Their deepest since we began (was up to {max(depths)}%)"]
    if depth_shown(sale) < max(depths):
        return [f"Has gone up to {max(depths)}% before"]
    return ["As deep as their best so far"]


def money(amount):
    return f"£{amount:,.0f}" if amount == int(amount) else f"£{amount:,.2f}"


def example(deal):
    """One reduced item, with its own link when the shop's page gave one."""
    price = f"<b>{money(deal['now'])}</b> <s>{money(deal['was'])}</s>" if deal["now"] else f"<b>{deal['off']}% off</b>"
    inside = f'<span>e.g. {escape(deal["title"])}</span> {price}'
    if not deal["url"]:
        return f'<p class="deal">{inside}</p>'
    # Every example with its sizes, so that the page can show one in the visitor's size.
    choice = [deal, *deal.get("others", [])]
    sized = [[d["title"], f"{d['off']}% off" if not d["now"] else money(d["now"]), money(d["was"]) if d["now"] else "", d["url"], d["sizes"]]
             for d in choice if d.get("sizes")]
    data = f' data-sized="{escape(json.dumps(sized, ensure_ascii=False))}"' if sized else ""
    return f'<a class="deal"{data} href="{escape(deal["url"])}" target="_blank" rel="noreferrer">{inside}</a>'


def row(entry, record, today, pic=None):
    sale, upcoming = record.get("sale"), record.get("upcoming")
    small, big, meter, day, codes, labels, score, bars = "", "", "", "", [], [], 0, 0
    if sale:
        kind = "sale"
        small, big = figure(sale)
        (labels, lines), codes, day = notes(sale, today), sale["codes"], changed(sale)
        if entry["type"] == "Games" and sale["name"]:
            lines.insert(0, sale["name"])
        lines += against_past(sale, record)
        score, words, bars = rate(sale)
        if bars:
            meter = f'<span class="meter m{bars}"><i></i><i></i><i></i>{words}</span>'
    elif upcoming:
        kind = "soon"
        small, big = ("from", short(upcoming)) if upcoming != "soon" else ("", "Soon")
        lines = ["Sale announced" if upcoming == "soon"
                 else f"Sale starts {date.fromisoformat(upcoming):%A}"]
    elif "last_read" not in record:
        kind, lines = "off", ["Not read yet"]
    else:
        kind = "off"
        last = record.get("last_sale")
        lines = [f"Last sale ended {short(last['ended'])}" + (f", up to {last['best']['depth']}% off" if last["best"]["depth"] else "")] if last else []
    if record.get("unread_since") and "last_read" in record:
        lines.append(f"Couldn't be read since {short(record['unread_since'])}, so this may be out of date")
    name, shown = escape(entry["name"]), escape(entry.get("label", entry["name"]))
    picture = entry.get("icon") or TYPE_ICONS.get(entry["type"], "tag")
    body = "".join(f"<p>{escape(line)}</p>" for line in lines)
    if entry.get("stocks") and sale:
        body = f'<p class="stocks">Stocks {escape(entry["stocks"])}</p>{body}'
    pills = "".join(f"<b>{icon('clock') if label.startswith('Ends') else ''}{escape(label)}</b>" for label in labels)
    chips = "".join(f'<button class="code" data-code="{escape(c)}" aria-label="Copy code {escape(c)}">'
                    f'<b>{icon("tag")}{escape(c)}</b><span>Copy</span></button>'
                    for c in codes)
    deal = example(sale["deal"]) if sale and sale.get("deal") else ""
    address = sale and sale.get("sale_url") or entry["url"]
    # A product on a plain background is shown whole on that colour; any other photo fills the space.
    photo = (f'<img src="{escape(pic[0])}"' + (f' class="whole" style="background:{pic[1]}"' if pic[1] else "") + ' alt="" loading="lazy">'
             if pic else icon(picture, "art"))
    # What a visitor saw last time, so that the page can point out what has changed since.
    seen = escape(f"{depth_shown(sale) or 0}|{sale['extra'] or 0}|{','.join(sale['codes'])}") if sale else ""
    dates = ""
    if upcoming and not sale:
        dates = f' data-starts="{upcoming}"'
    elif sale and sale.get("ends_on"):
        dates = f' data-ends="{sale["ends_on"]}"'
    elif kind == "off" and "last_read" in record and not record.get("last_sale"):
        dates = " data-waiting"
    return (f'<li class="{kind} b{bars}"{dates} data-name="{name}" data-type="{escape(entry["type"])}" data-score="{score}"'
            f' data-bars="{bars}" data-depth="{biggest(sale) if sale else 0}" data-share="{sale and sale["share"] or 0}" data-changed="{day}" data-seen="{seen}"{" data-has-code" if codes else ""}{" data-everyday" if entry.get("everyday") else ""}{" data-leads" if entry.get("stocks") else ""}{" data-apart" if entry["type"] in APART else ""}>'
            f'<div class="photo">{photo}</div><div class="cut"><small>{icon("calendar") if kind == "soon" else ""}{escape(small)}</small>{escape(big)}</div>'
            f'<div class="what"><h2><a href="{escape(address)}" target="_blank" rel="noreferrer">{shown}</a></h2>'
            f'<div class="tags">{meter}<span class="type">{icon(picture)}<span>{escape(entry["type"])}</span></span></div>{body}{deal}'
            f'<div class="pills">{pills}</div>{chips}</div>'
            f'<button class="star" aria-pressed="false" aria-label="{shown} in my shops">{icon("star", "")}</button>'
            f'<button class="hide" aria-label="Hide {shown}">{icon("hide", "")}</button></li>')


def order(pair):
    """Best sales first, then announced ones, then the rest."""
    entry, record = pair
    sale = record.get("sale")
    group = 0 if sale else 1 if record.get("upcoming") else 2
    return group, -rate(sale)[0] if sale else 0, entry["name"].casefold()


def build(entries, shops, now, pics=None, stocked=None):
    pairs = sorted(((e, shops[e["name"]]) for e in entries), key=order)
    main = [record for entry, record in pairs if entry["type"] not in APART]
    on = sum(bool(record.get("sale")) for record in main)
    types = sorted((t for t, _ in Counter(e["type"] for e in entries).most_common()), key=APART.__contains__)
    template = Path(__file__).with_name("template.html").read_text()
    values = {
        "{{first}}": short(min((r["sale"]["since"] for _, r in pairs if r.get("sale") and not r["sale"]["started"]),
                                default=now.date().isoformat())),
        "{{on}}": str(on), "{{total}}": str(len(main)),
        "{{checked}}": f"{now:%A} {now.day} {now:%B}, {now:%H:%M}",
        "{{checked_at}}": now.isoformat(timespec="minutes"),
        "{{recent}}": str(RECENT_DAYS),
        "{{moment}}": escape(next_moment(now.date())),
        "{{types}}": "".join(f'<button data-type="{escape(t)}" aria-pressed="false">{icon(TYPE_ICONS.get(t, "tag"))}{escape(SHORTER.get(t, t))}<small></small></button>'
                             for t in types),
        "{{brands}}": json.dumps(brands.for_page(stocked or {}), ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c"),
        "{{rows}}": "\n".join(row(*pair, now.date(), (pics or {}).get(pair[0]["name"])) for pair in pairs),
    }
    for key, value in values.items():
        template = template.replace(key, value)
    return template
