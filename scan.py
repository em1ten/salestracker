"""Read every shop once, update data/state.json, build the page and list the alerts.

    python scan.py                 normal run
    python scan.py --check a.json  only print what can be read, saving nothing
    python scan.py --page          only rebuild the page from the saved results
"""

import json
import os
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import brands
import page
import pictures
import tracker
import watch
from designs import build as trial
from notify import my_list
from rating import rate
from reader import read

STATE = Path("data/state.json")
BRANDS = Path("data/brands.json")
WATCHED = Path("data/watched.json")
# Each summary goes out with the first check in its window, because GitHub starts checks when it likes.
SUMMARIES = (("Morning summary", time(7, 30), time(13)), ("Evening summary", time(18, 30), time(23, 30)))
NOT_PRINTED = ("links", "brands", "reduced_brands")  # long, and kept in data/brands.json


FEED_LASTS = timedelta(hours=5)


def known_feed(record, now):
    """What a shop's feed said, if it was read in the last few hours."""
    feed = (record or {}).get("feed")
    if not feed or now - datetime.fromisoformat(feed["at"]) > FEED_LASTS:
        return None
    sale = record.get("sale") or {}
    return {"share": feed["share"], "typical": feed["typical"], "deal": sale.get("deal") and {**sale["deal"], "picture": sale.get("picture")}}


def read_all(entries, now, old):
    with ThreadPoolExecutor(max_workers=32) as pool:
        return list(pool.map(lambda entry: read(entry, now.date(), known=known_feed(old.get(entry["name"]), now)), entries))


def read_brands():
    return json.loads(BRANDS.read_text()) if BRANDS.exists() else {}


def write_page(entries, shops, checked):
    shutil.copytree("static", "site", dirs_exist_ok=True)
    pictures.fetch_all(shops)
    names = {e["name"]: pictures.file_name(e["name"]) for e in entries}
    pics = {name: (f"pics/{file}", pictures.backdrop(pictures.FOLDER / file)) for name, file in names.items()
            if shops[name].get("sale") and (pictures.FOLDER / file).exists()}
    Path("site/index.html").write_text(page.build(entries, shops, checked, pics, read_brands()))
    trial.build(entries, shops, checked, pics, "site")


def is_strong(entry, sale):
    """A very good sale at a good shop, worth an alert even when the shop isn't starred."""
    return rate(sale)[2] == 3 and not entry.get("everyday") and entry["type"] != "Baby"


def due_summary(state, now):
    """(name, news) of the summary that is due now, or None."""
    for name, start, end in SUMMARIES:
        if start <= now.time() < end and state["summaries"].get(name) != now.date().isoformat():
            since = state.get("summed") or (now - timedelta(hours=24)).isoformat(timespec="minutes")
            latest = {n["shop"]: n for n in state["news"] if n["at"] > since}
            return {"slot": name, "news": list(latest.values())}
    return None


def main():
    if sys.argv[1:] == ["--page"]:
        state = json.loads(STATE.read_text())
        entries = [e for e in json.loads(Path("shops.json").read_text()) if e["name"] in state["shops"]]
        write_page(entries, state["shops"], datetime.fromisoformat(state["checked"]))
        return
    now = datetime.now(ZoneInfo("Europe/London"))
    check = sys.argv[1:2] == ["--check"]
    entries = json.loads(Path(sys.argv[2] if check else "shops.json").read_text())
    saved = json.loads(STATE.read_text()) if STATE.exists() else {}
    readings = read_all(entries, now, {} if check else saved["shops"] if saved else {})
    for entry, reading in zip(entries, readings):
        print(json.dumps({"shop": entry["name"], **{k: v for k, v in reading.items() if k not in NOT_PRINTED}}, ensure_ascii=False))
    print(f"{sum(r['ok'] for r in readings)} of {len(entries)} shops read "
          f"in {(datetime.now(now.tzinfo) - now).seconds}s")
    if check:
        return

    old, at = saved.get("shops", {}), now.isoformat(timespec="minutes")
    news = [n for n in saved.get("news", []) if n["at"] > (now - timedelta(days=2)).isoformat(timespec="minutes")]
    shops, alerts = {}, []
    for entry, reading in zip(entries, readings):
        name = entry["name"]
        shops[name], kind = tracker.update(old.get(name), reading, now.date())
        if entry["feed"] and reading["ok"] and not reading.get("feed_kept"):
            shops[name]["feed"] = {"at": at, "share": reading["share"], "typical": reading["typical"]}
        if kind:
            verb = "sale has started" if kind == "start" else "sale is deeper"
            sale = shops[name]["sale"]
            text = tracker.alert_text(kind, sale)
            alerts.append({"kind": "sale", "shop": name, "title": f"{name}: {verb}", "url": sale["sale_url"] or entry["url"],
                           "message": text, "strong": is_strong(entry, sale)})
            news.append({"at": at, "shop": name, "text": text, "score": rate(sale)[0],
                         "everyday": bool(entry.get("everyday")), "baby": entry["type"] == "Baby"})
    STATE.parent.mkdir(exist_ok=True)
    state = {"checked": at, "summaries": saved.get("summaries", {}), "summed": saved.get("summed"), "news": news, "shops": shops}
    topic = os.environ.get("NTFY_TOPIC")
    summary = due_summary(state, now) if topic else None
    if summary:
        state["summaries"][summary["slot"]], state["summed"] = now.date().isoformat(), at
    STATE.write_text(json.dumps(state, indent=1, ensure_ascii=False) + "\n")

    stocked = brands.collect(entries, readings, read_brands())
    for shop, brand in brands.newly_reduced(read_brands(), stocked, now.date()):
        if shops[shop].get("sale"):
            alerts.append({"kind": "brand", "shop": shop, "brand": brand, "url": shops[shop]["sale"]["sale_url"] or
                           next(e["url"] for e in entries if e["name"] == shop)})
    BRANDS.write_text(json.dumps(stocked, indent=0, ensure_ascii=False) + "\n")
    if topic:
        notes, found = watch.check(my_list()["items"], json.loads(WATCHED.read_text()) if WATCHED.exists() else {}, topic)
        WATCHED.write_text(json.dumps(notes, indent=1) + "\n")
        alerts += found
    Path("out").mkdir(exist_ok=True)
    Path("out/alerts.json").write_text(json.dumps(alerts, ensure_ascii=False))
    Path("out/summary.json").write_text(json.dumps(summary, ensure_ascii=False))
    write_page(entries, shops, now)
    print(f"{len(alerts)} alerts")


if __name__ == "__main__":
    main()
