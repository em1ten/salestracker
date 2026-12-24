"""Send the alerts that scan.py found. Run after the new state is saved, so none is sent twice."""

import json
import os
import sys
from pathlib import Path

import requests

PAGE = "https://em1ten.github.io/salestracker/"


def main():
    alerts = json.loads(Path("out/alerts.json").read_text())
    if "--test" in sys.argv:
        alerts.append({"title": "Test alert", "message": "Sale alerts are working.", "url": PAGE})
    topic = os.environ.get("NTFY_TOPIC")
    if not topic:
        print(f"NTFY_TOPIC is not set; {len(alerts)} alerts not sent")
        return
    failed = 0
    for alert in alerts:
        try:
            requests.post("https://ntfy.sh/", timeout=20, json={
                "topic": topic, "title": alert["title"], "message": alert["message"], "click": alert["url"],
            }).raise_for_status()
        except requests.RequestException as error:
            failed += 1
            print(f"{alert['title']}: {type(error).__name__}")  # the error text could show the topic
    if failed:
        raise SystemExit(f"{failed} of {len(alerts)} alerts failed")


if __name__ == "__main__":
    main()
