"""Read every shop once, update data/state.json, build the page and list the alerts.

    python scan.py                 normal run
    python scan.py --check a.json  only print what can be read, saving nothing
"""

import json
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import page
import tracker
from reader import read

STATE = Path("data/state.json")


def read_all(entries, today):
    with ThreadPoolExecutor(max_workers=16) as pool:
        return list(pool.map(lambda entry: read(entry, today), entries))


def main():
    now = datetime.now(ZoneInfo("Europe/London"))
    check = sys.argv[1:2] == ["--check"]
    entries = json.loads(Path(sys.argv[2] if check else "shops.json").read_text())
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
    for folder in ("out", "site"):
        Path(folder).mkdir(exist_ok=True)
    Path("out/alerts.json").write_text(json.dumps(alerts, ensure_ascii=False))
    shutil.copytree("static", "site", dirs_exist_ok=True)
    Path("site/index.html").write_text(page.build(entries, shops, now))
    print(f"{len(alerts)} alerts")


if __name__ == "__main__":
    main()
