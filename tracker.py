"""Turn readings into each shop's sale history, and decide what is worth an alert."""

from datetime import date

CLEAN_READS_TO_END = 2
DEEPER_BY = 10  # points on the headline discount
EXTRA_DEEPER_BY = 5  # points on an "extra N% off"
PAST_KEPT = 12  # earlier sales remembered for each shop
RESUME_WITHIN = 5  # days; a sale back this soon is the same sale
FEED_ON, FEED_STAYS_ON = 15, 10  # percent of the range reduced


def days_since(day, today):
    return (today - date.fromisoformat(day)).days


def is_on(reading, sale):
    if reading["source"] == "feed":
        kept = sale is not None and sale["source"] == "feed"
        return (reading["share"] or 0) >= (FEED_STAYS_ON if kept else FEED_ON)
    return reading["on"]


def headline(sale):
    if sale["up_to"]:
        text = f"up to {sale['up_to']}% off"
    elif sale["flat"]:
        text = f"{sale['flat']}% off"
    elif sale["extra"]:
        return f"extra {sale['extra']}% off"
    elif sale["source"] == "feed":
        return f"{sale['share']}% of the range reduced"
    else:
        return "further reductions" if sale["further"] else "sale on"
    return text + (f", extra {sale['extra']}% off" if sale["extra"] else "")


def depth(facts):
    return facts["up_to"] or facts["flat"] or 0


def brief(sale):
    """What is worth remembering of a sale that has ended."""
    return {"from": sale["started"], "to": sale["ended"], "name": sale["name"], **sale["best"]}


def past_sales(record):
    """The shop's earlier sales, newest first."""
    last = record.get("last_sale")
    return ([brief(last)] if last else []) + record.get("past", [])


def deeper(sale, reading):
    """What makes this sale noticeably deeper than it has ever been, or None."""
    best = sale["best"]
    if best["depth"] and depth(reading) >= best["depth"] + DEEPER_BY:
        return f"Now up to {depth(reading)}% off" if reading["up_to"] else f"Now {depth(reading)}% off"
    if (reading["extra"] or 0) >= best["extra"] + EXTRA_DEEPER_BY:
        return f"Extra {reading['extra']}% off"
    if reading["further"] and not best["further"]:
        return "Further reductions"
    return None


def update(record, reading, today):
    """Return the shop's new record and an alert ("start", "deeper" or None)."""
    day = today.isoformat()
    record = dict(record or {})
    if not reading["ok"]:
        record.setdefault("unread_since", day)
        record["reason"] = reading["reason"]
        return record, None

    first = "last_read" not in record
    record.pop("unread_since", None)
    record.pop("reason", None)
    record["last_read"] = day
    record["upcoming"] = reading["upcoming"]
    sale = record.get("sale")

    if not is_on(reading, sale):
        if sale:
            sale = {**sale, "misses": sale["misses"] + 1}
            if sale["misses"] >= CLEAN_READS_TO_END:
                record["last_sale"] = {**sale, "ended": day}
                sale = None
        record["sale"] = sale
        return record, None

    alert = None
    if not sale:
        last = record.get("last_sale")
        if last and days_since(last["ended"], today) <= RESUME_WITHIN:
            sale = {k: v for k, v in last.items() if k != "ended"}
            record.pop("last_sale")
        else:
            if last:
                record["past"] = past_sales(record)[:PAST_KEPT]
                record.pop("last_sale")
            sale = {"started": None if first else day, "since": day, "deeper": [],
                    "best": {"depth": depth(reading), "extra": reading["extra"] or 0,
                             "further": reading["further"]}}
            alert = None if first else "start"
    elif sale["source"] != "banner" and reading["source"] == "banner" and days_since(sale["since"], today) > 7:
        # Reduced stock was there for a while; only now does the shop call it a sale.
        sale = {**sale, "started": day, "since": day}
        alert = "start"

    if alert is None and (change := deeper(sale, reading)):
        sale = {**sale, "deeper": [*sale["deeper"], {"day": day, "what": change}]}
        alert = "deeper"
    best = sale["best"]
    sale = {**sale, "misses": 0,
            "best": {"depth": max(best["depth"], depth(reading)),
                     "extra": max(best["extra"], reading["extra"] or 0),
                     "further": best["further"] or reading["further"]}}
    for key in ("source", "up_to", "flat", "extra", "further", "name", "ends", "ends_on", "codes", "share", "typical",
                "sale_url", "deal", "picture"):
        sale[key] = reading[key]
    record["sale"] = sale
    return record, alert


def alert_text(kind, sale):
    text = headline(sale)
    text = text[0].upper() + text[1:]
    if kind == "deeper":
        text = f"{sale['deeper'][-1]['what']}. {text}"
    if sale["codes"]:
        text += f". Code: {', '.join(sale['codes'])}"
    if sale["ends"]:
        text += f". Ends {sale['ends']}"
    return text
