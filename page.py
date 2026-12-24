"""Build the phone page."""

from datetime import date
from html import escape
from pathlib import Path

RECENT_DAYS = 3


def short(day):
    day = date.fromisoformat(day)
    return f"{day.day} {day:%b}"


def figure(sale):
    """The big number and the small word above it."""
    if sale["up_to"]:
        return "up to", f"{sale['up_to']}%"
    if sale["flat"]:
        return "save", f"{sale['flat']}%"
    if sale["extra"]:
        return "extra", f"{sale['extra']}%"
    return "", "Sale"


def notes(sale):
    started = f"Started {short(sale['started'])}" if sale["started"] else f"On since before {short(sale['since'])}"
    lines = [f"{sale['name']}. {started}" if sale["name"] else started]
    if sale["ends"]:
        lines[0] += f", ends {sale['ends']}"
    if sale["source"] == "feed":
        lines.append(f"Not on the homepage. About {sale['share']}% of the range is reduced"
                     + (f", typically by {sale['typical']}%" if sale["typical"] else ""))
    lines += [f"{d['what']}, {short(d['day'])}" for d in sale["deeper"]]
    if sale["extra"] and depth_shown(sale) and not any("Extra" in d["what"] for d in sale["deeper"]):
        lines.append(f"Extra {sale['extra']}% off")
    if sale["further"] and not any("Further" in d["what"] for d in sale["deeper"]):
        lines.append("Further reductions")
    return lines


def depth_shown(sale):
    return sale["up_to"] or sale["flat"]


def row(entry, record):
    sale, upcoming = record.get("sale"), record.get("upcoming")
    changed, small, big, lines, codes = "", "", "", [], []
    if sale:
        kind = "sale"
        small, big = figure(sale)
        lines, codes = notes(sale), sale["codes"]
        changed = max([sale["started"] or ""] + [d["day"] for d in sale["deeper"]])
    elif upcoming:
        kind = "soon"
        small, big = ("from", short(upcoming)) if upcoming != "soon" else ("", "Soon")
        lines = ["Sale announced, not started yet"]
    elif "last_read" not in record:
        kind, lines = "off", ["Not read yet"]
    else:
        kind = "off"
        last = record.get("last_sale")
        lines = [f"No sale. Last one ended {short(last['ended'])}" if last else "No sale"]
    if record.get("unread_since") and "last_read" in record:
        lines.append(f"Couldn't be read since {short(record['unread_since'])}, so this may be out of date")
    body = "".join(f"<p>{escape(line)}</p>" for line in lines)
    chips = "".join(f'<button class="code" data-code="{escape(c)}">Code <b>{escape(c)}</b><span>Copy</span></button>'
                    for c in codes)
    number = f'<div class="cut"><small>{escape(small)}</small>{escape(big)}</div>' if big else '<div class="cut"></div>'
    return (f'<li class="{kind}" data-changed="{changed}">{number}<div class="what">'
            f'<h2><a href="{escape(entry["url"])}" rel="noreferrer">{escape(entry["name"])}</a>'
            f'<span>{escape(entry["type"])}</span></h2>{body}{chips}</div></li>')


def order(pair):
    """Newest changes first, then the deepest cuts, then announced sales, then the rest."""
    entry, record = pair
    sale = record.get("sale")
    if sale:
        changed = max([sale["started"] or "0001-01-01"] + [d["day"] for d in sale["deeper"]])
        return 0, -date.fromisoformat(changed).toordinal(), -(depth_shown(sale) or sale["extra"] or 0), entry["name"]
    return (1 if record.get("upcoming") else 2), 0, 0, entry["name"].casefold()


def build(entries, shops, now):
    pairs = sorted(((e, shops[e["name"]]) for e in entries), key=order)
    on = sum(bool(record.get("sale")) for _, record in pairs)
    template = Path(__file__).with_name("template.html").read_text()
    values = {
        "{{on}}": str(on), "{{total}}": str(len(pairs)),
        "{{checked}}": f"{now:%A} {now.day} {now:%B}, {now:%H:%M}",
        "{{recent}}": str(RECENT_DAYS), "{{rows}}": "\n".join(row(*pair) for pair in pairs),
    }
    for key, value in values.items():
        template = template.replace(key, value)
    return template
