// What the three trial designs share: the data, stars, light and dark, search and the choice of category.
const { sales, total, checked, icons, short } = JSON.parse(document.getElementById("data").textContent);
const $ = q => document.querySelector(q), esc = t => String(t ?? "").replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const read = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } };
const keep = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} };
const mine = new Set(read("mine", [])), gone = new Set(read("gone", []));
const all = sales.filter(s => !gone.has(s.id)), main = all.filter(s => s.t !== "Baby");
const count = {}; for (const s of all) count[s.t] = (count[s.t] ?? 0) + 1;
const types = Object.keys(count).filter(t => t !== "Baby").sort((a, b) => count[b] - count[a]).concat(count.Baby ? ["Baby"] : []);
const today = new Date().toLocaleDateString("sv"), plus = n => { const d = new Date(); d.setDate(d.getDate() + n); return d.toLocaleDateString("sv"); };
const icon = n => `<svg class="i" aria-hidden="true"><use href="#${n}"/></svg>`, tIcon = t => icon(icons[t] ?? "tag"), tName = t => short[t] ?? t;
const best = main.filter(s => s.good && s.bars === 3).sort((a, b) => b.score - a.score).slice(0, 5);
const when = s => s.e === today ? "Ends today" : s.e === plus(1) ? "Ends tomorrow" : s.e > today ? "Ends " + new Date(s.e + "T12:00").toLocaleDateString("en-GB", s.e < plus(7) ? { weekday: "long" } : { day: "numeric", month: "short" }) : "";
const pic = s => s.p ? `<img src="${esc(s.p)}" alt="" loading="lazy"${s.c ? ` class="whole" style="background:${s.c}"` : ""}>` : tIcon(s.t);
const link = s => `<a class="go" href="${esc(s.u)}" target="_blank" rel="noreferrer">${esc(s.n)}</a>`;
const fig = s => `${s.s ? `<small>${esc(s.s)}</small> ` : ""}<b>${esc(s.b)}</b>`;
const eg = s => s.deal ? `<p class="eg">${esc(s.deal[0])} <b>${esc(s.deal[1])}</b>${s.deal[2] ? ` <s>${esc(s.deal[2])}</s>` : ""}</p>` : "";
const star = s => `<button class="star" data-star="${esc(s.id)}" aria-pressed="${mine.has(s.id)}" aria-label="${esc(s.n)} in my shops">${icon("star")}</button>`;
const view = { type: "", find: "" };
const wanted = () => (view.find ? all.filter(s => s.n.toLowerCase().includes(view.find)) : view.type === "mine" ? all.filter(s => mine.has(s.id))
  : view.type ? all.filter(s => s.t === view.type) : main);
function start(draw) {
  const light = () => (document.documentElement.dataset.theme = (() => { try { return localStorage.getItem("theme"); } catch {} })() || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"));
  light();
  document.addEventListener("click", e => {
    const b = e.target.closest("button"); if (!b) return;
    if (b.dataset.star) { mine.delete(b.dataset.star) || mine.add(b.dataset.star); keep("mine", [...mine]); b.setAttribute("aria-pressed", mine.has(b.dataset.star)); }
    if (b.id === "theme") { try { localStorage.setItem("theme", document.documentElement.dataset.theme === "dark" ? "light" : "dark"); } catch {} light(); }
    if (b.dataset.type !== undefined) { view.type = b.dataset.type; view.find = ""; if ($("#find")) $("#find").value = ""; draw(); mark(); scrollTo(0, 0); }
  });
  const mark = () => document.querySelectorAll("[data-type]").forEach(b => b.setAttribute("aria-pressed", b.dataset.type === view.type));
  $("#find")?.addEventListener("input", e => { view.find = e.target.value.trim().toLowerCase(); draw(); });
  draw(); mark();
}
