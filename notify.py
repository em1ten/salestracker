"""Send phone alerts through ntfy. Run after the new state is saved, so none is sent twice.

Who hears about what comes from the MY_LIST secret, one line of JSON that the page's "Copy my list" button makes:
{"shops": [...], "brands": [...], "items": [{"url": ..., "size": ...}]}. It is private, so nothing in it is printed.
Without it, only very good new sales and the two summaries are sent.
"""

import json
import os
import sys
from pathlib import Path

import requests

import brands

PAGE = "https://em1ten.github.io/salestracker/"
SINGLY = 3  # more very good sales than this at once go in one message


def my_list():
    try:
        found = json.loads(os.environ.get("MY_LIST") or "{}")
    except ValueError:
        print("MY_LIST isn't readable; copy it from the page again")
        found = {}
    return {part: found.get(part) or [] for part in ("shops", "brands", "items")}


def choose(alerts, mine):
    """The alerts worth sending straight away: starred shops, followed brands, watched items and very good sales."""
    starred, followed = set(mine["shops"]), [brands.plain(b) for b in mine["brands"]]
    sales = [a for a in alerts if a["kind"] == "sale"]
    chosen = [a for a in sales if a["shop"] in starred]
    strong = [a for a in sales if a["strong"] and a["shop"] not in starred]
    if len(strong) > SINGLY:
        strong = [{"title": f"{len(strong)} very good sales just started or got deeper", "url": PAGE,
                   "message": "\n".join(f"{a['shop']}: {a['message']}" for a in strong[:12])}]
    reduced = {}
    for alert in alerts:
        if alert["kind"] == "brand" and brands.follows(alert["brand"], followed):
            reduced.setdefault(alert["shop"], []).append(alert)
    by_shop = [{"title": f"{' and '.join(a['brand'] for a in some[:3])} reduced at {shop}", "message": "A brand you follow is in this sale.",
                "url": some[0]["url"]} for shop, some in reduced.items()]
    return [a for a in alerts if a["kind"] == "item"] + chosen + by_shop + strong


def summary(found, mine):
    """One message about what is new since the last summary, starred shops and the best sales first."""
    starred = set(mine["shops"])
    news = sorted(found["news"], key=lambda n: (n["shop"] not in starred, n["everyday"], -n["score"]))
    main, baby = [n for n in news if not n["baby"]], [n for n in news if n["baby"]]
    lines = [f"{'★ ' if n['shop'] in starred else ''}{n['shop']}: {n['text']}" for n in main[:8]]
    if len(main) > 8:
        lines.append(f"and {len(main) - 8} more")
    if baby:
        lines.append("Baby: " + ", ".join(n["shop"] for n in baby[:6]) + (f" and {len(baby) - 6} more" if len(baby) > 6 else ""))
    return {"title": f"{found['slot']}: {len(news)} new or deeper sale{'s' if len(news) > 1 else ''}", "message": "\n".join(lines), "url": PAGE}


def main():
    alerts = json.loads(Path("out/alerts.json").read_text())
    found = json.loads(Path("out/summary.json").read_text())
    topic = os.environ.get("NTFY_TOPIC")
    if not topic:
        print(f"NTFY_TOPIC is not set; {len(alerts)} possible alerts not sent")
        return
    mine = my_list()
    print("MY_LIST is " + ("set" if any(mine.values()) else "not set"))
    messages = choose(alerts, mine)
    if found and found["news"]:
        messages.append(summary(found, mine))
    if "--test" in sys.argv:
        words = (f"You'll hear about {len(mine['shops'])} starred shops, {len(mine['brands'])} brands and {len(mine['items'])} items."
                 if any(mine.values()) else "You'll hear about very good sales, and get a morning and an evening summary.")
        messages.append({"title": "Test alert", "message": f"Sale alerts are working. {words}", "url": PAGE})
    failed = 0
    for message in messages:
        try:
            requests.post("https://ntfy.sh/", timeout=20, json={
                "topic": topic, "title": message["title"], "message": message["message"], "click": message["url"],
            }).raise_for_status()
        except requests.RequestException as error:
            failed += 1
            print(f"an alert failed: {type(error).__name__}")  # the error text could show the topic
    print(f"{len(messages) - failed} messages sent")
    if failed:
        raise SystemExit(f"{failed} of {len(messages)} alerts failed")


if __name__ == "__main__":
    main()
