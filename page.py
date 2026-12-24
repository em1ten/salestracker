"""Build the phone page."""

from collections import Counter
from datetime import date
from html import escape
from pathlib import Path

from rating import rate

RECENT_DAYS = 3
STAR = ('<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3.2l2.7 5.6 6.1.8-4.5 4.3 1.1 6.1L12 17l-5.4 3'
        ' 1.1-6.1L3.2 9.6l6.1-.8z"/></svg>')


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


def notes(sale):
    when = f"started {short(sale['started'])}" if sale["started"] else f"on by {short(sale['since'])}"
    line = f"{sale['name']}, {when}" if sale["name"] else when[0].upper() + when[1:]
    lines = [line + (f", ends {sale['ends']}" if sale["ends"] else "")]
    if sale["share"] and sale["typical"]:
        lines.append(f"{sale['share']}% of the range, typically {sale['typical']}%\u00a0off")
    if sale["source"] == "feed":
        lines.append("The homepage doesn't mention a sale")
    lines += [f"{d['what']}, {short(d['day'])}" for d in sale["deeper"]]
    if sale["extra"] and depth_shown(sale) and not any("Extra" in d["what"] for d in sale["deeper"]):
        lines.append(f"Extra {sale['extra']}% off")
    if sale["further"] and not any("Further" in d["what"] for d in sale["deeper"]):
        lines.append("Further reductions")
    return lines


def row(entry, record):
    sale, upcoming = record.get("sale"), record.get("upcoming")
    small, big, meter, day, codes, score = "", "", "", "", [], 0
    if sale:
        kind = "sale"
        small, big = figure(sale)
        lines, codes, day = notes(sale), sale["codes"], changed(sale)
        score, words, bars = rate(sale)
        if bars:
            meter = f'<span class="meter m{bars}"><i></i><i></i><i></i>{words}</span>'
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
    name = escape(entry["name"])
    body = "".join(f"<p>{escape(line)}</p>" for line in lines)
    chips = "".join(f'<button class="code" data-code="{escape(c)}" aria-label="Copy code {escape(c)}">'
                    f'<b>{escape(c)}</b><span>Copy</span></button>'
                    for c in codes)
    return (f'<li class="{kind}" data-name="{name}" data-type="{escape(entry["type"])}" data-score="{score}"'
            f' data-changed="{day}"{" data-has-code" if codes else ""}>'
            f'<div class="cut"><small>{escape(small)}</small>{escape(big)}</div>'
            f'<div class="what"><h2><a href="{escape(entry["url"])}" target="_blank" rel="noreferrer">{name}</a></h2>'
            f'<div class="tags">{meter}<span>{escape(entry["type"])}</span></div>{body}{chips}</div>'
            f'<button class="star" aria-pressed="false" aria-label="{name} in my shops">{STAR}</button></li>')


def order(pair):
    """Best sales first, then announced ones, then the rest."""
    entry, record = pair
    sale = record.get("sale")
    group = 0 if sale else 1 if record.get("upcoming") else 2
    return group, -rate(sale)[0] if sale else 0, entry["name"].casefold()


def build(entries, shops, now):
    pairs = sorted(((e, shops[e["name"]]) for e in entries), key=order)
    on = sum(bool(record.get("sale")) for _, record in pairs)
    types = [t for t, _ in Counter(e["type"] for e in entries).most_common()]
    template = Path(__file__).with_name("template.html").read_text()
    values = {
        "{{on}}": str(on), "{{total}}": str(len(pairs)),
        "{{checked}}": f"{now:%A} {now.day} {now:%B}, {now:%H:%M}",
        "{{checked_at}}": now.isoformat(timespec="minutes"),
        "{{recent}}": str(RECENT_DAYS),
        "{{types}}": "".join(f'<button data-type="{escape(t)}" aria-pressed="false">{escape(t)}</button>'
                             for t in types),
        "{{rows}}": "\n".join(row(*pair) for pair in pairs),
    }
    for key, value in values.items():
        template = template.replace(key, value)
    return template
