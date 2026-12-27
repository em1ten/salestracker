"""Read every shop once, update data/state.json, build the page and list the alerts.

    python scan.py                 normal run
    python scan.py --check a.json  only print what can be read, saving nothing
    python scan.py --page          only rebuild the page from the saved results
"""

import json
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import page
import pictures
import tracker
from reader import read

STATE = Path("data/state.json")


def read_all(entries, today):
    with ThreadPoolExecutor(max_workers=32) as pool:
        return list(pool.map(lambda entry: read(entry, today), entries))


def write_page(entries, shops, checked):
    shutil.copytree("static", "site", dirs_exist_ok=True)
    pictures.fetch_all(shops)
    names = {e["name"]: pictures.file_name(e["name"]) for e in entries}
    pics = {name: f"pics/{file}" for name, file in names.items()
            if shops[name].get("sale") and (pictures.FOLDER / file).exists()}
    Path("site/index.html").write_text(page.build(entries, shops, checked, pics))


def main():
    if sys.argv[1:] == ["--page"]:
        state = json.loads(STATE.read_text())
        entries = [e for e in json.loads(Path("shops.json").read_text()) if e["name"] in state["shops"]]
        write_page(entries, state["shops"], datetime.fromisoformat(state["checked"]))
        return
    now = datetime.now(ZoneInfo("Europe/London"))
    check = sys.argv[1:2] == ["--check"]
    entries = json.loads(Path(sys.argv[2] if check else "shops.json").read_text())
    if check and entries[0].get("show"):
        import re
        from reader import Shop
        from bs4 import BeautifulSoup
        def show(e):
            try:
                r = Shop().get(e["url"])
                soup = BeautifulSoup(r.text, "html.parser")
                raw = [m[0] for m in re.finditer(r".{90}(?:sale|% off|ends |deals).{90}", r.text, re.I)]
                links = [(re.sub(r"\s+", " ", a.get_text(" ", strip=True))[:50], a["href"][:110]) for a in soup.find_all("a", href=True) if re.search(r"sale|deal|offer|promo|winter|holiday|clearance", a["href"] + a.get_text(), re.I)]
                [t.decompose() for t in soup(["script", "style", "noscript"])]
                text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))
                return e["name"], r.url, len(r.text), text[:1200], list(dict.fromkeys(links))[:22], list(dict.fromkeys(raw))[:14]
            except Exception as x:
                return e["name"], repr(x)
        with ThreadPoolExecutor(32) as pool:
            for out in pool.map(show, entries):
                print("SHOW " + json.dumps(out, ensure_ascii=False))
        return
    readings = read_all(entries, now.date())
    for entry, reading in zip(entries, readings):
        print(json.dumps({"shop": entry["name"], **reading}, ensure_ascii=False))
    print(f"{sum(r['ok'] for r in readings)} of {len(entries)} shops read "
          f"in {(datetime.now(now.tzinfo) - now).seconds}s")
    if check:
        return

    old = json.loads(STATE.read_text())["shops"] if STATE.exists() else {}
    shops, alerts = {}, []
    for entry, reading in zip(entries, readings):
        name = entry["name"]
        shops[name], kind = tracker.update(old.get(name), reading, now.date())
        if kind:
            verb = "sale has started" if kind == "start" else "sale is deeper"
            alerts.append({"title": f"{name}: {verb}", "url": entry["url"],
                           "message": tracker.alert_text(kind, shops[name]["sale"])})
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps({"checked": now.isoformat(timespec="minutes"), "shops": shops},
                                indent=1, ensure_ascii=False) + "\n")
    Path("out").mkdir(exist_ok=True)
    Path("out/alerts.json").write_text(json.dumps(alerts, ensure_ascii=False))
    write_page(entries, shops, now)
    print(f"{len(alerts)} alerts")


if __name__ == "__main__":
    main()
