"use strict";
// Tryb „Liga” i zakładka „Ranking”: konta, kupony za 1 punkt i ranking. Zasad pilnuje serwer, tu jest tylko wygląd.
const Liga = (() => {
  const KEY = "football-picks:sesja:v1";
  let session = null, me = null, mode = "login", message = "", busy = false, inviteCode = "", resetCode = "", resetLink = null, inviteLink = "", inviteOpen = false;
  let ranking = null, period = "season";
  let page = "ranking", playerId = null, profile = null, feed = null, when = "today"; // co widać w zakładce „Ranking”
  let place = "view-liga"; // gdzie pokazać logowanie: przy meczach albo w rankingu
  const pts = (x) => (x > 0 ? "+" : "") + num(x, 2) + " pkt";

  function save(s) {
    session = s && { nick: session?.nick, ...s };
    try { s ? localStorage.setItem(KEY, JSON.stringify(s)) : localStorage.removeItem(KEY); } catch (e) { console.error(e); }
    account();
  }
  // Prawy górny róg: logowanie albo własny profil.
  function account() {
    const a = $("konto"), name = session?.nick;
    a.classList.toggle("primary", !session);
    a.replaceChildren(...(!session ? ["Zaloguj się"] : name ? [Kits.player(name, [...name][0].toUpperCase()), el("span", {}, name)] : ["Mój profil"]));
    if (name) a.setAttribute("aria-label", `Mój profil: ${name}`); else a.removeAttribute("aria-label");
  }
  async function loadMe() {
    if (me) return;
    me = await api("GET", "me");
    if (session.nick !== me.nick) save({ ...session, nick: me.nick });
  }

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
    save(null); me = ranking = feed = profile = null; message = e.message; ui.reset(); forms();
    return true;
  }

  const ui = createBetting({
    root: () => $("view-liga"), stake: false, name: "liga", profit: (c) => c.profit, money: (x) => pts(x), home, active: () => Boolean(session),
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
    $(place).replaceChildren(form, el("p", { class: "muted" }, "Liga znajomych: typujesz za punkty, bez pieniędzy i nagród. Konto założysz tylko z zaproszeniem. Twój nick i kupony widzą inni gracze."));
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

  // Kupony wszystkich graczy: na dziś, na jutro albo ostatnie 100.
  function feedView() {
    return [
      switcher([["today", "Dziś"], ["tomorrow", "Jutro"], ["all", "Wszystkie"]], when, (k) => run(async () => { feed = await api("GET", "feed?when=" + k); when = k; }, "w-" + k), "w-"),
      feed.length ? el("div", { class: "cards" }, feed.map((c) => playerCoupon(c, true)))
        : empty("Nikt jeszcze nic nie postawił", when === "all" ? "Kupony graczy pojawią się tutaj." : "Sprawdź „Wszystkie” albo postaw pierwszy kupon.")];
  }
  function playerCoupon(c, withNick) {
    const mine = c.nick === me.nick, odds = `kurs ${num(Coupon.totalOdds(c.legs))}`;
    return couponCard(c, { copy: !mine, note: Profile.couponNote(c),
      title: withNick ? [el("a", { href: "#gracz/" + c.player_id }, nick({ ...c, me: mine })), el("span", { class: "muted" }, ", " + odds)] : odds });
  }
  const profileView = () => [el("p", {}, el("a", { href: "#gracze" }, "Wróć do kuponów graczy")), ...Profile.view(profile), resetBox()].filter(Boolean);

  // Wynik gracza: współczynnik od 20 kuponów, wcześniej punkty.
  const score = (r) => (r.roi_ranked ? pct(r.roi, true) : pts(r.profit));
  function myCard(rows) {
    const s = Coupon.standing(rows), min = ranking.min_for_roi;
    if (!s) return el("div", { class: "mycard" }, Kits.player(me.nick, "?"), el("div", {}, el("strong", {}, "Jeszcze bez miejsca"), el("p", {}, "Dostaniesz numer po pierwszym rozliczonym kuponie z tego okresu.")), el("a", { class: "pill", href: "#mecze" }, "Wybierz mecz"));
    const next = s.ahead ? `Przed Tobą: ${s.ahead.nick} (${score(s.ahead)}).` : "Prowadzisz w lidze.";
    return el("a", { class: "mycard", href: "#gracz/" + me.id }, Kits.player(me.nick, String(s.place)),
      el("div", {}, el("strong", {}, `${s.place}. miejsce z ${s.of}`), el("p", {}, next + (s.me.roi_ranked ? "" : ` Masz ${s.me.settled} z ${min} kuponów potrzebnych do współczynnika.`))), el("b", { class: "big" }, score(s.me)));
  }
  function rankingView() {
    const min = ranking.min_for_roi, rows = Coupon.rank(ranking.players), ai = rows.filter((r) => r.is_model), people = rows.filter((r) => !r.is_model).map((r, i) => ({ ...r, place: i + 1 }));
    const podium = people.length >= 3 && people[2].settled ? people.slice(0, 3) : [];
    const hits = (r) => (r.settled ? `trafione ${Math.round(r.hit * r.settled)} z ${r.settled}` : "bez rozliczonych kuponów");
    const row = (r) => el("li", {}, el("a", { class: r.me ? "rank me" : "rank", href: "#gracz/" + r.id }, Kits.player(r.nick, r.is_model ? "AI" : r.settled ? String(r.place) : "–", r.is_model),
      el("span", { class: "rank-name" }, el("strong", {}, nick(r)), el("small", {}, hits(r))),
      el("span", { class: "rank-score" }, el("b", {}, r.settled ? score(r) : "–"), el("small", {}, r.roi_ranked ? pts(r.profit) : `${r.settled} z ${min} kuponów`))));
    return [
      myCard(rows),
      switcher([["week", "Ten tydzień"], ["season", "Sezon"]], period, (k) => run(async () => { const r = await api("GET", "ranking?period=" + k); ranking = r; period = k; }, "p-" + k), "p-"),
      podium.length ? el("ol", { class: "podium" }, podium.map((r) => el("li", { class: "p" + r.place }, el("a", { href: "#gracz/" + r.id }, Kits.player(r.nick, String(r.place)), el("strong", {}, nick(r)), el("span", { class: "step" }, el("b", {}, score(r)), el("small", {}, hits(r))))))) : null,
      el("ol", { class: "ranks" }, [...ai, ...people.slice(podium.length)].map(row)),
      el("details", { class: "card" }, el("summary", {}, "Jak liczymy ranking"),
        el("p", {}, "Trafiony kupon z kursem 2,50 daje +1,50 pkt, a każdy przegrany −1 pkt."),
        el("p", {}, `Procent to współczynnik: punkty podzielone przez liczbę kuponów. Samo stawianie wielu kuponów nic nie daje. Współczynnik liczy się od ${min} rozliczonych kuponów; wcześniej gracz jest niżej, a o kolejności decydują punkty.`),
        el("p", {}, `AI to punkt odniesienia, więc stoi na górze listy bez numeru. Okres od ${day(ranking.since)}, według ostatniego meczu kuponu; zwroty się nie liczą.`))].filter(Boolean);
  }

  function inviteBox() {
    if (!me.is_admin) return null;
    const box = el("details", inviteOpen ? { open: "" } : {}, el("summary", {}, "Zaproś znajomego"),
      button("Utwórz link", () => run(async () => { inviteLink = location.origin + location.pathname + "#liga/" + (await api("POST", "invites")).code; }, "copy"), { "data-key": "invite" }));
    box.ontoggle = () => { if (box.isConnected) inviteOpen = box.open; }; // odświeżenie rankingu nie zamyka okienka
    if (inviteLink) {
      box.append(...linkBox(inviteLink, "Link z zaproszeniem", "Link działa raz i przez 7 dni. Wyślij go tylko tej osobie."));
    }
    return box;
  }

  function renderRanking(focus) {
    if (!session) return;
    $("view-ranking").replaceChildren(...[
      page !== "gracz" && el("div", { class: "switch" }, [["ranking", "Tabela"], ["gracze", "Kupony graczy"]].map(([k, n]) => el("a", { href: "#" + k, "aria-current": k === page ? "page" : null }, n))),
      message && notice(message),
      ...(me && { ranking, gracze: feed, gracz: profile }[page] ? { ranking: rankingView, gracze: feedView, gracz: profileView }[page]() : message ? [button("Spróbuj ponownie", () => showRanking(page, playerId))] : [empty("Wczytuję…", "Pierwsze połączenie może potrwać kilka sekund.")]),
      me && page === "ranking" && inviteBox(),
      me && page !== "gracze" && el("div", { class: "account" }, el("span", {}, `Grasz jako ${me.nick}`), button("Wyloguj", logout))].filter(Boolean));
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

  function logout() {
    fetch(`${LIGA.supabase}/auth/v1/logout?scope=local`, { method: "POST", headers: { apikey: LIGA.key, Authorization: "Bearer " + session.access } }).catch(() => {});
    save(null); me = null; inviteLink = ""; resetLink = null; message = ""; ranking = feed = profile = null; ui.reset(); forms();
  }

  // Serwer pytamy dopiero po wejściu w ligę.
  function show(tab) {
    place = "view-liga"; message = "";
    if (session) ui.show(tab); else forms();
  }
  function showRanking(name = "ranking", id = null) {
    place = "view-ranking"; message = "";
    if (name === "konto" && session) { // własny profil; jego adres znamy dopiero po odpowiedzi serwera
      page = "gracz"; playerId = profile = null; renderRanking();
      run(async () => { await loadMe(); if (location.hash === "#konto") location.replace("#gracz/" + me.id); });
      return;
    }
    if (name !== page || id !== playerId) profile = null;
    page = name; playerId = id;
    if (!session) { forms(); return; }
    renderRanking();
    run(async () => {
      await loadMe();
      if (page === "gracz") { const p = await api("GET", "players/" + encodeURIComponent(playerId)); if (p.id === playerId) profile = p; }
      else if (page === "gracze") feed = await api("GET", "feed?when=" + when);
      else ranking = await api("GET", "ranking?period=" + period);
    });
  }
  function invite(code) { if (!session) { inviteCode = code; mode = "join"; } }

  try { session = JSON.parse(localStorage.getItem(KEY)); } catch (e) { console.error(e); }
  addEventListener("storage", (e) => { if (e.key === KEY) { session = JSON.parse(e.newValue); me = ranking = feed = profile = null; ui.reset(); account(); Nav.route(); } });
  account();
  return { show, showRanking, fill: (legs) => ui.fill(legs), draft: () => ui.draft(), invite, reset, loggedIn: () => Boolean(session) };
})();
