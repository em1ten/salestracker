"""Send the alerts that scan.py found, for starred shops only. Run after the new state is saved, so none is sent twice.

The page keeps stars in the browser. Its "Send my starred shops" button opens a GitHub issue called
"Starred shops" with one shop on each line, and the newest one that the repository's owner made is the list used.
"""

import json
import os
import sys
from pathlib import Path

import requests

PAGE = "https://em1ten.github.io/salestracker/"


def starred(session=requests):
    """The shops in the owner's newest "Starred shops" issue, or None if there isn't one."""
    repository = os.environ["GITHUB_REPOSITORY"]
    response = session.get(f"https://api.github.com/repos/{repository}/issues", timeout=20,
                           params={"creator": repository.split("/")[0], "state": "all", "per_page": 100},
                           headers={"Authorization": f"Bearer {os.environ['GH_TOKEN']}"})
    response.raise_for_status()
    for issue in response.json():  # newest first
        if issue["title"].strip().lower() == "starred shops" and "pull_request" not in issue:
            return {line.strip() for line in (issue["body"] or "").splitlines() if line.strip()}
    return None


def main():
    alerts = json.loads(Path("out/alerts.json").read_text())
    topic = os.environ.get("NTFY_TOPIC")
    if not topic:
        print(f"NTFY_TOPIC is not set; {len(alerts)} alerts not sent")
        return
    stars = starred()
    print(f"{len(stars or [])} starred shops")
    alerts = [alert for alert in alerts if alert["shop"] in (stars or [])]
    if "--test" in sys.argv:
        words = f"You'll hear about {len(stars)} starred shops." if stars else "Now star some shops and send them from Filters on the page."
        alerts.append({"title": "Test alert", "message": f"Sale alerts are working. {words}", "url": PAGE})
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
