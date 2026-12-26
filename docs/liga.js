"use strict";
// Tryb „Liga” i zakładka „Ranking”: konta, kupony za 1 punkt i ranking. Zasad pilnuje serwer, tu jest tylko wygląd.
const Liga = (() => {
  const KEY = "football-picks:sesja:v1";
  let session = null, me = null, mode = "login", message = "", busy = false, inviteCode = "", inviteLink = "";
  let ranking = null, period = "season", sort = "profit";
  let page = "ranking", playerId = null, profile = null, feed = null, when = "today"; // co widać w zakładce „Ranking”
  let place = "view-liga"; // gdzie pokazać logowanie: przy meczach albo w rankingu
  const pts = (x) => (x > 0 ? "+" : "") + num(x, 2) + " pkt";

  function save(s) {
    session = s;
    try { s ? localStorage.setItem(KEY, JSON.stringify(s)) : localStorage.removeItem(KEY); } catch (e) { console.error(e); }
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
    root: () => $("view-liga"), stake: false, active: () => Boolean(session),
    async load() {
      me ??= await api("GET", "me");
      const [m, coupons] = await Promise.all([api("GET", "matches"), api("GET", "coupons")]);
      const matches = m.map((x) => ({ ...x, picks: Object.fromEntries(Object.keys(x.odds).map((s) => [s, { odds: x.odds[s], prob: x.probs[s] }])) }));
      return { matches, coupons, note: "Każdy kupon kosztuje 1 punkt, bez względu na liczbę typów. Kursy są odświeżane raz dziennie, rano." };
    },
    place: (legs) => api("POST", "coupons", body(legs)),
    change: (c, legs) => api("PUT", "coupons/" + c.id, body(legs)),
    cancel: (c) => api("DELETE", "coupons/" + c.id),
    onError: signedOut,
    win: (stake, legs) => pts(Coupon.totalOdds(legs) - 1),
    stakeText: () => "1 pkt",
    outcome: (c) => (c.profit === null ? `Możliwy zysk: ${pts(Coupon.totalOdds(c.legs) - 1)}` : `Wynik: ${pts(c.profit)}`),
    foot: "Cały kupon możesz zmienić albo anulować do 10 minut przed pierwszym meczem. Twoje kupony widzą inni gracze ligi.",
  });
  const body = (legs) => ({ legs: legs.map((l) => ({ match_id: l.id, sel: l.sel, odds: l.odds })) });

  function field(label, name, attrs) {
    return el("div", {}, el("label", { for: "liga-" + name }, label), el("input", { id: "liga-" + name, name, required: "", ...attrs }));
  }

  function forms() {
    $(place === "view-liga" ? "view-ranking" : "view-liga").replaceChildren(); // formularz tylko w jednym miejscu
    const join = mode === "join";
    const code = join ? field("Kod zaproszenia", "code", { autocomplete: "off", minlength: 10, value: inviteCode }) : null;
    const form = el("form", { class: "card narrow" },
      el("h2", {}, join ? "Dołącz do ligi" : "Zaloguj się"), code,
      join ? field("Nick (widoczny w rankingu)", "nick", { autocomplete: "nickname", minlength: 3, maxlength: 20 }) : null,
      field("E-mail", "email", { type: "email", autocomplete: "email" }),
      field(join ? "Hasło (min. 8 znaków)" : "Hasło", "password", { type: "password", autocomplete: join ? "new-password" : "current-password", ...(join && { minlength: 8, maxlength: 72 }) }),
      message ? notice(message) : null,
      el("button", { class: "primary" }, join ? "Załóż konto" : "Zaloguj"),
      button(join ? "Mam już konto" : "Mam zaproszenie", () => { mode = join ? "login" : "join"; message = ""; forms(); }));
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
      if (session) { Nav.setMode("liga"); Nav.route(); return; }
      forms();
      for (const n of ["nick", "email"]) if (v[n] && $("liga-" + n)) $("liga-" + n).value = v[n]; // nie każ wpisywać od nowa
    };
    $(place).replaceChildren(form, el("p", { class: "muted" }, "Liga znajomych: typujesz za punkty, bez pieniędzy i nagród. Konto założysz tylko z zaproszeniem. Twój nick i kupony widzą inni gracze."));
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
    return couponCard(c, { copy: !mine, note: c.profit === null ? `Możliwy zysk: ${pts(Coupon.totalOdds(c.legs) - 1)}` : `Wynik: ${pts(c.profit)}`,
      title: withNick ? [el("a", { href: "#gracz/" + c.player_id }, nick({ ...c, me: mine })), el("span", { class: "muted" }, " · " + odds)] : odds });
  }
  function profileView() {
    const p = profile, open = p.coupons.filter((c) => c.status === "open"), done = p.coupons.filter((c) => c.status !== "open");
    const list = (title, items) => (items.length ? [el("h2", {}, title), el("div", { class: "cards" }, items.map((c) => playerCoupon(c, false)))] : []);
    return [
      el("p", {}, el("a", { href: "#gracze" }, "← Kupony graczy")),
      el("h2", { class: "nick" }, nick(p)),
      el("p", { class: "muted" }, p.is_model ? "Nasz model. Codziennie rano stawia jeden kupon o kursie około 2,0." : `W lidze od ${day(localDay(p.joined))}`),
      el("div", { class: "tiles" }, tile("Zysk", pts(p.profit), "od początku"), tile("Skuteczność", pct(p.settled ? p.won / p.settled : null), `${p.won} z ${p.settled} rozliczonych`),
        tile("W grze", String(p.open)), tile("Najlepszy kupon", p.best === null ? "–" : pts(p.best))),
      ...(p.coupons.length ? [...list("W grze", open), ...list("Rozliczone", done)] : [empty("Brak kuponów", "Ten gracz jeszcze nic nie postawił.")])];
  }

  function rankingView() {
    const min = ranking.min_for_roi, byRoi = sort === "roi";
    const rows = byRoi ? [...ranking.players].sort((a, b) => b.roi_ranked - a.roi_ranked || (a.roi_ranked ? b.roi - a.roi : b.settled - a.settled)) : ranking.players;
    return [
      switcher([["week", "Ten tydzień"], ["season", "Sezon"]], period, (k) => run(async () => { const r = await api("GET", "ranking?period=" + k); ranking = r; period = k; }, "p-" + k), "p-"),
      switcher([["profit", "Według zysku"], ["roi", "Według ROI"]], sort, (k) => { sort = k; renderRanking("s-" + k); }, "s-"),
      table(["Gracz", "Zysk", "ROI", "Skuteczność", "Kuponów"], rows.map((r, i) => ({ main: r.me, cells: [
        el("a", { href: "#gracz/" + r.id }, `${byRoi && !r.roi_ranked ? "–" : i + 1 + "."} ${nick(r)}`),
        num(r.profit, 2), r.roi_ranked ? pct(r.roi, true) : `${r.settled}/${min}`, pct(r.hit), String(r.settled)] }))),
      el("p", { class: "muted" }, `Od ${day(ranking.since)}, według ostatniego meczu kuponu. Kupon to 1 punkt; zwroty się nie liczą. ROI pokazujemy od ${min} rozliczonych kuponów. Model (AI) stawia jeden kupon dziennie o kursie około 2,0. Kliknij gracza, żeby zobaczyć jego profil i kupony.`)];
  }

  function inviteBox() {
    if (!me.is_admin) return null;
    const box = el("details", inviteLink ? { open: "" } : {}, el("summary", {}, "Zaproś znajomego"),
      button("Utwórz link", () => run(async () => { inviteLink = location.origin + location.pathname + "#liga/" + (await api("POST", "invites")).code; }, "copy"), { "data-key": "invite" }));
    if (inviteLink) {
      const input = el("input", { readonly: "", value: inviteLink, "aria-label": "Link z zaproszeniem" });
      const copy = button("Kopiuj", async () => { try { await navigator.clipboard.writeText(inviteLink); copy.textContent = "Skopiowano"; } catch { input.select(); } }, { "data-key": "copy" });
      box.append(input, copy, el("p", { class: "muted" }, "Link działa raz i przez 7 dni. Wyślij go tylko tej osobie."));
    }
    return box;
  }

  function renderRanking(focus) {
    if (!session) return;
    $("view-ranking").replaceChildren(...[
      me && el("div", { class: "top" }, el("span", {}, "Grasz jako ", el("strong", {}, me.nick)), button("Wyloguj", logout)),
      me && page === "ranking" && inviteBox(),
      page !== "gracz" && el("div", { class: "filters" }, [["ranking", "Tabela"], ["gracze", "Kupony graczy"]].map(([k, n]) => el("a", { class: "pill", href: "#" + k, "aria-current": k === page ? "page" : null }, n))),
      message && notice(message),
      ...(me && { ranking, gracze: feed, gracz: profile }[page] ? { ranking: rankingView, gracze: feedView, gracz: profileView }[page]() : message ? [button("Spróbuj ponownie", () => showRanking(page, playerId))] : [empty("Wczytuję…", "Pierwsze połączenie może potrwać kilka sekund.")])].filter(Boolean));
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
    save(null); me = null; inviteLink = ""; message = ""; ranking = feed = profile = null; ui.reset(); forms();
  }

  // Serwer pytamy dopiero po wejściu w ligę.
  function show(tab) {
    place = "view-liga"; message = "";
    if (session) ui.show(tab); else forms();
  }
  function showRanking(name = "ranking", id = null) {
    place = "view-ranking"; message = "";
    if (name !== page || id !== playerId) profile = null;
    page = name; playerId = id;
    if (!session) { forms(); return; }
    renderRanking();
    run(async () => {
      me ??= await api("GET", "me");
      if (page === "gracz") { const p = await api("GET", "players/" + encodeURIComponent(playerId)); if (p.id === playerId) profile = p; }
      else if (page === "gracze") feed = await api("GET", "feed?when=" + when);
      else ranking = await api("GET", "ranking?period=" + period);
    });
  }
  function invite(code) { if (!session) { inviteCode = code; mode = "join"; } }

  try { session = JSON.parse(localStorage.getItem(KEY)); } catch (e) { console.error(e); }
  addEventListener("storage", (e) => { if (e.key === KEY) { session = JSON.parse(e.newValue); me = ranking = feed = profile = null; ui.reset(); Nav.route(); } });
  return { show, showRanking, fill: (legs) => ui.fill(legs), invite, loggedIn: () => Boolean(session) };
})();
