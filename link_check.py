"""One-off: which shops' homepages mention an affiliate programme or load an affiliate network's tag? Saves nothing."""
import json, re
from concurrent.futures import ThreadPoolExecutor
from reader import Shop
MARKS = {
 "Awin": r"dwin1\.com|awin1\.com|zenaps\.com|\bawin\b",
 "Rakuten": r"linksynergy|rakutenmarketing|rmp\.rakuten",
 "Impact": r"impactcdn\.com|impactradius|\bojrq\.net|sjv\.io|pxf\.io",
 "Partnerize": r"prf\.hn|partnerize|performancehorizon",
 "CJ": r"mczbf\.com|emjcd\.com|cj\.dotomi|cjevent",
 "Webgains": r"webgains", "Tradedoubler": r"tradedoubler|tradetracker", "ShareASale": r"shareasale",
 "Shopify app": r"refersion|goaffpro|uppromote|affiliatly|leaddyno|socialsnowball|bixgrow|secomapp",
}
LINK = re.compile(r"<a\b[^>]*href=[\"']([^\"']*)[\"'][^>]*>(.{0,200}?)</a>", re.I | re.S)
def check(shop):
    try:
        html = Shop().get(shop["url"]).text
    except Exception as e:
        return {"name": shop["name"], "type": shop["type"], "error": str(e)[:60]}
    nets = [n for n, p in MARKS.items() if re.search(p, html, re.I)]
    links = [h for h, t in LINK.findall(html) if re.search(r"affiliate", h + " " + t, re.I)][:2]
    return {"name": shop["name"], "type": shop["type"], "nets": nets, "links": links}
with ThreadPoolExecutor(32) as pool:
    for r in pool.map(check, json.load(open("shops.json"))):
        print("RESULT " + json.dumps(r))
