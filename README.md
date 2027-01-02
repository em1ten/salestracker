# salestracker

Tracks which good UK shops have a sale on, how deep it is, and any discount
code open to everyone. It doesn't list products.

    pip install -r requirements.txt
    python scan.py                        # reads every shop, updates data/ and site/
    python scan.py --check more.json      # only tests whether shops can be read
    pip install pytest && python -m pytest

- `shops.json`: the shops. To add one, add a line. `icon` and `label` (the name shown) are optional. `"everyday": true` marks high street and discount shops, which come after the others on the page; it doesn't touch the rating. `stocks` names the sought-after brands a shop carries: it is shown on the tile, and the shop comes first in its category. `"named": true` is for game stores that always have some deals: only a sale with a name, such as "Winter Sale", counts. `"codes": false` hides codes that are only for single products. Set `feed` to true if the
  shop has a Shopify `/products.json`.
- `reader.py`: reads one shop. The homepage wording comes first. Only when it
  mentions no sale does a small sample of the feed decide. Use `"rating"` for a shop that is
  discounted all year: its feed then helps to rate a sale but never decides that one is on.
- `salepage.py`: finds the shop's sale page from its menu (or from `sale` in `shops.json`), measures what is reduced
  there and picks one example. In `shops.json`, `"sale": false` skips this for a shop.
- `pictures.py`: makes a small picture for each sale.
- `tracker.py`: keeps each sale's history and decides on alerts. A page that
  can't be read changes nothing. A sale ends after two clean reads without it.
  A shop's first read never alerts.
- `rating.py`: rates a sale big, good or small.
- `page.py`, `template.html`, `static/`: the page.
- `sizes.py`, `brands.py`: which sizes the examples come in, and which brands each shop stocks (`data/brands.json`).
- `watch.py`: checks single items for a lower price or a size coming back.
- `notify.py`: sends alerts to the ntfy topic in the `NTFY_TOPIC` secret: very good new sales straight away, and a
  summary after 07:30 and after 18:30. The optional `MY_LIST` secret adds starred shops, followed brands and
  watched items. The page's "Copy my list" button makes it, and it stays out of the repository.
- Shops of type `Baby` stay out of the main list and counts, and show when asked for.

It identifies itself as a bot, obeys robots.txt and never retries a refusal.
Shops that refuse are left out.

The "Scan shops" workflow asks GitHub for a check every ten minutes and reads the shops at most about once an hour (GitHub starts
scheduled runs late or not at all). It saves the results to
`data/`, sends alerts and publishes the page to
https://em1ten.github.io/salestracker/. To stop it, disable the workflow under
Actions.
