"use strict";
// Tryb „Liga” i zakładka „Ranking”: konta, kupony za 1 punkt i ranking. Zasad pilnuje serwer, tu jest tylko wygląd.
const Liga = (() => {
  const KEY = "football-picks:sesja:v1";
  let session = null, me = null, mode = "login", message = "", busy = false, inviteCode = "", resetCode = "", resetLink = null, inviteLink = "", inviteOpen = false;
  let ranking = null, period = "season";
  let page = "ranking", playerId = null, profile = null, feed = null, when = "today"; // co widać w zakładce „Ranking”
  let flash = ""; // komunikat, który ma przetrwać przejście na inną stronę
  let battles = null, offer = null, answering = null, rematch = null; // rematch: rywale do rewanżu; bitwy, mecze do wyzwania i bitwa, na którą odpowiadam
  let friends = null, onlyFriends = false, search = "", sure = null; // znajomi: listy z serwera, filtr, szukanie i pytanie „na pewno?”
  let place = "view-liga"; // gdzie pokazać logowanie: przy meczach albo w rankingu
  const pts = (x) => (x > 0 ? "+" : "") + num(x, 2) + " pkt";

  function save(s) {
    session = s && { nick: session?.nick, club: session?.club, ...s };
    try { s ? localStorage.setItem(KEY, JSON.stringify(s)) : localStorage.removeItem(KEY); } catch (e) { console.error(e); }
    account();
  }
  // Prawy górny róg: logowanie albo własny profil.
  function account() {
    const a = $("konto"), name = session?.nick;
    a.classList.toggle("primary", !session);
    a.replaceChildren(...(!session ? ["Zaloguj się"] : name ? [Kits.player(session), el("span", {}, name)] : ["Mój profil"]));
    if (name) a.setAttribute("aria-label", `Mój profil: ${name}`); else a.removeAttribute("aria-label");
  }
  async function loadMe(fresh = false) {
    if (me && !fresh) return;
    const first = !me;
    me = await api("GET", "me");
    if (first) Push.ready.then(() => { const d = Push.body(); if (d && me?.push_key) return api("POST", "devices", d); }).catch(console.warn); // urządzenie zawsze przypisane do zalogowanego gracza
    if (session.nick !== me.nick || session.club !== me.club) save({ ...session, nick: me.nick, club: me.club });
    badge();
  }

  // Liczba zaproszeń do znajomych czekających na odpowiedź.
  const waiting = () => (friends ? friends.incoming.length : me?.requests ?? 0);
  const called = (b) => b.state === "open" && Date.parse(b.match.kickoff) > Date.now() && b.players.some((p) => p.me && p.status === "waiting");
  const calls = () => (me?.battle_kickoffs ?? []).filter((k) => Date.parse(k) > Date.now()).length; // po rozpoczęciu meczu wyzwanie przepada
  let shown = 0; // ile wyzwań pokazuje kropka
  function badge() {
    shown = calls();
    const a = document.querySelector('nav a[href="#ranking"]'), n = session ? waiting() + calls() : 0;
    a.querySelector(".badge")?.remove();
    if (n) a.append(count(n, "Czeka na Ciebie: "));
    for (const [page, k] of [["bitwy", calls()], ["znajomi", waiting()]]) {
      const tab = document.querySelector(`#view-ranking .tabs a[href="#${page}"]`);
      tab?.querySelector(".badge")?.remove();
      if (k) tab?.append(count(k, "Czeka na Ciebie: "));
    }
  }
  const count = (n, text) => el("span", { class: "badge" }, el("span", { class: "hidden" }, text), String(n));

  async function auth(grant, body) {
    let r;
    try { r = await fetch(`${LIGA.supabase}/auth/v1/token?grant_type=${grant}`, { method: "POST", headers: { apikey: LIGA.key, "Content-Type": "application/json" }, body: JSON.stringify(body) }); }
    catch { throw new UserError("Brak połączenia. Spróbuj ponownie.", 0); }
    if (r.status === 429) throw new UserError("Za dużo prób. Odczekaj chwilę.", 429);
    if (r.status >= 500) throw new UserError("Logowanie chwilowo nie działa. Spróbuj za chwilę.", r.status);
    if (!r.ok) throw new UserError("Zły e-mail lub hasło.", 401);
    const t = await r.json();
    save({ access: t.access_token, refresh: t.refresh_token, until: Date.now() + t.expires_in * 1000 });
  }

  let refreshing = null; // kilka zapytań naraz odświeża sesję tylko raz
  const refresh = () => (refreshing ??= auth("refresh_token", { refresh_token: session.refresh }).finally(() => { refreshing = null; }));

  async function api(method, path, body, anonymous = false) {
    if (!anonymous && session.until - Date.now() < 60e3) await refresh();
    const call = () => fetch(LIGA.api + "/api/" + path, { method, body: body && JSON.stringify(body),
      headers: { ...(body && { "Content-Type": "application/json" }), ...(!anonymous && { Authorization: "Bearer " + session.access }) } });
    let r;
    try { r = await call(); if (r.status === 401 && !anonymous) { await refresh(); r = await call(); } }
    catch (e) { throw e instanceof UserError ? e : new UserError("Brak połączenia. Spróbuj ponownie.", 0); }
    if (r.status === 204) return null;
    const data = await r.json().catch(() => null);
    if (!r.ok) throw new UserError(typeof data?.detail === "string" ? data.detail : r.status === 422 ? "Sprawdź wpisane dane." : "Serwer ligi chwilowo nie działa.", r.status);
    return data;
  }

  // Sesja wygasła albo konto nie należy do ligi: wracamy do logowania.
  function signedOut(e) {
    if (session && e.status !== 401 && !(e.status === 403 && !me)) return false;
    save(null); forget(); message = e.message; ui.reset(); forms();
    return true;
  }

  const ui = createBetting({
    root: () => $("view-liga"), stake: false, name: "liga", profit: (c) => c.profit, money: (x) => pts(x), home,
    extra: (m) => (Battle.playable(Object.fromEntries(Object.entries(m.picks).map(([s, p]) => [s, p.odds]))) ? el("a", { class: "pill duel-link", href: "#bitwa/" + encodeURIComponent(m.id) }, "Wyzwij znajomych") : null), active: () => Boolean(session),
    async load() {
      await loadMe();
      const [m, coupons, table] = await Promise.all([api("GET", "matches"), api("GET", "coupons"),
        api("GET", "ranking?period=season").catch((e) => { console.warn(e); return null; })]); // bez rankingu nadal można obstawiać
      const matches = m.map((x) => ({ ...x, picks: Object.fromEntries(Object.keys(x.odds).map((s) => [s, { odds: x.odds[s], prob: x.probs[s] }])) }));
      return { matches, coupons, standing: table && Coupon.standing(table.players), players: table?.players.length ?? 0, note: "Każdy kupon kosztuje 1 punkt, bez względu na liczbę typów. Kursy są odświeżane raz dziennie, rano." };
    },
    summary: () => [el("p", {}, el("a", { class: "pill", href: "#gracz/" + me.id }, "Mój profil i wykresy"))],
    place: (legs) => api("POST", "coupons", body(legs)),
    change: (c, legs) => api("PUT", "coupons/" + c.id, body(legs)),
    cancel: (c) => api("DELETE", "coupons/" + c.id),
    onError: signedOut,
    win: (stake, legs) => pts(Coupon.totalOdds(legs) - 1), loss: "-1,00 pkt",
    stakeText: () => "1 pkt",
    outcome: (c) => (c.profit === null ? `Możliwy zysk: ${pts(Coupon.totalOdds(c.legs) - 1)}` : `Wynik: ${pts(c.profit)}`),
    foot: "Cały kupon możesz zmienić albo anulować do 10 minut przed pierwszym meczem. Twoje kupony widzą inni gracze ligi.",
  });
  // Kafelek przy meczach: miejsce w lidze i kto jest tuż przed Tobą.
  function home(d) {
    if (!d.players) return null;
    const s = d.standing;
    return el("div", { class: "quick" }, el("a", { href: "#ranking" }, s ? "Twoje miejsce" : "Ranking ligi"), s ? el("b", { class: "big" }, `${s.place}.`) : null,
      el("span", { class: "muted" }, !s ? "Wejdziesz do niego po pierwszym rozliczonym kuponie." : s.ahead ? `przed Tobą: ${s.ahead.nick}` : "prowadzisz w lidze"));
  }
  const body = (legs) => ({ legs: legs.map((l) => ({ match_id: l.id, sel: l.sel, odds: l.odds })) });

  function field(label, name, attrs) {
    return el("div", {}, el("label", { for: "liga-" + name }, label), el("input", { id: "liga-" + name, name, required: "", ...attrs }));
  }

  function forms() {
    $(place === "view-liga" ? "view-ranking" : "view-liga").replaceChildren(); // formularz tylko w jednym miejscu
    if (mode === "reset") { resetForm(); return; }
    const join = mode === "join";
    const code = join ? field("Kod zaproszenia", "code", { autocomplete: "off", minlength: 10, value: inviteCode }) : null;
    const form = el("form", { class: "card narrow" },
      el("h2", {}, join ? "Dołącz do ligi" : "Zaloguj się"), code,
      join ? field("Nick (widoczny w rankingu)", "nick", { autocomplete: "nickname", minlength: 3, maxlength: 20 }) : null,
      field("E-mail", "email", { type: "email", autocomplete: "email" }),
      field(join ? "Hasło (min. 8 znaków)" : "Hasło", "password", { type: "password", autocomplete: join ? "new-password" : "current-password", ...(join && { minlength: 8, maxlength: 72 }) }),
      message ? notice(message) : null,
      el("button", { class: "primary" }, join ? "Załóż konto" : "Zaloguj"),
      button(join ? "Mam już konto" : "Mam zaproszenie", () => { mode = join ? "login" : "join"; message = ""; forms(); }),
      join ? null : el("details", {}, el("summary", {}, "Nie pamiętasz hasła?"), el("p", { class: "muted" }, "Poproś osobę, która zaprosiła Cię do ligi. Wyśle Ci link do ustawienia nowego hasła.")));
    form.onsubmit = async (e) => {
      e.preventDefault();
      const v = Object.fromEntries(new FormData(form)); v.email = v.email.trim(); if (join) { v.nick = v.nick.trim(); v.code = v.code.trim(); inviteCode = v.code; }
      if (busy) return;
      busy = true; message = ""; $(place).setAttribute("aria-busy", "true");
      me = null;
      try {
        if (join) { await api("POST", "register", v, true); inviteCode = ""; mode = "login"; history.replaceState(null, "", "#mecze"); }
        await auth("password", { email: v.email, password: v.password });
      } catch (err) {
        if (!(err instanceof UserError)) console.error(err);
        message = err instanceof UserError ? err.message : "Coś poszło nie tak. Odśwież stronę.";
      }
      busy = false; $(place).removeAttribute("aria-busy");
      if (session) { Nav.setMode("liga"); location.hash === "#konto" ? Nav.go("mecze") : Nav.route(); return; }
      forms();
      for (const n of ["nick", "email"]) if (v[n] && $("liga-" + n)) $("liga-" + n).value = v[n]; // nie każ wpisywać od nowa
    };
    $(place).replaceChildren(form, el("p", { class: "muted" }, "Liga znajomych: typujesz za punkty, bez pieniędzy i nagród. Konto założysz tylko z zaproszeniem, a osoba, która je wysłała, od razu będzie Twoim znajomym. Twój nick i kupony widzą inni gracze."));
  }

  // Nowe hasło z jednorazowego linku od administratora: #haslo/KOD
  function resetForm() {
    const form = el("form", { class: "card narrow" }, el("h2", {}, "Ustaw nowe hasło"),
      field("Nowe hasło (min. 8 znaków)", "password", { type: "password", autocomplete: "new-password", minlength: 8, maxlength: 72 }),
      message ? notice(message) : null, el("button", { class: "primary" }, "Zapisz i zaloguj"),
      button("Wróć do logowania", () => { mode = "login"; message = ""; history.replaceState(null, "", "#mecze"); forms(); }));
    form.onsubmit = async (e) => {
      e.preventDefault();
      if (busy) return;
      busy = true; message = ""; me = null; $(place).setAttribute("aria-busy", "true");
      const password = new FormData(form).get("password");
      try {
        const { email } = await api("POST", "password", { code: resetCode, password }, true);
        mode = "login"; resetCode = ""; history.replaceState(null, "", "#mecze");
        await auth("password", { email, password });
      } catch (err) {
        if (!(err instanceof UserError)) console.error(err);
        message = err instanceof UserError ? err.message : "Coś poszło nie tak. Odśwież stronę.";
      }
      busy = false; $(place).removeAttribute("aria-busy");
      if (session) { Nav.setMode("liga"); Nav.route(); } else forms();
    };
    $(place).replaceChildren(form);
  }
  function reset(code) { if (session) logout(); resetCode = code; mode = "reset"; }

  // Link do skopiowania; używany przy zaproszeniach i nowym haśle.
  function linkBox(link, label, note) {
    const input = el("input", { readonly: "", value: link, "aria-label": label });
    const copy = button("Kopiuj", async () => { try { await navigator.clipboard.writeText(link); copy.textContent = "Skopiowano"; } catch { input.select(); } }, { "data-key": "copy" });
    return [input, copy, el("p", { class: "muted" }, note)];
  }
  function resetBox() {
    if (!me.is_admin || profile.me || profile.is_model) return null;
    const box = el("details", resetLink?.id === profile.id ? { open: "" } : {}, el("summary", {}, "Gracz nie pamięta hasła"),
      button("Utwórz link do nowego hasła", () => run(async () => { const id = profile.id; resetLink = { id, url: location.origin + location.pathname + "#haslo/" + (await api("POST", `players/${id}/reset`)).code }; }, "copy")));
    if (resetLink?.id === profile.id) box.append(...linkBox(resetLink.url, "Link do nowego hasła", "Link działa raz i przez 24 godziny. Wyślij go tylko tej osobie."));
    return box;
  }

  const switcher = (items, value, set, prefix) => el("div", { class: "filters" }, items.map(([k, n]) => button(n, () => set(k), { "aria-pressed": String(k === value), "data-key": prefix + k })));
  const nick = (r) => r.nick + (r.is_model ? " (AI)" : r.me ? " (Ty)" : "");

  const isFriend = (id) => friends.friends.some((f) => f.id === id);
  const scope = () => button("Tylko znajomi", () => run(async () => { onlyFriends = !onlyFriends; if (page === "gracze") feed = await getFeed(when); }, "scope"), { "aria-pressed": String(onlyFriends), "data-key": "scope" });
  const getFeed = (k) => api("GET", `feed?when=${k}&friends=${onlyFriends}`);
  const noFriends = () => empty("Nie masz jeszcze znajomych", "Dodaj graczy z ligi albo wyślij komuś link.", el("a", { class: "pill", href: "#znajomi" }, "Dodaj znajomych"));

  // Zmiana znajomości i świeże listy z serwera. id zostaje w data-key, żeby fokus nie uciekł.
  const relation = (method, id, focus) => run(async () => { sure = null; await api(method, "friends/" + id); friends = await api("GET", "friends"); }, focus);
  const removeButton = (id, text, ask) => button(sure === id ? "Na pewno usunąć?" : text, () => {
    if (ask && sure !== id) { sure = id; renderRanking("del-" + id); } else relation("DELETE", id, "add-" + id);
  }, { "data-key": "del-" + id });
  // Przyciski zależne od tego, co łączy mnie z graczem.
  function friendButtons(id) {
    if (isFriend(id)) return [removeButton(id, "Usuń ze znajomych", true)];
    if (friends.incoming.some((f) => f.id === id)) return [button("Przyjmij", () => relation("POST", id, "del-" + id), { class: "primary", "data-key": "add-" + id }), removeButton(id, "Odrzuć")];
    if (friends.outgoing.some((f) => f.id === id)) return [removeButton(id, "Cofnij zaproszenie")];
    return [button("Dodaj", () => relation("POST", id, "del-" + id), { "data-key": "add-" + id, "aria-label": "Dodaj do znajomych" })];
  }
  const personRow = (p, note) => el("li", { class: "person" }, el("a", { href: "#gracz/" + p.id }, Kits.player(p), el("span", { class: "rank-name" }, el("strong", {}, p.nick), note ? el("small", {}, note) : null)), el("div", { class: "person-do" }, friendButtons(p.id)));
  function friendsView() {
    const list = (title, people, note) => (people.length ? [el("h2", {}, title), el("ul", { class: "ranks" }, people.map((p) => personRow(p, note)))] : []);
    const known = new Set([me.id, ...friends.friends, ...friends.incoming, ...friends.outgoing].map((x) => x.id ?? x)), others = ranking.players.filter((p) => !p.is_model && !known.has(p.id)).sort((a, b) => a.nick.localeCompare(b.nick, "pl"));
    const found = el("ul", { class: "ranks" }), none = el("p", { class: "muted" }), LIMIT = 8;
    const filter = () => { // szukanie podmienia tylko listę, żeby nie przerywać pisania
      const hits = others.filter((p) => p.nick.toLowerCase().includes(search.trim().toLowerCase()));
      found.replaceChildren(...hits.slice(0, LIMIT).map((p) => personRow(p))); found.hidden = !hits.length;
      none.textContent = !others.length ? "Wszyscy gracze ligi są już na Twojej liście. Kogoś spoza ligi zaproś linkiem." : !hits.length ? "Nie ma gracza o takim nicku. Zaproś go linkiem poniżej." : hits.length > LIMIT ? `Pokazano ${LIMIT} z ${hits.length}. Wpisz nick, żeby zawęzić listę.` : "";
    };
    const input = el("input", { id: "szukaj", type: "search", autocomplete: "off", placeholder: "np. Kacper", maxlength: 20, "data-key": "szukaj" });
    input.value = search; input.oninput = () => { search = input.value; filter(); };
    filter();
    return [pushBox(), ...list("Zaproszenia do Ciebie", friends.incoming, "chce Cię dodać do znajomych"),
      ...(friends.friends.length ? list(`Twoi znajomi (${friends.friends.length})`, friends.friends) : [el("h2", {}, "Twoi znajomi"), empty("Nikogo tu jeszcze nie ma", "Dodaj gracza z listy poniżej. Gdy przyjmie zaproszenie, zobaczysz wspólny ranking.")]),
      ...list("Wysłane zaproszenia", friends.outgoing, "czeka na odpowiedź"),
      el("h2", {}, "Dodaj gracza z ligi"), others.length ? el("div", { class: "search" }, el("label", { for: "szukaj" }, "Nick gracza"), input) : null, found, none,
      inviteBox()].filter(Boolean);
  }

  // --- powiadomienia ---
  const NOTICE = "Damy znać o wyzwaniu na bitwę i jej wyniku, zaproszeniu do znajomych i wygranym kuponie.";
  // Propozycja znika po włączeniu; wyłączyć można na własnym profilu (always).
  function pushBox(always = false) {
    const s = Push.state();
    if (!me.push_key || s === "none" || (s === "on" && !always)) return null;
    const text = { on: NOTICE, off: NOTICE, denied: "Są zablokowane w ustawieniach przeglądarki. Odblokuj je tam dla tej strony.",
      install: "Na iPhonie działają po dodaniu aplikacji do ekranu początkowego: w Safari wybierz Udostępnij, a potem „Do ekranu początkowego”." }[s];
    const toggle = s === "off" ? button("Włącz", () => run(async () => {
      let device;
      try { device = await Push.enable(me.push_key); } catch (e) { console.warn(e); throw new UserError("Ta przeglądarka nie pozwoliła włączyć powiadomień."); }
      if (!device) return;
      try { await api("POST", "devices", device); } catch (e) { await Push.disable(); throw e; }
      message = "Powiadomienia włączone.";
    }), { class: "primary" }) : s === "on" ? button("Wyłącz", () => run(async () => { const { endpoint } = Push.body(); await Push.disable(); await api("DELETE", "devices", { endpoint }); message = "Powiadomienia wyłączone."; })) : null;
    return el("div", { class: "card push" }, el("div", {}, el("strong", {}, "Powiadomienia"), el("p", { class: "muted" }, text)), toggle);
  }
  // Ciche odświeżenie liczników: po powiadomieniu i po powrocie do aplikacji.
  async function refreshCounts() {
    if (!session || !me || busy) return;
    if (page === "bitwy" && !answering && !$("view-ranking").hidden) { run(reload); return; }
    try { const list = await api("GET", "friends"); await loadMe(true); friends = list; badge(); } catch (e) { console.warn(e); }
  }
  Push.listen((m) => { if (m.type === "news") refreshCounts(); else if (m.type === "open") { if (m.page === "kupony") Nav.setMode("liga"); Nav.go(m.page); } });
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refreshCounts(); });
  setInterval(() => { if (calls() !== shown) { badge(); if (page === "bitwy") refreshCounts(); } }, 15e3); // kropka znika sama, gdy mecz się zaczyna

  // --- bitwy ---
  const reload = async () => { battles = await api("GET", "battles"); me.battle_kickoffs = battles.battles.filter(called).map((b) => b.match.kickoff); };
  const picksBody = (p) => ({ result: p.result, goals: p.goals, both: p.both, guess: p.guess });
  function challengeView() { // bez meczu w adresie: najpierw wybór meczu
    const back = () => Nav.go("bitwy");
    if (!friends.friends.length) return [noFriends()];
    const m = playerId && offer.find((x) => x.id === decodeURIComponent(playerId));
    if (m) return [Battle.form({ match: m, odds: m.odds, friends: friends.friends, rivals: rematch?.filter((p) => isFriend(p.id)).map((p) => p.id), text: "Wyślij wyzwanie", back,
      send: (picks, rivals, total) => keepForm(async () => { await api("POST", "battles", { ...picksBody(picks), match_id: m.id, rivals, total }); flash = "Wyzwanie wysłane."; }, back) })];
    return [playerId ? notice("Tego meczu nie można już wybrać do bitwy.") : null, el("h2", {}, rematch ? "Wybierz mecz na rewanż" : "Wybierz mecz na bitwę"), rematchNote(), offer.length ? el("ul", { class: "ranks" }, offer.map((x) => el("li", {}, el("a", { class: "rank", href: "#bitwa/" + encodeURIComponent(x.id) }, Kits.duo(x.home, x.away),
      el("span", { class: "rank-name" }, el("strong", {}, `${x.home} – ${x.away}`), el("small", {}, `${time(x.kickoff, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}, ${x.league_name}`)))))) : empty("Brak meczów na bitwę", "Nowe mecze pojawią się po porannej aktualizacji."), button("Wróć do bitew", back)].filter(Boolean);
  }
  // Kto zagra w rewanżu. Wyzwać można tylko znajomych, więc pozostałych wymieniamy osobno.
  function rematchNote() {
    if (!rematch) return null;
    const names = (ok) => rematch.filter((p) => isFriend(p.id) === ok).map((p) => p.nick).join(", ");
    return el("p", { class: "muted" }, `Rywale: ${names(true)}.` + (names(false) ? ` Bez zaproszenia, bo nie jesteście znajomymi: ${names(false)}.` : ""));
  }
  const again = (b) => { // rewanż ma sens, gdy jest kogo wyzwać
    const rivals = b.players.filter((p) => !p.me && p.status === "ready");
    return rivals.some((p) => isFriend(p.id)) ? [button("Rewanż", () => { rematch = rivals; Nav.go("bitwa"); }, { "aria-label": `Rewanż: ${rivals.map((p) => p.nick).join(", ")}` })] : [];
  };
  // Błąd zapisu nie może skasować ułożonych typów, więc formularz zostaje na ekranie, a komunikat pojawia się nad nim.
  async function keepForm(save, done) {
    if (busy) return;
    busy = true; $("view-ranking").setAttribute("aria-busy", "true"); $("view-ranking").querySelector(".form-error")?.remove();
    let error = null;
    try { await save(); } catch (e) { error = e; }
    busy = false; $("view-ranking").removeAttribute("aria-busy");
    if (!error) { done(); return; }
    if (!(error instanceof UserError)) console.error(error);
    if (signedOut(error)) return;
    const box = notice(error instanceof UserError ? error.message : "Coś poszło nie tak. Odśwież stronę."); box.classList.add("form-error");
    $("view-ranking").querySelector(".duel-end .primary")?.before(box);
  }
  function battlesView() {
    const all = battles.battles, b = answering && all.find((x) => x.id === answering && x.state === "open");
    const close = () => { answering = null; renderRanking(); scrollTo(0, 0); };
    if (b) {
      const mine = b.players.find((p) => p.me), start = mine.picks ? { result: mine.picks[0], goals: mine.picks[1], both: mine.picks[2], guess: [...mine.guess] } : {};
      return [Battle.form({ match: b.match, odds: b.odds, by: b.mine ? "" : b.by, start, text: mine.picks ? "Zapisz typy" : "Przyjmij wyzwanie", back: close,
        send: (picks) => keepForm(async () => { await api("PUT", "battles/" + b.id, picksBody(picks)); await reload(); message = mine.picks ? "Typy zapisane." : "Wyzwanie przyjęte."; }, close) })];
    }
    const leave = (x, text) => button(sure === x.id ? "Na pewno?" : text, () => { if (sure !== x.id) { sure = x.id; renderRanking("lv-" + x.id); } else run(async () => { sure = null; await api("DELETE", "battles/" + x.id); await reload(); }); }, { "data-key": "lv-" + x.id });
    const open = (x, text, attrs) => button(text, () => run(async () => { answering = x.id; scrollTo(0, 0); }), attrs);
    const actions = (x) => (x.state === "done" ? again(x) : x.state !== "open" ? [] : called(x) ? [open(x, "Typuj", { class: "primary" }), leave(x, "Odrzuć")] : [open(x, "Zmień typy"), leave(x, x.mine ? "Odwołaj bitwę" : "Zrezygnuj")]);
    const part = (title, list) => (list.length ? [el("h2", {}, title), el("div", { class: "cards" }, list.map((x) => Battle.card(x, actions(x), reactTo("battles", x))))] : []);
    const soon = (list) => [...list].sort((x, y) => Date.parse(x.match.kickoff) - Date.parse(y.match.kickoff));
    return [el("div", { class: "mycard" }, Kits.player(me, "VS"), el("div", {}, el("strong", {}, "Jeden mecz, te same kursy"), el("p", {}, "Wygrywa ten, kto lepiej go przeczyta. Bitwy nie zmieniają rankingu.")), el("a", { class: "pill", href: "#bitwa" }, "Nowa bitwa")), pushBox(),
      ...part("Czekają na Twoje typy", soon(all.filter(called))), ...part("W grze", soon(all.filter((x) => (x.state === "open" && !called(x)) || x.state === "live"))),
      ...(battles.record.length ? [el("h2", {}, "Bilans ze znajomymi"), Battle.record(battles.record)] : []),
      ...part("Zakończone", all.filter((x) => x.state === "done" || x.state === "void")),
      all.length ? null : empty("Nie masz jeszcze bitew", "Wybierz mecz i rzuć znajomym wyzwanie.")].filter(Boolean);
  }
  // Wygrane, których jeszcze nie widać było na tym urządzeniu. Przy pierwszym wejściu tylko zapamiętujemy stan.
  function celebrate() {
    if (page !== "bitwy" || !battles || !session) return;
    const key = "football-picks:widziane:bitwy:" + me.id, done = battles.battles.filter((b) => b.state === "done");
    let seen = null;
    try { seen = JSON.parse(localStorage.getItem(key)); localStorage.setItem(key, JSON.stringify(done.map((b) => b.id))); } catch (e) { console.error(e); }
    const fresh = Array.isArray(seen) ? done.filter((b) => !seen.includes(b.id)) : [], won = fresh.filter((b) => { const w = Battle.winners(b); return w.length === 1 && w[0].me; });
    if (won.length) Fx.battle({ match: won[0].match, card: Battle.card(won[0]), note: fresh.length > 1 ? `Od ostatniej wizyty wygrane bitwy: ${won.length} z ${fresh.length}.` : "Rozstrzygnięta od ostatniej wizyty." });
  }

  // Kupony wszystkich graczy: na dziś, na jutro albo ostatnie 100.
  function feedView() {
    return [
      withScope(switcher([["today", "Dziś"], ["tomorrow", "Jutro"], ["all", "Wszystkie"]], when, (k) => run(async () => { feed = await getFeed(k); when = k; }, "w-" + k), "w-")),
      feed.length ? el("div", { class: "cards" }, feed.map((c) => playerCoupon(c, true)))
        : onlyFriends && !friends.friends.length ? noFriends() : empty(onlyFriends ? "Znajomi jeszcze nic nie postawili" : "Nikt jeszcze nic nie postawił", when === "all" ? "Kupony graczy pojawią się tutaj." : "Sprawdź „Wszystkie” albo postaw pierwszy kupon.")];
  }
  // Wysyła reakcję i oddaje świeżą listę; błąd pokazuje sam pasek reakcji.
  const reactTo = (kind, x) => async (emoji) => {
    try { return await api("PUT", `${kind}/${x.id}/reaction`, { emoji }); }
    catch (e) { if (signedOut(e) || e instanceof UserError) throw e; console.error(e); throw new UserError("Nie udało się zareagować. Spróbuj ponownie."); }
  };
  function playerCoupon(c, withNick) {
    const mine = c.nick === me.nick, odds = `kurs ${num(Coupon.totalOdds(c.legs))}`;
    return couponCard(c, { copy: !mine, note: Profile.couponNote(c), react: mine ? null : reactTo("coupons", c),
      title: withNick ? [el("a", { href: "#gracz/" + c.player_id }, nick({ ...c, me: mine })), el("span", { class: "muted" }, ", " + odds)] : odds });
  }
  // Wybór ulubionej drużyny: liga, potem klub. Zapisuje się od razu po kliknięciu.
  function clubBox() {
    const leagues = Object.keys(Kits.LEAGUES), grid = el("div", { class: "clubs" }), chips = el("div", { class: "filters chips" });
    const pick = (club) => run(async () => { await api("PUT", "me/club", { club }); await loadMe(true); profile = { ...profile, club }; message = club ? "Drużyna zapisana." : "Drużyna usunięta."; }, "club");
    const show = (league) => {
      chips.replaceChildren(...leagues.map((l) => button(l, () => { show(l); chips.querySelector("[aria-pressed=true]").focus(); }, { "aria-pressed": String(l === league) })));
      grid.replaceChildren(...Object.keys(Kits.LEAGUES[league]).sort((a, b) => a.localeCompare(b, "pl")).map((c) => { const b = button("", () => pick(c), { "aria-pressed": String(c === profile.club) }); b.append(Kits.shirt(Kits.of(c)), el("span", {}, c)); return b; }));
    };
    show(leagues.find((l) => Object.hasOwn(Kits.LEAGUES[l], profile.club ?? "")) ?? leagues[0]);
    return el("details", { class: "card club-box" }, el("summary", { "data-key": "club" }, profile.club ? "Zmień ulubioną drużynę" : "Wybierz ulubioną drużynę"),
      el("p", { class: "muted" }, "Jej koszulka będzie Twoim zdjęciem profilowym. Zobaczą ją inni gracze."), chips, grid, profile.club ? button("Usuń drużynę", () => pick(null)) : null);
  }
  const withScope = (filters) => { filters.append(scope()); return filters; };
  function profileView() {
    const other = !profile.me && !profile.is_model, asked = friends.incoming.some((f) => f.id === profile.id);
    return [el("p", {}, el("a", { href: "#gracze" }, "Wróć do kuponów graczy")),
      ...Profile.view(profile, { under: other ? el("div", { class: "filters befriend" }, asked ? el("span", {}, "Chce Cię dodać do znajomych.") : isFriend(profile.id) ? el("span", {}, "Jesteście znajomymi.") : null, friendButtons(profile.id)) : profile.me ? clubBox() : null, react: profile.me ? null : (c) => reactTo("coupons", c) }), profile.me && pushBox(true), resetBox()].filter(Boolean);
  }

  // Wynik gracza: współczynnik od 20 kuponów, wcześniej punkty.
  const score = (r) => (r.roi_ranked ? pct(r.roi, true) : pts(r.profit));
  function myCard(rows) {
    const s = Coupon.standing(rows), min = ranking.min_for_roi;
    if (!s) return el("div", { class: "mycard" }, Kits.player(me, "?"), el("div", {}, el("strong", {}, "Jeszcze bez miejsca"), el("p", {}, "Dostaniesz numer po pierwszym rozliczonym kuponie z tego okresu.")), el("a", { class: "pill", href: "#mecze" }, "Wybierz mecz"));
    const next = s.ahead ? `Przed Tobą: ${s.ahead.nick} (${score(s.ahead)}).` : onlyFriends ? "Prowadzisz wśród znajomych." : "Prowadzisz w lidze.";
    return el("a", { class: "mycard", href: "#gracz/" + me.id }, Kits.player(me, String(s.place)),
      el("div", {}, el("strong", {}, `${s.place}. miejsce z ${s.of}${onlyFriends ? " wśród znajomych" : ""}`), el("p", {}, next + (s.me.roi_ranked ? "" : ` Masz ${s.me.settled} z ${min} kuponów potrzebnych do współczynnika.`))), el("b", { class: "big" }, score(s.me)));
  }
  function rankingView() {
    const min = ranking.min_for_roi, rows = Coupon.rank(ranking.players.filter((r) => !onlyFriends || r.me || r.is_model || isFriend(r.id))), ai = rows.filter((r) => r.is_model), people = rows.filter((r) => !r.is_model).map((r, i) => ({ ...r, place: i + 1 }));
    const podium = people.length >= 3 && people[2].settled ? people.slice(0, 3) : [];
    const hits = (r) => (r.settled ? `trafione ${Math.round(r.hit * r.settled)} z ${r.settled}` : "bez rozliczonych kuponów");
    const row = (r) => el("li", {}, el("a", { class: r.me ? "rank me" : "rank", href: "#gracz/" + r.id }, Kits.player(r, r.is_model ? "AI" : r.settled ? String(r.place) : r.club ? "" : "–"),
      el("span", { class: "rank-name" }, el("strong", {}, nick(r)), el("small", {}, hits(r))),
      el("span", { class: "rank-score" }, el("b", {}, r.settled ? score(r) : "–"), el("small", {}, r.roi_ranked ? pts(r.profit) : `${r.settled} z ${min} kuponów`))));
    return [
      myCard(rows),
      withScope(switcher([["week", "Ten tydzień"], ["season", "Sezon"]], period, (k) => run(async () => { const r = await api("GET", "ranking?period=" + k); ranking = r; period = k; }, "p-" + k), "p-")),
      onlyFriends && !friends.friends.length ? noFriends() : null,
      podium.length ? el("ol", { class: "podium" }, podium.map((r) => el("li", { class: "p" + r.place }, el("a", { href: "#gracz/" + r.id }, Kits.player(r, String(r.place)), el("strong", {}, nick(r)), el("span", { class: "step" }, el("b", {}, score(r)), el("small", {}, hits(r))))))) : null,
      el("ol", { class: "ranks" }, [...ai, ...people.slice(podium.length)].map(row)),
      el("details", { class: "card" }, el("summary", {}, "Jak liczymy ranking"),
        el("p", {}, "Trafiony kupon z kursem 2,50 daje +1,50 pkt, a każdy przegrany −1 pkt."),
        el("p", {}, `Procent to współczynnik: punkty podzielone przez liczbę kuponów. Samo stawianie wielu kuponów nic nie daje. Współczynnik liczy się od ${min} rozliczonych kuponów; wcześniej gracz jest niżej, a o kolejności decydują punkty.`),
        el("p", {}, `AI to punkt odniesienia, więc stoi na górze listy bez numeru. Okres od ${day(ranking.since)}, według ostatniego meczu kuponu; zwroty się nie liczą.`))].filter(Boolean);
  }

  function inviteBox() {
    const box = el("details", inviteOpen ? { open: "" } : {}, el("summary", {}, "Zaproś kogoś spoza ligi"),
      button("Utwórz link", () => run(async () => { inviteLink = location.origin + location.pathname + "#liga/" + (await api("POST", "invites")).code; }, "copy"), { "data-key": "invite" }));
    box.ontoggle = () => { if (box.isConnected) inviteOpen = box.open; }; // odświeżenie rankingu nie zamyka okienka
    if (inviteLink) {
      box.append(...linkBox(inviteLink, "Link z zaproszeniem", "Link działa raz i przez 7 dni. Kto założy z niego konto, od razu będzie Twoim znajomym. Każdą osobę zaproś osobnym linkiem."));
    }
    return box;
  }

  function renderRanking(focus) {
    if (!session) return;
    $("view-ranking").replaceChildren(...[
      page !== "gracz" && el("div", { class: "switch tabs" }, [["ranking", "Tabela"], ["gracze", "Kupony"], ["bitwy", "Bitwy"], ["znajomi", "Znajomi"]].map(([k, n]) => el("a", { href: "#" + k, "aria-current": k === page || (k === "bitwy" && page === "bitwa") ? "page" : null }, n))),
      message && notice(message),
      ...(me && friends && { ranking, gracze: feed, gracz: profile, znajomi: ranking, bitwy: battles, bitwa: offer }[page] ? { ranking: rankingView, gracze: feedView, gracz: profileView, znajomi: friendsView, bitwy: battlesView, bitwa: challengeView }[page]() : message ? [button("Spróbuj ponownie", () => showRanking(page, playerId))] : [empty("Wczytuję…", "Pierwsze połączenie może potrwać kilka sekund.")]),
      me && ["ranking", "gracz"].includes(page) && el("div", { class: "account" }, el("span", {}, `Grasz jako ${me.nick}`), button("Wyloguj", logout))].filter(Boolean));
    badge();
    if (focus) [...$("view-ranking").querySelectorAll("[data-key]")].find((n) => n.dataset.key === focus)?.focus({ preventScroll: true });
  }
  let queued = null;
  async function run(fn, focus) {
    if (busy) { queued = [fn, focus]; return; } // kliknięcie w trakcie wczytywania zadziała po chwili
    busy = true; message = ""; $("view-ranking").setAttribute("aria-busy", "true");
    let out = false;
    try { await fn(); }
    catch (e) {
      if (!(e instanceof UserError)) console.error(e);
      message = e instanceof UserError ? e.message : "Coś poszło nie tak. Odśwież stronę.";
      out = signedOut(e);
    }
    busy = false; $("view-ranking").removeAttribute("aria-busy");
    if (!out) renderRanking(focus);
    if (queued) { const [f, x] = queued; queued = null; if (!out) await run(f, x); }
  }

  // Nic po poprzednim koncie nie może zostać na ekranie następnego.
  function forget() { me = ranking = feed = profile = friends = battles = offer = answering = rematch = resetLink = sure = null; inviteLink = search = ""; onlyFriends = false; badge(); }
  function logout() {
    fetch(`${LIGA.supabase}/auth/v1/logout?scope=local`, { method: "POST", headers: { apikey: LIGA.key, Authorization: "Bearer " + session.access } }).catch(() => {});
    const device = Push.body(); // następna osoba na tym urządzeniu nie może dostawać cudzych powiadomień
    if (device) {
      fetch(LIGA.api + "/api/devices", { method: "DELETE", keepalive: true, body: JSON.stringify({ endpoint: device.endpoint }), headers: { "Content-Type": "application/json", Authorization: "Bearer " + session.access } }).catch(() => {});
      Push.disable().catch(console.warn);
    }
    save(null); forget(); message = ""; ui.reset(); forms();
  }

  // Serwer pytamy dopiero po wejściu w ligę.
  function show(tab, id) {
    place = "view-liga"; message = ""; rematch = null;
    if (session) ui.show(tab, id); else forms();
  }
  function showRanking(name = "ranking", id = null) {
    place = "view-ranking"; message = flash; flash = "";
    if (name === "konto" && session) { // własny profil; jego adres znamy dopiero po odpowiedzi serwera
      page = "gracz"; playerId = profile = null; renderRanking();
      run(async () => { await loadMe(); if (location.hash === "#konto") location.replace("#gracz/" + me.id); });
      return;
    }
    if (name !== page || id !== playerId) profile = null;
    page = name; playerId = id; sure = answering = null;
    if (page !== "bitwa") rematch = null;
    if (page === "bitwa") offer = null; // formularz dopiero ze świeżymi kursami: odświeżenie skasowałoby wybrane typy
    if (!session) { forms(); return; }
    const keep = message;
    renderRanking();
    run(async () => {
      message = keep;
      const [list] = await Promise.all([api("GET", "friends"), loadMe(true)]); // świeże liczniki wyzwań i zaproszeń
      friends = list;
      if (page === "gracz") { const p = await api("GET", "players/" + encodeURIComponent(playerId)); if (p.id === playerId) profile = p; }
      else if (page === "bitwy") await reload();
      else if (page === "bitwa") offer = (await api("GET", "matches")).filter((m) => Battle.playable(m.odds));
      else if (page === "gracze") feed = await getFeed(when);
      else ranking = await api("GET", "ranking?period=" + period);
    }).then(celebrate);
  }
  function invite(code) { if (!session) { inviteCode = code; mode = "join"; } }

  try { session = JSON.parse(localStorage.getItem(KEY)); } catch (e) { console.error(e); }
  addEventListener("storage", (e) => { if (e.key === KEY) { session = JSON.parse(e.newValue); forget(); ui.reset(); account(); Nav.route(); } });
  account();
  return { show, showRanking, fill: (legs) => ui.fill(legs), draft: () => ui.draft(), invite, reset, loggedIn: () => Boolean(session) };
})();
