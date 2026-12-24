# salestracker

Tracks which good UK menswear shops have a sale on.

Only the first step exists so far: a check of which shops can be read from
GitHub Actions. It sends no alerts and stores nothing between runs.

    pip install -r requirements.txt
    python check.py        # writes out/results.json and out/summary.md
    python check.py shops.json Kestin "Paul Smith"   # only these shops
    pip install pytest && python -m pytest

Shops are listed in `shops.json`; `candidates.json` holds possible additions.
The workflow runs by hand, so that a code push never re-reads every shop. For each one, `check.py` reads robots.txt,
the homepage and, where `feed` is true, the Shopify `/products.json` feed. It
identifies itself as a bot, obeys robots.txt and never retries a refusal.
