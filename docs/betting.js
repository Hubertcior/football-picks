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
  // Obok najbliższego meczu: skrót do kuponu AI.
  function tile() {
    if (!today()?.legs.length) return null;
    const can = coupon.status === "open" && coupon.legs.some((l) => new Date(l.kickoff) > new Date());
    return el("div", { class: "quick" }, el("a", { href: "#ai" }, "Kupon AI na dziś"), el("b", { class: "big" }, num(Coupon.totalOdds(coupon.legs))),
      el("span", { class: "muted" }, `łączny kurs, ${num(100 * Coupon.chance(coupon.legs), 0)}% szans`), can ? button("Kopiuj kupon", () => Nav.copy(coupon.legs)) : status(coupon.status));
  }
  const today = () => (coupon?.day === localDay(new Date().toISOString()) ? coupon : null);
  return { loading, card, tile, coupon: today };
})();

// Przy kartkach, rożnych i faulach pokazujemy też, ile ich było. Te dane przychodzą kilka dni po meczu.
const statNote = (l) => (Coupon.statLine(l.sel) === null || !l.score ? "" : l.stats ? `, ${STAT_NAMES[l.sel[0]].toLowerCase()}: ${l.stats[l.sel[0]]}` : l.status === "open" ? ", czeka na statystyki" : "");
const groupOdds = (legs) => legs.reduce((x, l) => x * l.odds, 1); // kurs łączny typów z jednego meczu
const MARK = { won: ["✓", "trafiony"], lost: ["✕", "nietrafiony"], void: ["↺", "zwrot"] };
// Etykieta meczu na kuponie: widać, co już weszło, zanim rozliczy się cały kupon.
function legState(group) {
  const [l] = group, is = (s) => group.some((x) => x.status === s), age = Date.now() - Date.parse(l.kickoff);
  const s = is("lost") ? "lost" : is("open") ? "open" : is("won") ? "won" : "void";
  if (s !== "open") return el("span", { class: "status " + s }, el("span", { "aria-hidden": "true" }, MARK[s][0] + " "), MARK[s][1]);
  return l.score || age < 0 ? null : el("span", { class: "status" }, age < PLAYING ? "trwa" : "czeka na wynik");
}
const PLAYING = 110 * 60e3; // tak samo jak MATCH_MINUTES w picks/config.py
const legFoot = (group, ...notes) => el("div", { class: "leg-foot" }, el("span", { class: "muted" }, time(group[0].kickoff, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }), ...notes), legState(group));
// Na kuponie w grze: ile typów już weszło.
function progress(c) {
  const won = c.legs.filter((l) => l.status === "won").length;
  return c.status === "open" && c.legs.some((l) => l.status !== "open") ? el("p", { class: "progress" }, `Trafione typy: ${won} z ${c.legs.filter((l) => l.status !== "void").length}`) : null;
}
// Kilka typów z jednego meczu: lista z jednym kursem.
const comboLeg = ([l, ...more]) => el("div", { class: "leg combo" }, Kits.duo(l.home, l.away), el("div", { class: "leg-text" },
  el("div", { class: "pick" }, el("ul", { class: "combo-picks" }, [l, ...more].map((x) => el("li", { class: x.status }, el("strong", {}, pickLabel(x, x.sel)),
    MARK[x.status] ? el("span", { class: "mark" }, el("span", { "aria-hidden": "true" }, " " + MARK[x.status][0]), el("span", { class: "hidden" }, ` (${MARK[x.status][1]})`)) : null, statNote(x) ? el("small", { class: "muted" }, statNote(x).slice(2)) : null))), el("b", {}, num(groupOdds([l, ...more])))),
  el("div", {}, `${l.home} – ${l.away}`, l.score ? el("b", {}, ` ${l.score}`) : ""),
  legFoot([l, ...more], ", kurs łączny")));
const couponLegs = (legs) => Coupon.byMatch(legs).map((group) => (group.length > 1 ? comboLeg(group) : singleLeg(group[0])));
const singleLeg = (l) => el("div", { class: "leg" }, Kits.duo(l.home, l.away), el("div", { class: "leg-text" },
  el("div", { class: "pick" }, el("strong", {}, pickLabel(l, l.sel)), el("b", {}, num(l.odds))),
  el("div", {}, `${l.home} – ${l.away}`, l.score ? el("b", {}, ` ${l.score}`) : ""),
  legFoot([l], statNote(l), Coupon.modelOdds(l.sel) ? ", kurs modelu" : "")));

// Karta kuponu tylko do oglądania, z przyciskiem kopiującym typy na własny kupon.
function couponCard(c, { title, note, copy = true, react = null }) {
  const can = copy && c.status === "open" && c.legs.some((l) => new Date(l.kickoff) > new Date());
  return el("article", { class: "card bill " + c.status }, el("div", { class: "top" }, el("span", {}, title), status(c.status)), couponLegs(c.legs), progress(c),
    note ? el("p", { class: "muted" }, note) : null,
    can ? el("div", { class: "actions" }, button("Kopiuj kupon", () => Nav.copy(c.legs), { class: "copy" })) : null, Reactions.bar(c, react));
}

function createBetting(o) {
  let data = null, slip = [], editing = null, tab = "mecze", league = "all", stakeText = "", message = "", open = false;
  let busy = false, next = null, shown = null, rise = false, lastOdds = 1, entered = false; // shown: „open” albo „done” w Moich kuponach
  let matchId = null, back = null; // otwarta strona meczu i miejsce na liście, do którego wracamy
  const started = (x) => new Date(x.kickoff) <= new Date();
  const find = (id) => data.matches.find((m) => m.id === id);

  // Na szerokim ekranie kupon ma własną kolumnę, na telefonie wysuwa się z dołu.
  const wide = matchMedia("(min-width: 1000px)");
  wide.addEventListener("change", () => { if (data) render(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && open && !wide.matches && tab === "mecze" && o.root().offsetParent && !document.querySelector("dialog[open]")) { open = false; render("slip"); } });

  function render(focus) {
    if (o.active && !o.active()) return; // wylogowanie w trakcie wczytywania
    if (!data) { o.root().replaceChildren(message ? notice(message) : skeleton(), message ? button("Spróbuj ponownie", () => start()) : ""); return; }
    const inSlip = tab === "mecze" && panelVisible() && (open || wide.matches);
    const main = el("div", { class: "play-main", inert: inSlip && !wide.matches ? "" : null }, message && !inSlip ? el("div", { class: "float" }, notice(message)) : null, tab !== "mecze" ? mineView() : matchId ? matchView() : matchesView());
    o.root().replaceChildren(el("div", { class: tab === "mecze" ? "play" : "play mine" }, main, tab === "mecze" ? slipPanel() : null));
    rise = false;
    if (focus) keyed(focus)?.focus({ preventScroll: focus !== "stake" });
  }
  const keyed = (key) => [...o.root().querySelectorAll("[data-key]")].find((n) => n.dataset.key === key);
  const skeleton = () => el("div", { class: "skeleton", role: "status" }, el("span", {}, "Wczytuję mecze. Pierwsze połączenie może potrwać kilka sekund."), el("i"), el("i"), el("i"));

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
  const start = () => act(async () => { data = await o.load(); await Ai.loading; }).then(recap);

  // Co rozliczyło się od ostatniej wizyty. Przy pierwszym wejściu tylko zapamiętujemy stan.
  function recap() {
    if (!data) return;
    const key = "football-picks:widziane:" + o.name, done = data.coupons.filter((c) => c.status === "won" || c.status === "lost");
    let seen = null;
    try { seen = JSON.parse(localStorage.getItem(key)); localStorage.setItem(key, JSON.stringify(done.map((c) => c.id))); } catch (e) { console.error(e); }
    const fresh = Array.isArray(seen) ? done.filter((c) => !seen.includes(c.id)) : [];
    if (!fresh.length) return;
    const wins = fresh.filter((c) => c.status === "won").sort((a, b) => o.profit(b) - o.profit(a)), sum = o.money(fresh.reduce((s, c) => s + o.profit(c), 0));
    const onList = () => { shown = "done"; Nav.go("kupony"); };
    if (!wins.length) { message = `Rozliczone od ostatniej wizyty: ${fresh.length}, wynik ${sum}.`; render(); return; }
    Fx.won({ coupon: wins[0], title: wins.length > 1 ? `Trafione kupony: ${wins.length}` : "Kupon trafiony", value: o.money(o.profit(wins[0])), onList,
      note: fresh.length > 1 ? `Od ostatniej wizyty trafione ${wins.length} z ${fresh.length}, razem ${sum}.` : "Rozliczony od ostatniej wizyty." });
  }

  // Przenosi cudze typy na własny kupon po aktualnych kursach. Rozpoczęte mecze odpadają.
  const fill = (legs) => act(async () => {
    data ??= await o.load();
    editing = null; tab = "mecze"; matchId = null;
    slip = rebuild(legs);
    open = slip.length > 0;
    if (!slip.length) throw new UserError("Tych meczów nie można już obstawić.");
    if (slip.length < legs.length) message = "Pominięto typy, których nie można już obstawić.";
  }, "slip", true);
  // Wejście w „Mecze”, stronę jednego meczu albo „Moje kupony”.
  function show(k, id = null) {
    const left = k === "mecze" && !id && matchId && back, same = data && k === tab && id === matchId;
    tab = k; matchId = id;
    if (same) { render(); return; }
    message = "";
    render(id ? "wroc" : left ? left.key : undefined);
    if (left) { scrollTo(0, left.y); back = null; } // powrót w to samo miejsce listy
    if (!data) start(); else if (k === "moje") act(async () => { data = await o.load(); }, undefined, true);
  }
  function reset() { data = null; slip = []; editing = null; tab = "mecze"; matchId = back = null; message = ""; open = false; o.root().removeAttribute("aria-busy"); }

  const selsOf = (legs, id) => legs.filter((l) => l.id === id).map((l) => l.sel);
  // Typy z jednego meczu z kursem łącznym albo { error }. W edycji mecz z niezmienionym zestawem typów zachowuje swój kurs.
  function legsOf(m, sels) {
    const kept = editing?.legs.filter((l) => l.id === m.id) ?? [];
    if (kept.length && kept.length === sels.length && kept.every((l) => sels.includes(l.sel))) return kept;
    const shares = Coupon.share(m, sels);
    return shares.error ? shares : shares.map((x) => ({ id: m.id, league: m.league, home: m.home, away: m.away, date: m.date, kickoff: m.kickoff, source: m.picks[x.sel].source, ...x, status: "open", score: null }));
  }
  // Te same typy po aktualnych kursach; odpadają rozpoczęte mecze i typy, których nie ma już w ofercie.
  const rebuild = (legs) => Coupon.byMatch(legs).flatMap((group) => {
    const m = find(group[0].id), sels = m && !started(m) ? group.map((l) => l.sel).filter((s) => m.picks[s]) : [], now = sels.length ? legsOf(m, sels) : [];
    return now.error ? [] : now;
  });
  // Podmienia na kuponie typy z jednego meczu, bez zmiany kolejności meczów. Zwraca false, gdy typy się wykluczają.
  function setMatch(id, sels) {
    const m = find(id), now = m && sels.length ? legsOf(m, sels) : [];
    if (now.error) { message = now.error; return false; }
    const at = slip.findIndex((l) => l.id === id), rest = slip.filter((l) => l.id !== id);
    message = "";
    slip = at < 0 ? [...rest, ...now] : [...rest.slice(0, at), ...now, ...rest.slice(at)];
    return true;
  }
  function pickButton(m, sel, kind = "") {
    const mine = selsOf(slip, m.id), on = mine.includes(sel), key = `${kind}${m.id}|${sel}`;
    const kept = editing?.legs.filter((l) => l.id === m.id) ?? [], leg = kept.length === 1 && kept[0].sel === sel ? kept[0] : m.picks[sel];
    const b = button("", () => {
      const added = setMatch(m.id, Coupon.toggle(mine, sel)) && !on;
      render(key);
      if (added) Fx.fly(keyed(key), o.root().querySelector(".slip"), num(leg.odds));
    }, { class: ("bet " + kind + (sel === m.best && kind ? " tip" : "")).trim(), "aria-pressed": String(on), "data-key": key });
    const chance = `${num(100 * leg.prob, 0)}% szans`;
    if (kind === "res") { // wynik meczu: trzy przyciski pod koszulkami
      b.setAttribute("aria-label", `${pickLabel(m, sel)}, kurs ${num(leg.odds)}, ${chance}${sel === m.best ? ", typ AI" : ""}`);
      b.append(el("span", {}, sel === "d" ? "Remis" : "Wygrana"), el("b", {}, num(leg.odds)), el("small", {}, sel === m.best ? `Typ AI, ${num(100 * leg.prob, 0)}%` : chance));
    } else if (kind === "line") { // dział, linia i strona stoją w tabelce, więc na przycisku wystarczy kurs
      b.setAttribute("aria-label", `${pickLabel(m, sel)}, kurs ${num(leg.odds)}, ${chance}`);
      b.append(el("b", {}, num(leg.odds)), el("small", {}, `${num(100 * leg.prob, 0)}%`));
    } else b.append(el("span", {}, pickLabel(m, sel), el("small", {}, kind === "best" ? `Typ AI, ${chance}` : chance)), el("b", {}, num(leg.odds)));
    return b;
  }
  // Tabelka: linia, kurs powyżej, kurs poniżej. Gole, a z literą kind kartki, rożne albo faule.
  function lineGroup(m, kind = "") {
    const lineOf = kind ? Coupon.statLine : Coupon.goalLine;
    const over = [...new Set(Object.keys(m.picks).filter((s) => lineOf(s) !== null && s.startsWith(kind)).map((s) => s.replace("u", "o")))].sort((a, b) => lineOf(a) - lineOf(b));
    const cell = (s) => (m.picks[s] ? pickButton(m, s, "line") : el("span", { class: "none" }, "–"));
    return over.length ? el("div", { class: "bets lines" }, ["Linia", "Powyżej", "Poniżej"].map((x) => el("span", { class: "muted" }, x)),
      over.flatMap((s) => [el("b", {}, num(lineOf(s), 1)), cell(s), cell(s.replace("o", "u"))])) : null;
  }
  function group(m, sels, two) {
    const list = sels.filter((s) => m.picks[s]);
    return list.length ? el("div", { class: two ? "bets two" : "bets" }, list.map((s) => pickButton(m, s))) : null;
  }
  // Działy na stronie meczu: klucz, nazwa, przyciski, dopisek.
  const LATER = "Obie drużyny razem, procent to szansa wg modelu. Kursy też liczy nasz model, a wynik znamy dopiero po kilku dniach.";
  const SECTIONS = [["gole", "Gole", (m) => lineGroup(m), "Procent to szansa wg modelu. Kurs na linię 2,5 pochodzi z rynku, pozostałe liczy nasz model."],
    ["obie", "Obie drużyny strzelą", (m) => group(m, ["by", "bn"], true), "Kursy liczy nasz model, nie bukmacher."],
    ["szansa", "Podwójna szansa", (m) => group(m, ["hd", "da", "ha"]), "Wystarczy jeden z dwóch wyników."],
    ...Coupon.STATS.map((k) => [k, STAT_NAMES[k], (m) => lineGroup(m, k), LATER])];
  const matchLink = (m) => "#mecz/" + encodeURIComponent(m.id);
  function match(m, kind = "") { // kind: "hero" to najbliższy mecz na liście, "page" to góra strony meczu
    const mine = selsOf(slip, m.id), extra = mine.filter((s) => !["h", "d", "a"].includes(s)), duel = o.extra?.(m);
    // Pusty link rozciągnięty na całą kartę: klik w kafelek otwiera stronę meczu, a z klawiatury i czytnika też da się tam wejść.
    const link = kind === "page" ? null : el("a", { class: "open-match", href: matchLink(m), "data-key": "mecz-" + m.id, "aria-label": `Wszystkie typy: ${m.home} – ${m.away}` });
    if (link) link.onclick = () => { back = { y: scrollY, key: "mecz-" + m.id }; };
    const [home, away] = Kits.pair(m.home, m.away), at = time(m.kickoff, { hour: "2-digit", minute: "2-digit" });
    const side = (kit, name) => el("div", { class: "side" }, Kits.shirt(kit), el("strong", {}, name));
    const teams = el("div", { class: "teams" }, side(home, m.home), el("div", { class: "when" }, el("b", {}, at), el("span", {}, kind ? el("span", { "data-until": m.kickoff }, Fx.until(m.kickoff)) : m.league_name)), side(away, m.away));
    if (kind) teams.setAttribute("style", `--home:${home[0]};--away:${away[0]}`);
    const date = dayName(localDay(m.kickoff)), title = kind === "page" ? [m.league_name, date] : ["Najbliższy mecz", `${date}, ${m.league_name}`];
    return el("article", { class: ["card match-card", kind && "hero", kind === "hero" && !entered && "enter", mine.length && "picked"].filter(Boolean).join(" "), "aria-label": `${m.home} – ${m.away}` },
      kind ? el("h2", {}, title[0], el("span", {}, title[1])) : null, teams,
      el("div", { class: "bets three" }, ["h", "d", "a"].filter((s) => m.picks[s]).map((s) => pickButton(m, s, "res"))),
      ["h", "d", "a"].includes(m.best) ? null : pickButton(m, m.best, "best"),
      extra.length && kind !== "page" ? el("p", { class: "chosen" }, `Wybrano: ${extra.map((s) => pickLabel(m, s)).join(", ")}`) : null,
      duel ? el("div", { class: "card-foot" }, duel) : null, link);
  }
  // Osobna strona meczu ze wszystkimi typami.
  function matchView() {
    const m = find(matchId), home = el("a", { class: "pill back", href: "#mecze", "data-key": "wroc" }, "‹ Wszystkie mecze");
    if (!m || started(m)) return [home, empty("Tego meczu nie można już obstawić", "Już się zaczął albo nie ma go w ofercie.")];
    const ready = SECTIONS.map(([k, name, view, note]) => [k, name, view(m), note]).filter(([, , view]) => view);
    const cards = ready.map(([k, name, view, note]) => el("section", { class: "card picks", "data-dzial": k }, el("h2", {}, name), view, el("p", { class: "muted" }, note)));
    const jump = ready.map(([, name], i) => button(name, () => cards[i].scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" })));
    return [home, match(m, "page"), ready.length > 1 ? el("div", { class: "filters chips", role: "group", "aria-label": "Przejdź do działu" }, jump) : null, el("div", { class: "picks-list" }, cards)];
  }
  const dayName = (d) => { // „Dziś, 26 grudnia”
    const at = (n) => localDay(new Date(Date.now() + n * 864e5).toISOString()), date = new Date(d + "T12:00:00Z");
    const word = d === at(0) ? "dziś" : d === at(1) ? "jutro" : date.toLocaleDateString("pl-PL", { weekday: "long" });
    return `${word[0].toUpperCase()}${word.slice(1)}, ${date.toLocaleDateString("pl-PL", { day: "numeric", month: "long" })}`;
  };
  function matchesView() {
    const all = data.matches.filter((m) => !started(m)), quick = [Ai.tile(), o.home?.(data)].filter(Boolean), tiles = quick.length ? el("div", { class: "quicks" }, quick) : null;
    if (!all.length) return [empty("Brak meczów do obstawienia", "Nowe mecze pojawią się po porannej aktualizacji."), tiles];
    const first = match(all[0], "hero"), rest = all.slice(1), leagues = [...new Map(rest.map((m) => [m.league, m.league_name]))];
    entered = true;
    if (!leagues.some(([k]) => k === league)) league = "all";
    const list = rest.filter((m) => league === "all" || m.league === league);
    return [first, tiles,
      leagues.length > 1 ? el("div", { class: "filters chips", role: "group", "aria-label": "Liga" }, [["all", "Wszystkie"], ...leagues].map(([k, n]) => button(n, () => { league = k; render("lg-" + k); }, { "aria-pressed": String(league === k), "data-key": "lg-" + k }))) : null,
      ...[...new Set(list.map((m) => localDay(m.kickoff)))].flatMap((d) => [el("h2", { class: "day" }, dayName(d)), el("div", { class: "cards" }, list.filter((m) => localDay(m.kickoff) === d).map((m) => match(m)))]),
      el("p", { class: "muted note" }, data.note)];
  }

  // Kurs mógł się zmienić, a mecz zacząć, odkąd strona jest otwarta.
  function refreshSlip() {
    slip = rebuild(slip);
  }
  function submit() {
    let stake = 1;
    if (o.stake) {
      stake = Coupon.parseStake(stakeText);
      if (stake === null) { message = "Wpisz stawkę, np. 20 albo 12,50."; open = true; render("stake"); return; }
    }
    let done = null;
    act(async () => {
      try { await (editing ? o.change(editing, slip, stake) : o.place(slip, stake)); }
      catch (e) { if (e instanceof UserError && e.status === 409) { data = await o.load(); refreshSlip(); } throw e; }
      const edited = Boolean(editing), legs = slip, rules = data;
      endSlip(); shown = "open";
      if (edited) tab = "moje";
      else done = { legs, label: o.stake ? "Możliwa wygrana" : "Gdy trafisz", value: o.win(stake, legs, rules), onList: () => Nav.go("kupony"),
        note: Coupon.editable({ status: "open", legs }) ? `Możesz go zmienić albo anulować do ${lockTime(legs)}.` : "Tego kuponu nie można już zmienić." };
      data = await o.load();
      if (edited) { message = "Zmiany zapisane."; Nav.go("kupony"); }
    }).then(() => { if (done) Fx.placed(done); });
  }
  function endSlip() { slip = []; editing = null; stakeText = ""; open = false; }
  function startEdit(c) {
    editing = c; slip = [...c.legs]; stakeText = o.stake ? String(c.stake).replace(".", ",") : ""; open = true; rise = true; tab = "mecze"; matchId = null; message = "";
    render("slip"); Nav.go("mecze");
  }

  function slipLeg(group) {
    const l = group[0], remove = (x, name) => button("✕", () => { setMatch(x.id, selsOf(slip, x.id).filter((s) => s !== x.sel)); if (!panelVisible()) open = false; render("slip"); }, { class: "remove", "aria-label": "Usuń " + name });
    const teams = el("div", { class: "muted" }, `${l.home} – ${l.away}`), odds = el("b", {}, num(groupOdds(group)));
    if (group.length === 1) return el("div", { class: "leg" }, Kits.duo(l.home, l.away), el("div", { class: "leg-text" }, el("strong", {}, pickLabel(l, l.sel)), teams), odds, remove(l, `${l.home} – ${l.away}`));
    return el("div", { class: "leg combo" }, Kits.duo(l.home, l.away), el("div", { class: "leg-text" }, el("div", { class: "pick" }, teams, odds),
      group.map((x) => el("div", { class: "combo-row" }, el("strong", {}, pickLabel(x, x.sel)), remove(x, `${pickLabel(x, x.sel)}, ${x.home} – ${x.away}`)))));
  }
  const panelVisible = () => slip.length > 0 || editing;
  function slipPanel() {
    if (!panelVisible()) { // tylko na szerokim ekranie; na telefonie ukrywa to CSS
      lastOdds = 1;
      return el("aside", { class: "slip none", "aria-label": "Twój kupon" }, el("strong", { class: "slip-title" }, "Twój kupon"), el("p", {}, "Kliknij kurs przy meczu, a typ pojawi się tutaj. Możesz łączyć typy z jednego meczu i z kilku meczów."));
    }
    const win = el("b", { id: "win" }), odds = Coupon.totalOdds(slip), total = el("b", { class: "slip-odds" });
    Fx.roll(total, lastOdds, odds, (x) => num(x)); lastOdds = odds;
    const count = slip.length === 1 ? "1 typ" : slip.length % 10 >= 2 && slip.length % 10 <= 4 && (slip.length < 12 || slip.length > 14) ? `${slip.length} typy` : `${slip.length} typów`;
    const head = [el("span", { class: "slip-title" }, editing ? "Edytujesz kupon" : "Twój kupon", el("small", {}, count)), el("span", { class: "slip-total" }, el("small", {}, "kurs"), total)];
    const refresh = () => { const s = o.stake ? Coupon.parseStake(stakeText) : 1; win.textContent = s === null || !slip.length ? "–" : o.win(s, slip, data); };
    let input = null;
    if (o.stake) {
      input = el("input", { id: "stake", "data-key": "stake", inputmode: "decimal", autocomplete: "off", placeholder: "wpisz kwotę", maxlength: "12" });
      input.value = stakeText; input.oninput = () => { stakeText = input.value; refresh(); };
    }
    const amounts = o.stake ? el("div", { class: "amounts" }, [10, 20, 50, 100].map((x) => button(`${x} zł`, () => { stakeText = input.value = String(x); refresh(); }))) : null;
    const form = el("form", {}, input ? el("label", { for: "stake" }, "Wirtualna stawka (zł)") : el("div", { class: "pick" }, el("span", {}, "Stawka"), el("b", {}, "1 pkt")), input, amounts,
      el("div", { class: "pick" }, el("span", {}, o.stake ? "Możliwa wygrana" : "Gdy trafisz"), win),
      o.loss ? el("div", { class: "pick" }, el("span", {}, "Gdy przegrasz"), el("b", {}, o.loss)) : null,
      el("p", { class: "muted" }, slip.length ? `Szansa całego kuponu wg modelu: ${Coupon.chance(slip) < .001 ? "poniżej 0,1%" : pct(Coupon.chance(slip))}. ${Coupon.editable({ status: "open", legs: slip }) ? `Edycja do ${lockTime(slip)}.` : "Pierwszy mecz jest za mniej niż 10 minut, więc nie zmienisz już tego kuponu."}` : "Dodaj typ albo porzuć zmiany."),
      el("button", { class: "primary", disabled: slip.length ? null : "" }, editing ? "Zapisz zmiany" : "Postaw"),
      editing ? button("Porzuć zmiany", () => { endSlip(); tab = "moje"; message = ""; Nav.go("kupony"); }) : null);
    form.onsubmit = (e) => { e.preventDefault(); submit(); };
    refresh();
    const toggle = () => { open = !open; rise = open; render("slip"); };
    const body = el("div", { class: "slip-body" }, el("div", { class: "slip-legs" }, Coupon.byMatch(slip).map((group) => slipLeg(group))),
        Coupon.byMatch(slip).some((g) => g.length > 1) ? el("p", { class: "muted combo-note" }, "Typy z jednego meczu są powiązane, dlatego ich kurs łączny zwykle różni się od iloczynu.") : null,
        message ? notice(message) : null, form);
    if (wide.matches) return el("aside", { class: "slip", "aria-label": "Twój kupon" }, el("div", { class: "slip-head", tabindex: "-1", "data-key": "slip" }, head), body);
    return [open ? el("div", { class: "backdrop", "aria-hidden": "true" }) : null,
      el("aside", { class: ["slip", open && "open", rise && "rise"].filter(Boolean).join(" "), "aria-label": "Twój kupon" },
        button("", toggle, { class: "slip-head", "aria-expanded": String(open), "data-key": "slip" }), open ? body : null)].filter(Boolean).map((n) => {
      if (n.className === "backdrop") n.onclick = toggle; else n.firstChild.append(...head, el("span", { class: "slip-open" }, open ? "Zwiń" : "Otwórz"));
      return n;
    });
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
    return el("article", { class: "card bill " + c.status },
      el("div", { class: "top" }, el("span", {}, `kurs ${num(Coupon.totalOdds(c.legs))}`, el("span", { class: "muted" }, `, stawka ${o.stakeText(c)}`)), status(c.status)),
      couponLegs(c.legs), progress(c),
      el("p", { class: "outcome" }, o.outcome(c, data)),
      c.status === "open" ? el("p", { class: "muted" }, can ? `Edycja do ${lockTime(c.legs)}` : "Edycja zamknięta") : null,
      el("div", { class: "filters actions" }, can ? [button("Edytuj", () => startEdit(c)), cancel] : null, button("Udostępnij", () => Share.open(c))), Reactions.bar(c));
  }
  function mineView() {
    const tools = o.tools?.((fn) => act(async () => { const text = await fn(); data = await o.load(); message = text ?? ""; }), data.coupons.length) ?? null;
    if (!data.coupons.length) return [empty("Nie masz jeszcze kuponów", "Kliknij kurs przy dowolnym meczu, a potem Postaw.", el("a", { class: "pill primary", href: "#mecze" }, "Wybierz mecz")), tools];
    const open = data.coupons.filter((c) => c.status === "open"), done = data.coupons.filter((c) => c.status !== "open");
    const view = shown ?? (open.length ? "open" : "done"), list = view === "open" ? open : done;
    return [...(o.summary?.(data.coupons) ?? []),
      el("div", { class: "filters" }, [["open", `W grze (${open.length})`], ["done", `Rozliczone (${done.length})`]].map(([k, n]) => button(n, () => { shown = k; render("mk-" + k); }, { "aria-pressed": String(k === view), "data-key": "mk-" + k }))),
      list.length ? el("div", { class: "cards" }, list.map(card)) : empty(view === "open" ? "Nic teraz nie gra" : "Jeszcze nic nie rozliczono", view === "open" ? "Wybierz typy w zakładce Mecze." : "Wyniki pojawiają się zwykle wieczorem, po meczach."),
      el("p", { class: "muted" }, o.foot), tools];
  }
  return { show, reset, fill, draft: () => Boolean(panelVisible()) };
}
