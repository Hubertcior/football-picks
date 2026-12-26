"use strict";
// Wspólny ekran obstawiania: mecze, pasek kuponu, edycja i lista kuponów.
// Zakładki „Obstaw” i „Liga” podają tylko, skąd brać dane i jak je zapisać.
class UserError extends Error { constructor(text, status = 0) { super(text); this.status = status; } }

// Kupon AI na dziś układa automat rano; wyniki dopisuje przeglądarka z results.json.
const Ai = (() => {
  let coupon = null;
  const loading = Promise.all([load("kupon"), load("results"), load("offers")])
    .then(([k, results, rules]) => { coupon = { day: k.day, ...Coupon.settle({ legs: k.legs, status: "open", stake: 1 }, results, Date.now(), rules) }; })
    .catch((e) => console.error(e));
  function card() {
    const title = el("h2", {}, "Kupon AI na dziś");
    if (!today()) return el("section", { class: "ai-coupon" }, title, el("p", { class: "muted" }, "Pojawi się po porannej aktualizacji, zwykle przed 8:00."));
    if (!coupon.legs.length) return el("section", { class: "ai-coupon" }, title, el("p", { class: "muted" }, "Dziś nie ma meczów, z których dałoby się ułożyć kupon."));
    return el("section", { class: "ai-coupon" }, title, couponCard(coupon, {
      title: `kurs ${num(Coupon.totalOdds(coupon.legs))}`, note: `Szansa trafienia wg modelu: ${pct(Coupon.chance(coupon.legs))}. To prognoza, nie pewniak.` }));
  }
  const today = () => (coupon?.day === localDay(new Date().toISOString()) ? coupon : null);
  return { loading, card, coupon: today };
})();

const couponLegs = (legs) => legs.map((l) => el("div", { class: "leg" }, el("div", { class: "match" }, `${l.home} – ${l.away}`, l.score ? ` ${l.score}` : ""),
  el("div", { class: "muted" }, time(l.kickoff, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }), l.status === "open" ? "" : ` · ${STATUS[l.status]}`, Coupon.modelOdds(l.sel) ? " · kurs modelu" : ""),
  el("div", { class: "pick" }, el("span", {}, pickLabel(l, l.sel)), el("b", {}, num(l.odds)))));

// Karta kuponu tylko do oglądania, z przyciskiem kopiującym typy na własny kupon.
function couponCard(c, { title, note, copy = true }) {
  const can = copy && c.status === "open" && c.legs.some((l) => new Date(l.kickoff) > new Date());
  return el("article", { class: "card" }, el("div", { class: "top" }, el("span", {}, title), status(c.status)), couponLegs(c.legs),
    note ? el("p", { class: "muted" }, note) : null,
    can ? el("div", { class: "actions" }, button("Kopiuj kupon", () => Nav.copy(c.legs), { class: "copy" })) : null);
}

function createBetting(o) {
  let data = null, slip = [], editing = null, tab = "mecze", league = "all", stakeText = "", message = "", open = false;
  let busy = false, next = null;
  const expanded = new Set(), lines = new Map(); // rozwinięte mecze i wybrane linie goli
  const started = (x) => new Date(x.kickoff) <= new Date();
  const find = (id) => data.matches.find((m) => m.id === id);

  function render(focus) {
    if (o.active && !o.active()) return; // wylogowanie w trakcie wczytywania
    if (!data) { o.root().replaceChildren(message ? notice(message) : empty("Wczytuję mecze…", "Pierwsze połączenie może potrwać kilka sekund."), message ? button("Spróbuj ponownie", () => start()) : ""); return; }
    o.root().replaceChildren(...[message && !(open && panelVisible()) ? el("div", { class: "float" }, notice(message)) : null, ...(tab === "mecze" ? matchesView() : mineView()), slipPanel()].filter(Boolean));
    if (focus) [...o.root().querySelectorAll("[data-key]")].find((n) => n.dataset.key === focus)?.focus({ preventScroll: focus !== "stake" });
  }

  // Wykonuje akcję i pokazuje błąd. W trakcie innej zmiana zakładki czeka, a drugie kliknięcie „Postaw” przepada.
  async function act(fn, focus, wait = false) {
    if (busy) { if (wait) next = [fn, focus]; return; }
    busy = true; message = ""; o.root().setAttribute("aria-busy", "true");
    try { await fn(); }
    catch (e) {
      if (!(e instanceof UserError)) console.error(e);
      message = e instanceof UserError ? e.message : "Coś poszło nie tak. Odśwież stronę.";
      if (o.onError?.(e)) { busy = false; next = null; reset(); return; }
    }
    busy = false; o.root().removeAttribute("aria-busy");
    render(focus);
    if (next) { const [f, x] = next; next = null; await act(f, x); }
  }
  const start = () => act(async () => { data = await o.load(); await Ai.loading; });

  // Przenosi cudze typy na własny kupon po aktualnych kursach. Rozpoczęte mecze odpadają.
  const fill = (legs) => act(async () => {
    data ??= await o.load();
    editing = null; tab = "mecze";
    slip = legs.flatMap((l) => { const m = find(l.id); return m?.picks[l.sel] && !started(m) ? [legOf(m, l.sel)] : []; });
    open = slip.length > 0;
    if (!slip.length) throw new UserError("Tych meczów nie można już obstawić.");
    if (slip.length < legs.length) message = "Pominięto typy, których nie można już obstawić.";
  }, "slip", true);
  // Wejście w „Mecze” albo „Moje kupony”.
  function show(k) {
    if (data && k === tab) { render(); return; }
    tab = k; message = "";
    render();
    if (!data) start(); else if (k === "moje") act(async () => { data = await o.load(); }, undefined, true);
  }
  function reset() { data = null; slip = []; editing = null; tab = "mecze"; message = ""; open = false; o.root().removeAttribute("aria-busy"); }

  // W edycji typ, który już był w kuponie, zachowuje swój kurs.
  function legOf(m, sel) {
    const kept = editing?.legs.find((l) => l.id === m.id && l.sel === sel);
    return kept ?? { id: m.id, league: m.league, home: m.home, away: m.away, date: m.date, kickoff: m.kickoff, sel, ...m.picks[sel], status: "open", score: null };
  }
  function pickButton(m, sel, best) {
    const leg = legOf(m, sel), on = slip.some((x) => x.id === m.id && x.sel === sel), key = `${m.id}|${sel}`;
    const b = button("", () => { slip = Coupon.toggle(slip, leg); message = ""; render(key); }, { class: best ? "bet best" : "bet", "aria-pressed": String(on), "data-key": key });
    b.append(el("span", {}, pickLabel(m, sel), el("small", {}, `szansa wg modelu ${pct(leg.prob)}${Coupon.modelOdds(sel) ? " · kurs modelu" : ""}`)), el("b", {}, num(leg.odds)));
    return b;
  }
  // Suwak linii goli. Zmiana podmienia tylko dwa przyciski, żeby nie przerywać przesuwania.
  function goalPicker(m) {
    const all = ["o05", "o15", "o", "o35", "o45", "o55"].map((s) => [s, s.replace("o", "u")]).filter((pair) => pair.some((s) => m.picks[s]));
    const chosen = slip.find((x) => x.id === m.id && Coupon.goalLine(x.sel) !== null)?.sel.replace("u", "o");
    let at = all.findIndex(([s]) => s === (lines.get(m.id) ?? chosen ?? "o"));
    if (at < 0) at = 0;
    const box = el("div", { class: "bets two" }), label = el("b", {}), id = "linia-" + m.id;
    const show = () => {
      label.textContent = num(Coupon.goalLine(all[at][0]), 1);
      box.replaceChildren(...all[at].filter((s) => m.picks[s]).map((s) => pickButton(m, s, false)));
    };
    const range = el("input", { type: "range", id, min: 0, max: all.length - 1, step: 1, "data-key": id });
    range.value = at;
    range.oninput = () => { at = Number(range.value); lines.set(m.id, all[at][0]); show(); range.setAttribute("aria-valuetext", label.textContent); };
    show();
    range.setAttribute("aria-valuetext", label.textContent);
    return el("div", { class: "group" }, el("label", { for: id, class: "pick" }, el("span", {}, "Liczba goli w meczu"), label), all.length > 1 ? range : null, box);
  }
  function group(m, title, sels, two) {
    const list = sels.filter((s) => m.picks[s]);
    return list.length ? el("div", { class: "group" }, el("div", { class: "muted" }, title), el("div", { class: two ? "bets two" : "bets" }, list.map((s) => pickButton(m, s, false)))) : null;
  }
  function match(m) {
    const more = el("details", expanded.has(m.id) ? { open: "" } : {}, el("summary", {}, "Inne typy"),
      group(m, "Wynik meczu", ["h", "d", "a"]), group(m, "Podwójna szansa", ["hd", "da", "ha"]), goalPicker(m), group(m, "Czy obie drużyny strzelą", ["by", "bn"], true));
    more.ontoggle = () => (more.open ? expanded.add(m.id) : expanded.delete(m.id));
    return el("article", { class: "card" }, el("div", { class: "match" }, `${m.home} – ${m.away}`),
      el("div", { class: "muted" }, `${m.league_name} · ${time(m.kickoff, { hour: "2-digit", minute: "2-digit" })}`),
      el("div", { class: "muted hint" }, "Najlepiej dopasowany typ"), pickButton(m, m.best, true), more);
  }
  function matchesView() {
    const all = data.matches.filter((m) => !started(m));
    if (!all.length) return [Ai.card(), empty("Brak meczów do obstawienia", "Nowe mecze pojawią się po porannej aktualizacji.")];
    const leagues = [...new Map(all.map((m) => [m.league, m.league_name]))];
    if (!leagues.some(([k]) => k === league)) league = "all";
    const list = all.filter((m) => league === "all" || m.league === league);
    return [
      Ai.card(),
      el("div", { class: "filters" }, [["all", "Wszystkie"], ...leagues].map(([k, n]) => button(n, () => { league = k; render("lg-" + k); }, { "aria-pressed": String(league === k), "data-key": "lg-" + k }))),
      ...[...new Set(list.map((m) => localDay(m.kickoff)))].flatMap((d) => [el("h2", {}, day(d)), el("div", { class: "cards" }, list.filter((m) => localDay(m.kickoff) === d).map(match))]),
      el("p", { class: "muted" }, data.note)];
  }

  // Kurs mógł się zmienić, a mecz zacząć, odkąd strona jest otwarta.
  function refreshSlip() {
    slip = slip.flatMap((l) => {
      if (editing?.legs.some((x) => x.id === l.id && x.sel === l.sel)) return [l];
      const m = find(l.id);
      return m?.picks[l.sel] && !started(m) ? [legOf(m, l.sel)] : [];
    });
  }
  function submit() {
    let stake = 1;
    if (o.stake) {
      stake = Coupon.parseStake(stakeText);
      if (stake === null) { message = "Wpisz stawkę, np. 20 albo 12,50."; open = true; render("stake"); return; }
    }
    act(async () => {
      try { await (editing ? o.change(editing, slip, stake) : o.place(slip, stake)); }
      catch (e) { if (e instanceof UserError && e.status === 409) { data = await o.load(); refreshSlip(); } throw e; }
      const text = editing ? "Zmiany zapisane." : "Kupon postawiony.";
      endSlip(); tab = "moje"; data = await o.load(); message = text;
      Nav.go("kupony");
    });
  }
  function endSlip() { slip = []; editing = null; stakeText = ""; open = false; }
  function startEdit(c) {
    editing = c; slip = [...c.legs]; stakeText = o.stake ? String(c.stake).replace(".", ",") : ""; open = true; tab = "mecze"; message = "";
    render("slip"); Nav.go("mecze");
  }

  const panelVisible = () => slip.length > 0 || editing;
  function slipPanel() {
    if (!panelVisible()) return null;
    const win = el("b", { id: "win" }), head = `${editing ? "Edytujesz kupon" : "Kupon"} (${slip.length}) · kurs ${num(Coupon.totalOdds(slip))} ${open ? "▾" : "▴"}`;
    const refresh = () => { const s = o.stake ? Coupon.parseStake(stakeText) : 1; win.textContent = s === null || !slip.length ? "–" : o.win(s, slip, data); };
    let input = null;
    if (o.stake) {
      input = el("input", { id: "stake", "data-key": "stake", inputmode: "decimal", autocomplete: "off", placeholder: "wpisz kwotę", maxlength: "12" });
      input.value = stakeText; input.oninput = () => { stakeText = input.value; refresh(); };
    }
    const form = el("form", {}, input ? el("label", { for: "stake" }, "Wirtualna stawka (zł)") : el("div", { class: "pick" }, el("span", {}, "Stawka"), el("b", {}, "1 pkt")), input,
      el("div", { class: "pick" }, el("span", {}, o.stake ? "Możliwa wygrana" : "Gdy trafisz"), win),
      o.loss ? el("div", { class: "pick" }, el("span", {}, "Gdy przegrasz"), el("b", {}, o.loss)) : null,
      el("p", { class: "muted" }, slip.length ? `Szansa całego kuponu wg modelu: ${pct(Coupon.chance(slip))}. ${Coupon.editable({ status: "open", legs: slip }) ? `Edycja do ${lockTime(slip)}.` : "Pierwszy mecz jest za mniej niż 10 minut, więc nie zmienisz już tego kuponu."}` : "Dodaj typ albo porzuć zmiany."),
      el("button", { class: "primary", disabled: slip.length ? null : "" }, editing ? "Zapisz zmiany" : "Postaw"),
      editing ? button("Porzuć zmiany", () => { endSlip(); tab = "moje"; message = ""; Nav.go("kupony"); }) : null);
    form.onsubmit = (e) => { e.preventDefault(); submit(); };
    refresh();
    return el("aside", { class: "slip", "aria-label": "Twój kupon" },
      button(head, () => { open = !open; render("slip"); }, { class: "slip-head", "aria-expanded": String(open), "data-key": "slip" }),
      open ? el("div", { class: "slip-body" }, slip.map((l) => el("div", { class: "leg pick" },
        el("span", {}, el("strong", {}, pickLabel(l, l.sel)), el("div", { class: "muted" }, `${l.home} – ${l.away}`)),
        el("span", { class: "right" }, el("b", {}, num(l.odds)), button("Usuń", () => { slip = Coupon.toggle(slip, l); message = ""; render("slip"); }, { "aria-label": `Usuń ${l.home} – ${l.away}` })))),
        message ? notice(message) : null, form) : null);
  }
  const lockTime = (legs) => {
    const t = new Date(Coupon.locksAt(legs)).toISOString();
    return time(t, { ...(localDay(t) !== localDay(new Date().toISOString()) && { day: "numeric", month: "short" }), hour: "2-digit", minute: "2-digit" });
  };

  function card(c) {
    const can = Coupon.editable(c);
    const cancel = can ? button("Anuluj kupon", (e) => {
      if (e.target.dataset.sure) act(async () => { await o.cancel(c); data = await o.load(); message = "Kupon anulowany."; });
      else { e.target.dataset.sure = "1"; e.target.textContent = "Na pewno anulować?"; }
    }) : null;
    return el("article", { class: "card" },
      el("div", { class: "top" }, el("span", {}, o.stakeText(c), el("span", { class: "muted" }, ` · kurs ${num(Coupon.totalOdds(c.legs))}`)), status(c.status)),
      couponLegs(c.legs),
      el("p", {}, o.outcome(c, data)),
      c.status === "open" ? el("p", { class: "muted" }, can ? `Edycja do ${lockTime(c.legs)}` : "Edycja zamknięta") : null,
      can ? el("div", { class: "filters actions" }, button("Edytuj", () => startEdit(c)), cancel) : null);
  }
  function mineView() {
    if (!data.coupons.length) return [empty("Nie masz jeszcze kuponów", "Wybierz typy w zakładce Mecze i kliknij Postaw.")];
    return [...(o.summary?.(data.coupons) ?? []), el("div", { class: "cards" }, data.coupons.map(card)), el("p", { class: "muted" }, o.foot)];
  }
  return { show, reset, fill };
}
