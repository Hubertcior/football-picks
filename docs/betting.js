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
      title: total(), note: `Szansa trafienia wg modelu: ${pct(Coupon.chance(coupon.legs))}. To prognoza, nie pewniak.` }));
  }
  const total = () => `kurs ${num(Coupon.totalOdds(coupon.legs))}`;
  // Nad listą meczów: jeden wiersz, który można rozwinąć.
  function mini(open, onToggle) {
    if (!today()?.legs.length) return null;
    const box = el("details", { class: "card mini", ...(open && { open: "" }) }, el("summary", {}, "Kupon AI na dziś", el("span", { class: "muted" }, " · " + total())), card());
    box.ontoggle = () => onToggle(box.open);
    return box;
  }
  const today = () => (coupon?.day === localDay(new Date().toISOString()) ? coupon : null);
  return { loading, card, mini, coupon: today };
})();

// Przy kartkach, rożnych i faulach pokazujemy też, ile ich było. Te dane przychodzą kilka dni po meczu.
const statNote = (l) => (Coupon.statLine(l.sel) === null || !l.score ? "" : l.stats ? ` · ${STAT_NAMES[l.sel[0]].toLowerCase()}: ${l.stats[l.sel[0]]}` : l.status === "open" ? " · czeka na statystyki" : "");
const couponLegs = (legs) => legs.map((l) => el("div", { class: "leg" }, el("div", { class: "match" }, `${l.home} – ${l.away}`, l.score ? ` ${l.score}` : ""),
  el("div", { class: "muted" }, time(l.kickoff, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }), l.status === "open" ? "" : ` · ${STATUS[l.status]}`, statNote(l), Coupon.modelOdds(l.sel) ? " · kurs modelu" : ""),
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
  let busy = false, next = null, aiOpen = false, shown = null; // shown: „open” albo „done” w Moich kuponach
  const expanded = new Set(), lines = new Map(), sections = new Map(); // rozwinięte mecze, ustawione linie i wybrane działy typów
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
  function pickButton(m, sel, kind = "") {
    const leg = legOf(m, sel), on = slip.some((x) => x.id === m.id && x.sel === sel), key = `${kind}${m.id}|${sel}`;
    const b = button("", () => { slip = Coupon.toggle(slip, leg); message = ""; render(key); }, { class: ("bet " + kind).trim(), "aria-pressed": String(on), "data-key": key });
    const chance = `${num(100 * leg.prob, 0)}% szans`;
    if (kind === "main") { // wynik meczu: trzy przyciski obok siebie
      b.setAttribute("aria-label", `${pickLabel(m, sel)}, kurs ${num(leg.odds)}, ${chance}`);
      b.append(el("span", {}, { h: m.home, d: "Remis", a: m.away }[sel]), el("b", {}, num(leg.odds)), el("small", {}, chance));
    } else b.append(el("span", {}, kind === "best" ? el("small", {}, "Podpowiedź AI") : null, pickLabel(m, sel), el("small", {}, chance)), el("b", {}, num(leg.odds)));
    return b;
  }
  // Suwak z linią: gole, a z literą kind kartki, rożne albo faule. Zmiana podmienia tylko dwa przyciski, żeby nie przerywać przesuwania.
  function linePicker(m, title, kind = "") {
    const lineOf = kind ? Coupon.statLine : Coupon.goalLine, key = m.id + "|" + kind;
    const over = [...new Set(Object.keys(m.picks).filter((s) => lineOf(s) !== null && s.startsWith(kind)).map((s) => s.replace("u", "o")))].sort((a, b) => lineOf(a) - lineOf(b));
    if (!over.length) return null;
    const all = over.map((s) => [s, s.replace("o", "u")]);
    const chosen = slip.find((x) => x.id === m.id && lineOf(x.sel) !== null && x.sel.startsWith(kind))?.sel.replace("u", "o");
    const even = over.reduce((a, b) => (Math.abs((m.picks[b]?.prob ?? 1) - .5) < Math.abs((m.picks[a]?.prob ?? 1) - .5) ? b : a)); // najbardziej wyrównana
    let at = over.indexOf(lines.get(key) ?? chosen ?? (kind ? even : "o"));
    if (at < 0) at = over.indexOf(even);
    const box = el("div", { class: "bets two" }), label = el("b", {}), id = "linia-" + key;
    const show = () => {
      label.textContent = num(lineOf(all[at][0]), 1);
      box.replaceChildren(...all[at].filter((s) => m.picks[s]).map((s) => pickButton(m, s)));
    };
    const range = el("input", { type: "range", id, min: 0, max: all.length - 1, step: 1, "data-key": id });
    range.value = at;
    range.oninput = () => { at = Number(range.value); lines.set(key, all[at][0]); show(); range.setAttribute("aria-valuetext", label.textContent); };
    show();
    range.setAttribute("aria-valuetext", label.textContent);
    return el("div", { class: "group" }, el("label", { for: id, class: "pick" }, el("span", {}, title), label), all.length > 1 ? range : null, box);
  }
  function group(m, title, sels, two) {
    const list = sels.filter((s) => m.picks[s]);
    return list.length ? el("div", { class: "group" }, el("div", { class: "muted" }, title), el("div", { class: two ? "bets two" : "bets" }, list.map((s) => pickButton(m, s)))) : null;
  }
  // Działy dodatkowych typów. Widać jeden naraz, żeby karta meczu była krótka.
  const SECTIONS = [["gole", "Gole", (m) => [linePicker(m, "Liczba goli w meczu"), group(m, "Czy obie drużyny strzelą", ["by", "bn"], true)]],
    ["szansa", "Podwójna szansa", (m) => [group(m, "Wystarczy jeden z dwóch wyników", ["hd", "da", "ha"])]],
    ...Coupon.STATS.map((k) => [k, STAT_NAMES[k], (m) => [linePicker(m, `${STAT_NAMES[k]} w meczu, obie drużyny razem`, k)]])];
  const sectionOf = (sel) => (Coupon.statLine(sel) !== null ? sel[0] : Coupon.goalLine(sel) !== null || sel[0] === "b" ? "gole" : "szansa");
  function match(m) {
    const mine = slip.find((x) => x.id === m.id), extra = mine && !["h", "d", "a"].includes(mine.sel);
    const ready = SECTIONS.map(([k, name, view]) => [k, name, view(m).filter(Boolean)]).filter(([, , view]) => view.length);
    const wanted = sections.get(m.id) ?? (extra ? sectionOf(mine.sel) : "gole"), [current, , view] = ready.find(([k]) => k === wanted) ?? ready[0] ?? [];
    const more = !ready.length ? null : el("details", expanded.has(m.id) ? { open: "" } : {},
      el("summary", {}, "Więcej typów", extra ? el("span", { class: "chosen" }, ` · wybrano: ${pickLabel(m, mine.sel)}`) : null),
      el("div", { class: "filters chips" }, ready.map(([k, name]) => button(name, () => { sections.set(m.id, k); render(`dz-${m.id}|${k}`); }, { "aria-pressed": String(k === current), "data-key": `dz-${m.id}|${k}` }))),
      view, current === "szansa" ? null : el("p", { class: "muted" }, "Te kursy liczy nasz model, nie bukmacher" + (current === "gole" ? " (oprócz linii 2,5)." : ". Wynik znamy dopiero po kilku dniach.")));
    if (more) more.ontoggle = () => (more.open ? expanded.add(m.id) : expanded.delete(m.id));
    return el("article", { class: mine ? "card picked" : "card" },
      el("div", { class: "muted" }, `${time(m.kickoff, { hour: "2-digit", minute: "2-digit" })} · ${m.league_name}`), el("div", { class: "match" }, `${m.home} – ${m.away}`),
      el("div", { class: "bets three" }, ["h", "d", "a"].filter((s) => m.picks[s]).map((s) => pickButton(m, s, "main"))), pickButton(m, m.best, "best"), more);
  }
  const dayName = (d) => { // „Dziś, 26 grudnia”
    const at = (n) => localDay(new Date(Date.now() + n * 864e5).toISOString()), date = new Date(d + "T12:00:00Z");
    const word = d === at(0) ? "dziś" : d === at(1) ? "jutro" : date.toLocaleDateString("pl-PL", { weekday: "long" });
    return `${word[0].toUpperCase()}${word.slice(1)}, ${date.toLocaleDateString("pl-PL", { day: "numeric", month: "long" })}`;
  };
  const help = () => (data.coupons.length || slip.length ? null : el("div", { class: "card help" }, el("strong", {}, "Jak postawić pierwszy kupon"),
    el("ol", {}, ["Kliknij kurs przy meczu. Możesz połączyć kilka meczów.", "Otwórz pasek „Kupon”, który pojawi się na dole.", "Kliknij „Postaw”. Do 10 minut przed pierwszym meczem możesz wszystko zmienić."].map((t) => el("li", {}, t)))));
  function matchesView() {
    const all = data.matches.filter((m) => !started(m));
    if (!all.length) return [empty("Brak meczów do obstawienia", "Nowe mecze pojawią się po porannej aktualizacji.")];
    const leagues = [...new Map(all.map((m) => [m.league, m.league_name]))];
    if (!leagues.some(([k]) => k === league)) league = "all";
    const list = all.filter((m) => league === "all" || m.league === league);
    return [
      help(), Ai.mini(aiOpen, (open) => { aiOpen = open; }),
      el("div", { class: "filters chips" }, [["all", "Wszystkie"], ...leagues].map(([k, n]) => button(n, () => { league = k; render("lg-" + k); }, { "aria-pressed": String(league === k), "data-key": "lg-" + k }))),
      ...[...new Set(list.map((m) => localDay(m.kickoff)))].flatMap((d) => [el("h2", {}, dayName(d)), el("div", { class: "cards" }, list.filter((m) => localDay(m.kickoff) === d).map(match))]),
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
      endSlip(); shown = "open"; tab = "moje"; data = await o.load(); message = text;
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
      el("p", { class: "outcome" }, o.outcome(c, data)),
      c.status === "open" ? el("p", { class: "muted" }, can ? `Edycja do ${lockTime(c.legs)}` : "Edycja zamknięta") : null,
      can ? el("div", { class: "filters actions" }, button("Edytuj", () => startEdit(c)), cancel) : null);
  }
  function mineView() {
    const tools = o.tools?.((fn) => act(async () => { const text = await fn(); data = await o.load(); message = text ?? ""; }), data.coupons.length) ?? null;
    if (!data.coupons.length) return [empty("Nie masz jeszcze kuponów", "Wybierz typy w zakładce Mecze i kliknij Postaw."), tools];
    const open = data.coupons.filter((c) => c.status === "open"), done = data.coupons.filter((c) => c.status !== "open");
    const view = shown ?? (open.length ? "open" : "done"), list = view === "open" ? open : done;
    return [...(o.summary?.(data.coupons) ?? []),
      el("div", { class: "filters" }, [["open", `W grze (${open.length})`], ["done", `Rozliczone (${done.length})`]].map(([k, n]) => button(n, () => { shown = k; render("mk-" + k); }, { "aria-pressed": String(k === view), "data-key": "mk-" + k }))),
      list.length ? el("div", { class: "cards" }, list.map(card)) : empty(view === "open" ? "Nic teraz nie gra" : "Jeszcze nic nie rozliczono", view === "open" ? "Wybierz typy w zakładce Mecze." : "Wyniki pojawiają się po północy."),
      el("p", { class: "muted" }, o.foot), tools];
  }
  return { show, reset, fill };
}
