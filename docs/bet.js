"use strict";
// Zakładka „Obstaw”: wybór typów, wirtualna stawka i kupony zapisane w tej przeglądarce.
const Bet = (() => {
  const KEY = "football-picks:kupony:v1";
  const NAMES = { h: "1", d: "X", a: "2", o: "powyżej 2,5", u: "poniżej 2,5" };
  let offers, results, mine = [], slip = [], tab = "mecze", league = "all", stakeText = "", message = "", open = false;

  const read = () => { const v = JSON.parse(localStorage.getItem(KEY) || "[]"); return Array.isArray(v) ? v : []; };
  function write(next) {
    try { localStorage.setItem(KEY, JSON.stringify(next)); mine = next; return true; }
    catch (e) { console.error(e); message = "Przeglądarka nie pozwala zapisać kuponu (np. tryb prywatny)."; return false; }
  }
  const label = (l) => (l.sel === "h" ? `Wygra ${l.home}` : l.sel === "a" ? `Wygra ${l.away}` : l.sel === "d" ? "Remis" : `Gole ${NAMES[l.sel]}`);
  const started = (x) => new Date(x.kickoff) <= new Date();
  const button = (text, onclick, attrs = {}) => { const b = el("button", { type: "button", ...attrs }, text); b.onclick = onclick; return b; };

  function pickButton(m, sel, best) {
    const p = m.picks[sel], leg = { id: m.id, league: m.league, home: m.home, away: m.away, date: m.date, kickoff: m.kickoff, sel, odds: p.odds, prob: p.prob, status: "open", score: null };
    const on = slip.some((x) => x.id === m.id && x.sel === sel);
    const b = button("", () => { slip = Coupon.toggle(slip, leg); message = ""; render(`${m.id}|${sel}`); },
      { class: best ? "bet best" : "bet", "aria-pressed": String(on), "data-key": `${m.id}|${sel}` });
    b.append(el("span", {}, label(leg), el("small", {}, `szansa wg modelu ${pct(p.prob)}`)), el("b", {}, num(p.odds)));
    return b;
  }

  const notice = () => el("div", { class: "warn", role: "status" }, message);
  const expanded = new Set();
  function match(m) {
    const more = el("details", expanded.has(m.id) ? { open: "" } : {}, el("summary", {}, "Inne typy"),
      el("div", { class: "bets" }, Object.keys(NAMES).filter((s) => s !== m.best).map((s) => pickButton(m, s, false))));
    more.ontoggle = () => (more.open ? expanded.add(m.id) : expanded.delete(m.id));
    return el("article", { class: "card" }, el("div", { class: "match" }, `${m.home} – ${m.away}`),
      el("div", { class: "muted" }, `${m.league_name} · ${time(m.kickoff, { hour: "2-digit", minute: "2-digit" })}`),
      el("div", { class: "muted hint" }, "Najlepiej dopasowany typ"), pickButton(m, m.best, true), more);
  }

  function place() {
    const stake = Coupon.parseStake(stakeText);
    if (stake === null) { message = "Wpisz stawkę, np. 20 albo 12,50."; open = true; render("stake"); return; }
    if (slip.some(started)) { slip = slip.filter((l) => !started(l)); message = "Usunięto mecz, który już się zaczął. Sprawdź kupon i postaw ponownie."; render(); return; }
    const c = { id: crypto.randomUUID(), created: new Date().toISOString(), stake, legs: slip, status: "open", payout: null };
    if (write([c, ...read()])) {
      navigator.storage?.persist?.(); // prosi przeglądarkę, by nie kasowała danych
      slip = []; stakeText = ""; open = false; tab = "moje"; message = "Kupon zapisany.";
    }
    render();
    scrollTo(0, 0);
  }

  function slipPanel() {
    if (!slip.length) return null;
    const total = Coupon.totalOdds(slip);
    const win = el("b", { id: "win" }), note = el("p", { class: "muted" });
    const refresh = () => {
      const s = Coupon.parseStake(stakeText);
      win.textContent = s === null ? "–" : `${num(Coupon.winnings(s, slip, offers.tax))} zł`;
      note.textContent = `Szansa całego kuponu wg modelu: ${pct(Coupon.chance(slip))}.`;
    };
    const input = el("input", { id: "stake", "data-key": "stake", inputmode: "decimal", autocomplete: "off", placeholder: "wpisz kwotę", maxlength: "12" });
    input.value = stakeText;
    input.oninput = () => { stakeText = input.value; refresh(); };
    const form = el("form", {}, el("label", { for: "stake" }, "Wirtualna stawka (zł)"), input,
      el("div", { class: "pick" }, el("span", {}, "Możliwa wygrana"), win), note, el("button", { class: "primary" }, "Postaw wirtualnie"));
    form.onsubmit = (e) => { e.preventDefault(); place(); };
    refresh();
    return el("aside", { class: "slip", "aria-label": "Twój kupon" },
      button(`Kupon (${slip.length}) · kurs ${num(total)} ${open ? "▾" : "▴"}`, () => { open = !open; render("slip"); }, { class: "slip-head", "aria-expanded": String(open), "data-key": "slip" }),
      open ? el("div", { class: "slip-body" },
        slip.map((l) => el("div", { class: "leg pick" }, el("span", {}, el("strong", {}, label(l)), el("div", { class: "muted" }, `${l.home} – ${l.away}`)),
          el("span", { class: "right" }, el("b", {}, num(l.odds)), button("Usuń", () => { slip = Coupon.toggle(slip, l); render("slip"); }, { "aria-label": `Usuń ${l.home} – ${l.away}` })))),
        message ? notice() : null, form) : null);
  }

  function myCoupon(c) {
    const cancel = c.status === "open" && !c.legs.some(started)
      ? button("Anuluj kupon", (e) => {
        if (e.target.dataset.sure) { write(read().filter((x) => x.id !== c.id)); message = "Kupon anulowany."; render(); }
        else { e.target.dataset.sure = "1"; e.target.textContent = "Na pewno anulować?"; }
      }) : null;
    return el("article", { class: "card" },
      el("div", { class: "top" }, el("span", {}, `${num(c.stake)} zł`, el("span", { class: "muted" }, ` · kurs ${num(Coupon.totalOdds(c.legs))}`)), status(c.status)),
      c.legs.map((l) => el("div", { class: "leg" }, el("div", { class: "match" }, `${l.home} – ${l.away}`, l.score ? ` ${l.score}` : ""),
        el("div", { class: "muted" }, time(l.kickoff, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }), l.status === "open" ? "" : ` · ${STATUS[l.status]}`),
        el("div", { class: "pick" }, el("span", {}, label(l)), el("b", {}, num(l.odds))))),
      el("p", {}, c.payout === null ? `Możliwa wygrana: ${num(Coupon.winnings(c.stake, c.legs, offers.tax))} zł` : `Wypłata: ${num(c.payout)} zł`), cancel);
  }

  function matchesView() {
    const all = offers.matches.filter((m) => !started(m));
    if (!all.length) return [empty("Brak meczów do obstawienia", "W ciągu 7 dni nie ma meczów z kompletem kursów.")];
    const leagues = [...new Map(all.map((m) => [m.league, m.league_name]))];
    if (!leagues.some(([k]) => k === league)) league = "all";
    const list = all.filter((m) => league === "all" || m.league === league);
    const dayOf = (m) => new Date(m.kickoff).toLocaleDateString("sv-SE", { timeZone: "Europe/Warsaw" });
    return [
      el("div", { class: "filters" }, [["all", "Wszystkie"], ...leagues].map(([k, name]) => button(name, () => { league = k; render("lg-" + k); }, { "aria-pressed": String(league === k), "data-key": "lg-" + k }))),
      ...[...new Set(list.map(dayOf))].flatMap((d) => [el("h2", {}, day(d)), el("div", { class: "cards" }, list.filter((m) => dayOf(m) === d).map(match))]),
      el("p", { class: "muted" }, `Kursy z ${time(offers.fetched_at, { dateStyle: "long", timeStyle: "short" })}, odświeżane raz dziennie.` +
        (offers.waiting ? ` Mecze czekające na komplet kursów: ${offers.waiting}.` : "") +
        " Podpowiedź to najbardziej prawdopodobny typ z kursem od 1,5. To nie znaczy, że się opłaca: backtest nie wykazał przewagi nad bukmacherem."),
    ];
  }

  function mineView() {
    if (!mine.length) return [empty("Nie masz jeszcze kuponów", "Wybierz typy w zakładce Mecze i wpisz stawkę.")];
    const s = Coupon.stats(mine);
    return [
      el("div", { class: "tiles" }, tile("Skuteczność", pct(s.hit), `${s.wins} z ${s.settled} rozliczonych`), tile("Zysk", `${s.profit > 0 ? "+" : ""}${num(s.profit)} zł`),
        tile("ROI", pct(s.roi, true)), tile("W grze", String(s.open))),
      el("h2", {}, "Kupony"), el("div", { class: "cards" }, mine.map(myCoupon)),
      el("p", { class: "muted" }, "Kupony są zapisane tylko w tej przeglądarce. Wyczyszczenie jej danych je usunie. Wygrane liczymy bez podatku 12% od stawki."),
    ];
  }

  function render(focus) {
    const root = $("view-obstaw");
    root.replaceChildren(...[
      el("div", { class: "filters" }, button("Mecze", () => { tab = "mecze"; message = ""; render("t1"); }, { "aria-pressed": String(tab === "mecze"), "data-key": "t1" }),
        button(`Moje kupony (${mine.length})`, () => { tab = "moje"; message = ""; render("t2"); }, { "aria-pressed": String(tab === "moje"), "data-key": "t2" })),
      message && !(open && slip.length) ? notice() : null,
      ...(tab === "mecze" ? matchesView() : mineView()), slipPanel()].filter(Boolean));
    if (focus) [...root.querySelectorAll("[data-key]")].find((n) => n.dataset.key === focus)?.focus({ preventScroll: focus !== "stake" });
  }

  async function start() {
    try {
      [offers, results] = await Promise.all([load("offers"), load("results")]);
    } catch (e) {
      console.error(e);
      $("view-obstaw").replaceChildren(empty("Nie udało się wczytać meczów", "Odśwież stronę za chwilę. Twoje kupony są bezpieczne."));
      return;
    }
    try { mine = read(); } catch (e) { console.error(e); }
    const settled = mine.map((c) => Coupon.settle(c, results, Date.now(), offers));
    if (JSON.stringify(settled) !== JSON.stringify(mine)) write(settled);
    addEventListener("storage", (e) => { if (e.key === KEY) { mine = read(); render(); } }); // druga karta
    render();
  }
  return { start };
})();
Bet.start();
