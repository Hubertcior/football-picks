"use strict";
const $ = (id) => document.getElementById(id);
const VIEWS = ["dzis", "obstaw", "liga", "historia", "statystyki", "backtest"];
const STATUS = { won: "wygrana", lost: "przegrana", open: "w grze", void: "zwrot" };

// Element DOM z tekstem wstawianym bezpiecznie (nigdy przez innerHTML).
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (v !== null && v !== undefined) node.setAttribute(k, v);
  node.append(...children.flat().filter((c) => c !== null && c !== undefined));
  return node;
}
const nf = (d) => new Intl.NumberFormat("pl-PL", { minimumFractionDigits: d, maximumFractionDigits: d, useGrouping: "always" });
const num = (x, d = 2) => (x === null || x === undefined ? "–" : nf(d).format(x));
const pct = (x, sign = false) => (x === null || x === undefined ? "–" : (sign && x > 0 ? "+" : "") + num(100 * x, 1) + "%");
const pln = (x, sign = false) => (sign && x > 0 ? "+" : "") + num(x, 0) + " zł";
const time = (iso, opts) => new Date(iso).toLocaleString("pl-PL", { timeZone: "Europe/Warsaw", ...opts });
const day = (d) => new Date(d + "T12:00:00Z").toLocaleDateString("pl-PL", { day: "numeric", month: "long", year: "numeric" });
const status = (s) => el("span", { class: "status " + s }, STATUS[s]);
const button = (text, onclick, attrs = {}) => { const b = el("button", { type: "button", ...attrs }, text); b.onclick = onclick; return b; };
const notice = (text) => el("div", { class: "warn", role: "status" }, text);
const localDay = (iso) => new Date(iso).toLocaleDateString("sv-SE", { timeZone: "Europe/Warsaw" });
const pickLabel = (m, sel) => ({ h: `Wygra ${m.home}`, d: "Remis", a: `Wygra ${m.away}`, o: "Gole powyżej 2,5", u: "Gole poniżej 2,5" })[sel];
const empty = (title, text) => el("div", { class: "empty" }, el("strong", {}, title), el("p", { class: "muted" }, text));

function coupon(c) {
  return el("article", { class: "card" },
    el("div", { class: "top" },
      el("span", {}, c.kind === "single" ? "Single" : "Podwójny", el("span", { class: "muted" }, ` · kurs ${num(c.odds)} · ${pln(c.stake)}`)),
      status(c.status)),
    c.legs.map((l) => el("div", { class: "leg" },
      el("div", { class: "match" }, `${l.home} – ${l.away}`, l.score ? ` ${l.score}` : ""),
      el("div", { class: "muted" }, `${l.league} · ${time(l.kickoff, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}`),
      el("div", { class: "pick" }, el("span", {}, `${l.market}: ${l.pick}`), el("b", {}, num(l.odds))),
      el("div", { class: "muted" }, `Model ${pct(l.prob)} · rynek ${pct(l.market_prob)} · ${l.source}`))),
    c.payout === null ? null : el("p", { class: "muted" }, `Wypłata: ${num(c.payout)} zł`));
}

function renderToday(d) {
  const list = d.coupons.filter((c) => c.date === d.today);
  $("view-dzis").replaceChildren(
    el("h2", {}, `Kupony modelu na ${day(d.today)}`),
    list.length ? el("div", { class: "cards" }, list.map(coupon))
      : d.fixtures ? empty("Dziś bez typów", `Sprawdzonych meczów: ${d.fixtures}. Żaden kurs nie dał wymaganej przewagi.`)
        : empty("Brak meczów", "W najbliższej dobie nie gra żadna z pięciu lig."));
}

function renderHistory(d, filter = "all") {
  const count = (k) => (k === "all" ? d.coupons.length : d.coupons.filter((c) => c.status === k).length);
  const keys = ["all", "won", "lost", "open"].concat(count("void") ? ["void"] : []);
  const list = d.coupons.filter((c) => filter === "all" || c.status === filter);
  const buttons = keys.map((k) => {
    const b = el("button", { type: "button", "aria-pressed": String(k === filter), "data-k": k }, `${k === "all" ? "wszystkie" : STATUS[k]} (${count(k)})`);
    b.onclick = () => { renderHistory(d, k); $("view-historia").querySelector(`[data-k=${k}]`).focus(); };
    return b;
  });
  const dates = [...new Set(list.map((c) => c.date))];
  $("view-historia").replaceChildren(
    el("div", { class: "filters" }, buttons),
    ...(list.length
      ? dates.flatMap((x) => [el("h2", {}, day(x)), el("div", { class: "cards" }, list.filter((c) => c.date === x).map(coupon))])
      : [empty("Nic tu jeszcze nie ma", "Kupony pojawią się po pierwszych typach.")]));
}

const tile = (label, value, note) => el("div", { class: "tile" }, el("span", { class: "muted" }, label), el("b", {}, value), note ? el("span", { class: "muted" }, note) : null);

function table(head, rows) {
  return el("div", { class: "scroll", tabindex: "0" }, el("table", {},
    el("thead", {}, el("tr", {}, head.map((h) => el("th", { scope: "col" }, h)))),
    el("tbody", {}, rows.map((r) => el("tr", { class: r.main ? "main" : null }, r.cells.map((c) => el("td", {}, c)))))));
}

function svg(tag, attrs, text) {
  const n = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  if (text) n.textContent = text;
  return n;
}

function bankrollChart(d) {
  const pts = [{ date: null, value: d.start_bankroll }, ...d.bankroll];
  const fig = el("figure", { role: "group", "aria-label": "Wykres bankrolla" });
  const tip = el("div", { class: "tip", hidden: "" });
  const draw = () => {
    const W = Math.max(fig.clientWidth - 28, 200), H = 240, L = 62, R = 12, T = 12, B = 28;
    const vals = pts.map((p) => p.value), rough = Math.max(Math.max(...vals) - Math.min(...vals), 200) / 4;
    const mag = 10 ** Math.floor(Math.log10(rough)), step = [1, 2, 5, 10].map((m) => m * mag).find((s) => s >= rough);
    const lo = Math.floor(Math.min(...vals) / step) * step, hi = Math.max(Math.ceil(Math.max(...vals) / step) * step, lo + step);
    const x = (i) => L + (i / (pts.length - 1)) * (W - L - R), y = (v) => T + ((hi - v) / (hi - lo)) * (H - T - B);
    const s = svg("svg", { viewBox: `0 0 ${W} ${H}`, height: H, tabindex: 0, role: "img",
      "aria-label": `Bankroll: start ${pln(pts[0].value)}, teraz ${pln(vals.at(-1))}` });
    for (let v = lo; v <= hi + step / 2; v += step) {
      s.append(svg("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), stroke: v === d.start_bankroll ? "#777" : "#333" }),
        svg("text", { x: L - 8, y: y(v) + 4, "text-anchor": "end" }, num(v, 0)));
    }
    const label = (p) => (p.date ? p.date.slice(8) + "." + p.date.slice(5, 7) : "start");
    s.append(svg("text", { x: L, y: H - 6 }, label(pts[0])), svg("text", { x: W - R, y: H - 6, "text-anchor": "end" }, label(pts.at(-1))));
    s.append(svg("path", { d: pts.map((p, i) => `${i ? "L" : "M"}${x(i)} ${y(p.value)}`).join(""), fill: "none", stroke: "#338ced", "stroke-width": 2, "stroke-linejoin": "round" }));
    const line = svg("line", { y1: T, y2: H - B, stroke: "#a3a3a3", visibility: "hidden" });
    const dot = svg("circle", { r: 5, fill: "#338ced", stroke: "#191919", "stroke-width": 2, cx: x(pts.length - 1), cy: y(vals.at(-1)) });
    s.append(line, dot);
    let at = pts.length - 1;
    const show = (i) => {
      at = Math.min(Math.max(i, 0), pts.length - 1);
      const px = x(at), py = y(pts[at].value);
      line.setAttribute("x1", px); line.setAttribute("x2", px); line.setAttribute("visibility", "visible");
      dot.setAttribute("cx", px); dot.setAttribute("cy", py);
      tip.textContent = `${pts[at].date ? day(pts[at].date) : "Start"}: ${pln(pts[at].value)}`;
      tip.hidden = false;
      tip.style.left = Math.min(Math.max(px + 14 - tip.offsetWidth / 2, 4), fig.clientWidth - tip.offsetWidth - 4) + "px";
      tip.style.top = "4px";
    };
    const hide = () => { tip.hidden = true; line.setAttribute("visibility", "hidden"); dot.setAttribute("cx", x(pts.length - 1)); dot.setAttribute("cy", y(vals.at(-1))); at = pts.length - 1; };
    s.onpointermove = s.onpointerdown = (e) => show(Math.round(((e.clientX - s.getBoundingClientRect().left - L) / (W - L - R)) * (pts.length - 1)));
    s.onpointerleave = s.onblur = hide;
    s.onkeydown = (e) => { const m = { ArrowLeft: -1, ArrowRight: 1 }[e.key]; if (m) { e.preventDefault(); show(at + m); } };
    fig.replaceChildren(s, tip);
  };
  let width = 0;
  new ResizeObserver(() => { if (fig.clientWidth && fig.clientWidth !== width) { width = fig.clientWidth; draw(); } }).observe(fig);
  return fig;
}

function renderStats(d) {
  const a = d.stats.all.all_time, w = d.stats.all.last_7, settled = a.won + a.lost;
  const rows = [["Wszystkie", "all"], ["Single", "single"], ["Podwójne", "double"]].flatMap(([name, k]) =>
    [["7 dni", "last_7"], ["całość", "all_time"]].map(([label, p]) => {
      const s = d.stats[k][p];
      return { main: k === "all", cells: [`${name}, ${label}`, pct(s.roi, true), pct(s.hit), String(s.won + s.lost), pln(s.profit, true)] };
    }));
  $("view-statystyki").replaceChildren(
    el("div", { class: "tiles" },
      tile("Skuteczność", pct(a.hit), `${a.won} z ${settled} rozliczonych`), tile("Zysk", pln(a.profit, true), "od początku"),
      tile("ROI, 7 dni", pct(w.roi, true), `rozliczone: ${w.won + w.lost}`), tile("ROI, całość", pct(a.roi, true), `w grze: ${a.open}`)),
    el("h2", {}, "Bankroll"),
    d.bankroll.length ? bankrollChart(d) : empty("Wykres czeka na wyniki", `Start: ${pln(d.start_bankroll)}. Linia pojawi się po pierwszym rozliczeniu.`),
    d.bankroll.length ? el("details", {}, el("summary", {}, "Pokaż dane wykresu"),
      table(["Dzień", "Bankroll"], [...d.bankroll].reverse().map((b) => ({ cells: [day(b.date), pln(b.value)] })))) : "",
    el("h2", {}, "Single i podwójne"), table(["Grupa", "ROI", "Skuteczność", "Rozliczone", "Zysk"], rows),
    settled < 200 ? el("p", { class: "muted" }, "Przy tak małej liczbie kuponów o wyniku decyduje głównie przypadek.") : "");
}

function renderBacktest(b) {
  const f = b.variants.find((v) => v.key === "final"), m = b.variants.find((v) => v.key === "market");
  const s = f.singles, sure = s.roi_ci && s.roi_ci[0] > 0;
  const bets = (k) => b.variants.map((v) => ({ main: v === f, cells: [v.name, pct(v[k].roi, true), String(v[k].n), pct(v[k].hit),
    v[k].roi_ci ? `${pct(v[k].roi_ci[0], true)} do ${pct(v[k].roi_ci[1], true)}` : "–", pln(v[k].drawdown)] }));
  const head = ["Model", "ROI", "Typów", "Skuteczność", "Przedział 95%", "Obsunięcie"];
  $("view-backtest").replaceChildren(
    el("h2", {}, sure ? "Backtest wskazuje na przewagę" : "Backtest nie potwierdza przewagi nad bukmacherem"),
    el("p", {}, `Sezony ${b.seasons[0]}–${b.seasons.at(-1)}, meczów: ${num(b.matches, 0)}. Model końcowy ma ROI ${pct(s.roi, true)} na ${s.n} singlach` +
      (sure ? "." : s.roi_ci ? `, ale przedział niepewności obejmuje zero (${pct(s.roi_ci[0], true)} do ${pct(s.roi_ci[1], true)}).` : ".") +
      ` Jego prognozy 1X2 są niemal tak samo dokładne jak same kursy: log loss ${num(f.quality.logloss_1x2, 4)} wobec ${num(m.quality.logloss_1x2, 4)}.`),
    el("h2", {}, "Single"), table(head, bets("singles")),
    el("p", { class: "muted" }, `Baseline nie stawia nic, bo według samych kursów żaden zakład nie jest opłacalny. Stawianie każdego kursu 1,8–2,2 bez modelu dałoby ROI ${pct(b.bet_everything.roi, true)}.`),
    el("h2", {}, "Kupony podwójne"), table(head, bets("doubles")),
    el("h2", {}, "Jakość prognoz"),
    table(["Model", "Trafność 1X2", "Log loss 1X2", "Brier 1X2", "Log loss 2.5", "Brier 2.5"], b.variants.map((v) => ({ main: v === f, cells: [v.name, pct(v.quality.accuracy),
      num(v.quality.logloss_1x2, 4), num(v.quality.brier_1x2, 4), num(v.quality.logloss_ou, 4), num(v.quality.brier_ou, 4)] }))),
    el("p", { class: "muted" }, "Log loss i Brier: im mniej, tym lepiej."),
    el("h2", {}, "Model końcowy w sezonach"),
    table(["Sezon", "Singli", "Skuteczność", "ROI"], b.by_season.map((x) => ({ cells: [x.season, String(x.singles.n), pct(x.singles.hit), pct(x.singles.roi, true)] }))),
    el("h2", {}, "Kalibracja 1X2"),
    table(["Model mówił", "Zdarzyło się", "Prognoz"], b.calibration.map((c) => ({ cells: [pct(c.p), pct(c.actual), num(c.n, 0)] }))));
}

function route() {
  const name = location.hash.slice(1).split("/")[0], view = VIEWS.includes(name) ? name : "dzis"; // „#liga/KOD” to zaproszenie
  for (const v of VIEWS) $("view-" + v).hidden = v !== view;
  for (const a of document.querySelectorAll("nav a")) a.hash === "#" + view ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current");
  scrollTo(0, 0);
}

async function load(name) {
  const r = await fetch(`data/${name}.json`, { cache: "no-cache" });
  if (!r.ok) throw new Error(`${name}: HTTP ${r.status}`);
  return r.json();
}

addEventListener("hashchange", route);
route();
load("data").then((d) => {
  $("meta").textContent = `Aktualizacja: ${time(d.updated_at, { dateStyle: "long", timeStyle: "short" })} · Kuponów modelu: ${d.coupons.length}`;
  if (Date.now() - new Date(d.updated_at) > 48 * 3600e3) $("warnings").append(el("div", { class: "warn" }, "Dane mają ponad dwa dni. Automat mógł się zatrzymać."));
  if (d.warnings.length) $("warnings").append(el("div", { class: "warn" }, d.warnings.map((w) => el("div", {}, w))));
  renderToday(d); renderHistory(d); renderStats(d);
}).catch((e) => {
  console.error(e);
  $("meta").textContent = "Brak danych";
  for (const v of ["dzis", "historia", "statystyki"]) $("view-" + v).replaceChildren(empty("Nie udało się wczytać danych", "Odśwież stronę albo sprawdź ostatni przebieg automatu."));
});
load("backtest").then(renderBacktest).catch((e) => { console.error(e); $("view-backtest").replaceChildren(empty("Brak wyników backtestu", "Uruchom: python -m picks backtest")); });
