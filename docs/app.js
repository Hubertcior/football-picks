"use strict";
const $ = (id) => document.getElementById(id);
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
const DONE = ["Kupon postawiony.", "Zmiany zapisane.", "Kupon anulowany.", "Kopia gotowa.", "Wyzwanie wysłane.", "Wyzwanie przyjęte.", "Typy zapisane.", "Powiadomienia włączone.", "Powiadomienia wyłączone.", "Drużyna zapisana.", "Drużyna usunięta."]; // te komunikaty to potwierdzenia, nie ostrzeżenia
const notice = (text) => el("div", { class: DONE.includes(text) || /^(Dodano kupony|Rozliczone od)/.test(text) ? "warn ok" : "warn", role: "status" }, text);
// Zapisuje plik na urządzeniu.
function saveFile(file) {
  const a = el("a", { href: URL.createObjectURL(file), download: file.name });
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 60e3);
}
const localDay = (iso) => new Date(iso).toLocaleDateString("sv-SE", { timeZone: "Europe/Warsaw" });
const STAT_NAMES = { k: "Kartki", r: "Rzuty rożne", f: "Faule" };
const pickLabel = (m, sel) => (Coupon.statLine(sel) !== null ? `${STAT_NAMES[sel[0]]} ${sel[1] === "o" ? "powyżej" : "poniżej"} ${num(Coupon.statLine(sel), 1)}`
  : Coupon.goalLine(sel) !== null ? `Gole ${sel[0] === "o" ? "powyżej" : "poniżej"} ${num(Coupon.goalLine(sel), 1)}`
  : { h: `Wygra ${m.home}`, d: "Remis", a: `Wygra ${m.away}`, hd: `${m.home} lub remis`, da: `Remis lub ${m.away}`, ha: `${m.home} lub ${m.away}, bez remisu`,
    by: "Obie drużyny strzelą", bn: "Nie strzelą obie" }[sel]);
const empty = (title, text, action = null) => el("div", { class: "empty" }, el("strong", {}, title), el("p", { class: "muted" }, text), action);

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
    el("p", { class: "muted" }, "Osobny test modelu, niezależny od kuponu AI. Typ powstaje tylko wtedy, gdy model widzi przewagę nad kursem, więc większość dni jest pusta." + (d.coupons.some((c) => c.date === d.today) ? "" : ` Dziś (${day(d.today)}) nic nie wybrał.`)),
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

// Rama wykresu: szerokość z ekranu, dymek pod palcem lub kursorem, strzałki na klawiaturze.
// draw(s, W) rysuje i zwraca { x(i), mark(i | null) }.
function chart({ name, summary, n, height, text, draw }) {
  const fig = el("figure", { role: "group", "aria-label": name }), tip = el("div", { class: "tip", hidden: "" });
  const paint = () => {
    const W = Math.max(fig.clientWidth - 28, 200);
    const s = svg("svg", { viewBox: `0 0 ${W} ${height}`, height, tabindex: 0, role: "img", "aria-label": summary });
    const { x, mark } = draw(s, W);
    let at = n - 1;
    const show = (i) => {
      at = Math.min(Math.max(i, 0), n - 1);
      mark(at); tip.textContent = text(at); tip.hidden = false;
      tip.style.left = Math.min(Math.max(x(at) + 14 - tip.offsetWidth / 2, 4), fig.clientWidth - tip.offsetWidth - 4) + "px";
      tip.style.top = "4px";
    };
    s.onpointermove = s.onpointerdown = (e) => {
      const px = e.clientX - s.getBoundingClientRect().left;
      let best = 0;
      for (let i = 1; i < n; i++) if (Math.abs(x(i) - px) < Math.abs(x(best) - px)) best = i;
      show(best);
    };
    s.onpointerleave = s.onblur = () => { tip.hidden = true; mark(null); at = n - 1; };
    s.onkeydown = (e) => { const m = { ArrowLeft: -1, ArrowRight: 1 }[e.key]; if (m) { e.preventDefault(); show(tip.hidden ? at : at + m); } };
    fig.replaceChildren(s, tip);
  };
  let width = 0;
  new ResizeObserver(() => requestAnimationFrame(() => { if (fig.clientWidth && fig.clientWidth !== width) { width = fig.clientWidth; paint(); } })).observe(fig);
  return fig;
}
const niceStep = (rough) => { const mag = 10 ** Math.floor(Math.log10(rough)); return [1, 2, 5, 10].map((m) => m * mag).find((s) => s >= rough); };
const shortDay = (d) => d.slice(8) + "." + d.slice(5, 7);

// Linia salda w czasie. points: [{ date, value }], pierwszy punkt to start (date: null).
function lineChart(points, { name, format, axis, minRange, left }) {
  const vals = points.map((p) => p.value), H = 240, R = 12, T = 12, B = 28;
  return chart({ name, n: points.length, height: H, summary: `${name}: start ${format(vals[0])}, teraz ${format(vals.at(-1))}`,
    text: (i) => `${points[i].date ? day(points[i].date) : "Start"}: ${format(vals[i])}`,
    draw(s, W) {
      const step = niceStep(Math.max(Math.max(...vals) - Math.min(...vals), minRange) / 4);
      const lo = Math.floor(Math.min(...vals) / step) * step, hi = Math.max(Math.ceil(Math.max(...vals) / step) * step, lo + step);
      const x = (i) => left + (i / (points.length - 1)) * (W - left - R), y = (v) => T + ((hi - v) / (hi - lo)) * (H - T - B);
      for (let v = lo; v <= hi + step / 2; v += step) {
        s.append(svg("line", { x1: left, x2: W - R, y1: y(v), y2: y(v), stroke: Math.abs(v - vals[0]) < step / 1e6 ? "var(--muted)" : "var(--line)" }), svg("text", { x: left - 8, y: y(v) + 4, "text-anchor": "end" }, axis(v)));
      }
      const label = (p) => (p.date ? shortDay(p.date) : "start"), last = points.length - 1;
      s.append(svg("text", { x: left, y: H - 6 }, label(points[0])), svg("text", { x: W - R, y: H - 6, "text-anchor": "end" }, label(points[last])),
        svg("path", { d: points.map((p, i) => `${i ? "L" : "M"}${x(i)} ${y(p.value)}`).join(""), fill: "none", stroke: "var(--link)", "stroke-width": 3, "stroke-linejoin": "round" }));
      const line = svg("line", { y1: T, y2: H - B, stroke: "var(--muted)", visibility: "hidden" }), dot = svg("circle", { r: 5, fill: "var(--link)", stroke: "var(--paper)", "stroke-width": 2 });
      s.append(line, dot);
      const mark = (i) => {
        const k = i ?? last;
        line.setAttribute("x1", x(k)); line.setAttribute("x2", x(k)); line.setAttribute("visibility", i === null ? "hidden" : "visible");
        dot.setAttribute("cx", x(k)); dot.setAttribute("cy", y(vals[k]));
      };
      mark(null);
      return { x, mark };
    } });
}

function renderStats(d) {
  const a = d.stats.all.all_time, w = d.stats.all.last_7, settled = a.won + a.lost;
  const rows = [["Wszystkie", "all"], ["Single", "single"], ["Podwójne", "double"]].flatMap(([name, k]) =>
    [["7 dni", "last_7"], ["całość", "all_time"]].map(([label, p]) => {
      const s = d.stats[k][p];
      return { main: k === "all", cells: [`${name}, ${label}`, pct(s.roi, true), pct(s.hit), String(s.won + s.lost), pln(s.profit, true)] };
    }));
  $("view-statystyki").replaceChildren(
    el("p", { class: "muted" }, "Wyniki typów z przewagą, po 100 wirtualnych zł. Wyniki kuponów AI są w Profilu AI."),
    el("div", { class: "tiles" },
      tile("Skuteczność", pct(a.hit), `${a.won} z ${settled} rozliczonych`), tile("Zysk", pln(a.profit, true), "od początku"),
      tile("ROI, 7 dni", pct(w.roi, true), `rozliczone: ${w.won + w.lost}`), tile("ROI, całość", pct(a.roi, true), `w grze: ${a.open}`)),
    el("h2", {}, "Bankroll"),
    d.bankroll.length ? lineChart([{ date: null, value: d.start_bankroll }, ...d.bankroll], { name: "Bankroll", format: pln, axis: (v) => num(v, 0), minRange: 200, left: 62 }) : empty("Wykres czeka na wyniki", `Start: ${pln(d.start_bankroll)}. Linia pojawi się po pierwszym rozliczeniu.`),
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
    el("h2", {}, "Kupon AI na dziś"),
    el("p", {}, `Jeden kupon dziennie o kursie około 2,0. Trafiony w ${pct(b.daily.hit)} z ${b.daily.n} dni, ROI ${pct(b.daily.roi, true)} (przedział 95%: ${pct(b.daily.roi_ci[0], true)} do ${pct(b.daily.roi_ci[1], true)}).`),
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

async function load(name) {
  const r = await fetch(`data/${name}.json`, { cache: "no-cache" });
  if (!r.ok) throw new Error(`${name}: HTTP ${r.status}`);
  return r.json();
}

load("data").then((d) => {
  $("meta").textContent = `Aktualizacja: ${time(d.updated_at, { dateStyle: "long", timeStyle: "short" })}`;
  if (Date.now() - new Date(d.updated_at) > 48 * 3600e3) $("warnings").append(el("div", { class: "warn" }, "Dane mają ponad dwa dni. Automat mógł się zatrzymać."));
  if (d.warnings.length) $("warnings").append(el("div", { class: "warn" }, d.warnings.map((w) => el("div", {}, w))));
  renderHistory(d); renderStats(d);
}).catch((e) => {
  console.error(e);
  $("meta").textContent = "Brak danych";
  for (const v of ["historia", "statystyki"]) $("view-" + v).replaceChildren(empty("Nie udało się wczytać danych", "Odśwież stronę albo sprawdź ostatni przebieg automatu."));
});
load("backtest").then(renderBacktest).catch((e) => { console.error(e); $("view-backtest").replaceChildren(empty("Brak wyników backtestu", "Uruchom: python -m picks backtest")); });
