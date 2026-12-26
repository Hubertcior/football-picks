"use strict";
// Zakładka „Liga”: konta, typy za 1 punkt i ranking. Zasad pilnuje serwer, tu jest tylko wygląd.
const Liga = (() => {
  const KEY = "football-picks:sesja:v1";
  let session = null, me = null, tab = "typuj", mode = "login", message = "", busy = false, next = null, inviteCode = "", inviteLink = "";
  let matches = [], picks = [], ranking = null, period = "season", sort = "profit", league = "all";
  const root = () => $("view-liga");
  const pts = (x) => (x > 0 ? "+" : "") + num(x, 2) + " pkt";

  class ApiError extends Error { constructor(status, text) { super(text); this.status = status; } }
  function save(s) {
    session = s;
    try { s ? localStorage.setItem(KEY, JSON.stringify(s)) : localStorage.removeItem(KEY); } catch (e) { console.error(e); }
  }

  async function auth(grant, body) {
    let r;
    try { r = await fetch(`${LIGA.supabase}/auth/v1/token?grant_type=${grant}`, { method: "POST", headers: { apikey: LIGA.key, "Content-Type": "application/json" }, body: JSON.stringify(body) }); }
    catch { throw new ApiError(0, "Brak połączenia. Spróbuj ponownie."); }
    if (r.status === 429) throw new ApiError(429, "Za dużo prób. Odczekaj chwilę.");
    if (r.status >= 500) throw new ApiError(r.status, "Logowanie chwilowo nie działa. Spróbuj za chwilę.");
    if (!r.ok) throw new ApiError(401, "Zły e-mail lub hasło.");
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
    catch (e) { throw e instanceof ApiError ? e : new ApiError(0, "Brak połączenia. Spróbuj ponownie."); }
    if (r.status === 204) return null;
    const data = await r.json().catch(() => null);
    if (!r.ok) throw new ApiError(r.status, typeof data?.detail === "string" ? data.detail : r.status === 422 ? "Sprawdź wpisane dane." : "Serwer ligi chwilowo nie działa.");
    return data;
  }

  // Wykonuje akcję i pokazuje błąd. W trakcie innej akcji zmiana zakładki czeka, a kliknięcie typu przepada.
  async function act(fn, focus, wait = false) {
    if (busy) { if (wait) next = [fn, focus]; return; }
    busy = true; message = ""; root().setAttribute("aria-busy", "true");
    try { await fn(); }
    catch (e) {
      if (!(e instanceof ApiError)) console.error(e);
      message = e instanceof ApiError ? e.message : "Coś poszło nie tak. Odśwież stronę.";
      if (session && (e.status === 401 || e.status === 403) && !(me && e.status === 403)) { save(null); me = null; }
    }
    busy = false; root().removeAttribute("aria-busy");
    render(focus);
    if (next) { const [f, x] = next; next = null; if (session) await act(f, x); }
  }

  async function open(to = tab) {
    me ??= await api("GET", "me");
    if (to === "typuj") matches = await api("GET", "matches");
    if (to === "moje") picks = await api("GET", "picks");
    if (to === "ranking") ranking = await api("GET", "ranking?period=" + period);
    tab = to;
  }

  function field(label, name, attrs) {
    return el("div", {}, el("label", { for: "liga-" + name }, label), el("input", { id: "liga-" + name, name, required: "", ...attrs }));
  }

  function forms() {
    const join = mode === "join";
    const code = join ? field("Kod zaproszenia", "code", { autocomplete: "off", minlength: 10, value: inviteCode }) : null;
    const form = el("form", { class: "card narrow" },
      el("h2", {}, join ? "Dołącz do ligi" : "Zaloguj się"), code,
      join ? field("Nick (widoczny w rankingu)", "nick", { autocomplete: "nickname", minlength: 3, maxlength: 20 }) : null,
      field("E-mail", "email", { type: "email", autocomplete: "email" }),
      field(join ? "Hasło (min. 8 znaków)" : "Hasło", "password", { type: "password", autocomplete: join ? "new-password" : "current-password", ...(join && { minlength: 8, maxlength: 72 }) }),
      message ? notice(message) : null,
      el("button", { class: "primary" }, join ? "Załóż konto" : "Zaloguj"),
      button(join ? "Mam już konto" : "Mam zaproszenie", () => { mode = join ? "login" : "join"; message = ""; render(); }));
    form.onsubmit = async (e) => {
      e.preventDefault();
      const v = Object.fromEntries(new FormData(form)); v.email = v.email.trim(); if (join) { v.nick = v.nick.trim(); v.code = v.code.trim(); inviteCode = v.code; }
      await act(async () => {
        if (join) { await api("POST", "register", v, true); inviteCode = ""; mode = "login"; history.replaceState(null, "", "#liga"); }
        await auth("password", { email: v.email, password: v.password });
        await open("typuj");
      });
      if (!session) for (const n of ["nick", "email"]) if (v[n] && $("liga-" + n)) $("liga-" + n).value = v[n]; // nie każ wpisywać od nowa
    };
    return [form, el("p", { class: "muted" }, "Liga znajomych: typujesz za punkty, bez pieniędzy i nagród. Konto założysz tylko z zaproszeniem.")];
  }

  const MARKET = (s) => (s === "o" || s === "u" ? "ou" : "1x2");
  function pickButton(m, sel, best) {
    const mine = m.mine[MARKET(sel)], on = mine?.sel === sel, key = `${m.id}|${sel}`;
    const b = button("", () => act(async () => {
      if (on) await api("DELETE", `picks?match_id=${encodeURIComponent(m.id)}&market=${MARKET(sel)}`);
      else await api("PUT", "picks", { match_id: m.id, sel });
      matches = await api("GET", "matches");
    }, key), { class: best ? "bet best" : "bet", "aria-pressed": String(on), "data-key": key });
    b.append(el("span", {}, pickLabel(m, sel), el("small", {}, on ? "Twój typ, stawka 1 pkt" : `szansa wg modelu ${pct(m.probs[sel])}`)), el("b", {}, num(on ? mine.odds : m.odds[sel])));
    return b;
  }

  const expanded = new Set();
  function match(m) {
    const more = el("details", expanded.has(m.id) || Object.values(m.mine).some((p) => p.sel !== m.best) ? { open: "" } : {}, el("summary", {}, "Inne typy"),
      el("div", { class: "bets" }, ["h", "d", "a", "o", "u"].filter((s) => s !== m.best).map((s) => pickButton(m, s, false))));
    more.ontoggle = () => (more.open ? expanded.add(m.id) : expanded.delete(m.id));
    return el("article", { class: "card" }, el("div", { class: "match" }, `${m.home} – ${m.away}`),
      el("div", { class: "muted" }, `${m.league_name} · ${time(m.kickoff, { hour: "2-digit", minute: "2-digit" })}`),
      el("div", { class: "muted hint" }, "Najlepiej dopasowany typ"), pickButton(m, m.best, true), more);
  }

  function pickView() {
    const all = matches.filter((m) => new Date(m.kickoff) > new Date());
    if (!all.length) return [empty("Brak meczów do typowania", "Nowe mecze pojawią się po porannej aktualizacji.")];
    const leagues = [...new Map(all.map((m) => [m.league, m.league_name]))];
    if (!leagues.some(([k]) => k === league)) league = "all";
    const list = all.filter((m) => league === "all" || m.league === league);
    return [el("p", { class: "muted" }, "Kliknięcie od razu zapisuje typ po widocznym kursie, za 1 punkt. Do rozpoczęcia meczu możesz go zmienić albo usunąć ponownym kliknięciem."),
      el("div", { class: "filters" }, [["all", "Wszystkie"], ...leagues].map(([k, n]) => button(n, () => { league = k; render("lg-" + k); }, { "aria-pressed": String(league === k), "data-key": "lg-" + k }))),
      ...[...new Set(list.map((m) => localDay(m.kickoff)))].flatMap((d) => [el("h2", {}, day(d)), el("div", { class: "cards" }, list.filter((m) => localDay(m.kickoff) === d).map(match))])];
  }

  function mineView() {
    if (!picks.length) return [empty("Nie masz jeszcze typów", "Wybierz mecz w zakładce Typuj.")];
    return [el("div", { class: "cards" }, picks.map((p) => el("article", { class: "card" },
      el("div", { class: "top" }, el("span", { class: "match" }, `${p.home} – ${p.away}`, p.score ? ` ${p.score}` : ""), status(p.status)),
      el("div", { class: "muted" }, `${p.league_name} · ${time(p.kickoff, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}`),
      el("div", { class: "pick" }, el("span", {}, `${pickLabel(p, p.sel)} · kurs ${num(p.odds)}`), el("b", {}, p.profit === null ? "" : pts(p.profit))))))];
  }

  function rankingView() {
    const min = ranking.min_for_roi, byRoi = sort === "roi";
    const rows = byRoi ? [...ranking.players].sort((a, b) => b.roi_ranked - a.roi_ranked || (a.roi_ranked ? b.roi - a.roi : b.settled - a.settled)) : ranking.players;
    const switcher = (items, value, set, prefix) => el("div", { class: "filters" }, items.map(([k, n]) => button(n, () => set(k), { "aria-pressed": String(k === value), "data-key": prefix + k })));
    return [
      switcher([["week", "Ten tydzień"], ["season", "Sezon"]], period, (k) => act(async () => { const r = await api("GET", "ranking?period=" + k); ranking = r; period = k; }, "p-" + k, true), "p-"),
      switcher([["profit", "Według zysku"], ["roi", "Według ROI"]], sort, (k) => { sort = k; render("s-" + k); }, "s-"),
      table(["Gracz", "Zysk", "ROI", "Skuteczność", "Typów"], rows.map((r, i) => ({ main: r.me, cells: [
        `${byRoi && !r.roi_ranked ? "–" : i + 1 + "."} ${r.nick}${r.me ? " (Ty)" : ""}${r.is_model && r.nick !== "Model" ? " (model)" : ""}`,
        num(r.profit, 2), r.roi_ranked ? pct(r.roi, true) : `${r.settled}/${min}`, pct(r.hit), String(r.settled)] }))),
      el("p", { class: "muted" }, `Od ${day(ranking.since)}, według daty meczu. Liczą się rozliczone typy, bez zwrotów. ROI pokazujemy od ${min} rozliczonych typów. Konto Model typuje każdy mecz podpowiedzią „najlepiej dopasowany typ”.`)];
  }

  function inviteBox() {
    if (!me.is_admin) return null;
    const box = el("details", inviteLink ? { open: "" } : {}, el("summary", {}, "Zaproś znajomego"),
      button("Utwórz link", () => act(async () => { inviteLink = location.origin + location.pathname + "#liga/" + (await api("POST", "invites")).code; }, "copy"), { "data-key": "invite" }));
    if (inviteLink) {
      const input = el("input", { readonly: "", value: inviteLink, "aria-label": "Link z zaproszeniem" });
      const copy = button("Kopiuj", async () => { try { await navigator.clipboard.writeText(inviteLink); copy.textContent = "Skopiowano"; } catch { input.select(); } }, { "data-key": "copy" });
      box.append(input, copy, el("p", { class: "muted" }, "Link działa raz i przez 7 dni. Wyślij go tylko tej osobie."));
    }
    return box;
  }

  function render(focus) {
    let parts;
    if (!LIGA.api) parts = [empty("Liga jeszcze nie działa", "Serwer ligi nie jest podłączony.")];
    else if (!session) parts = forms();
    else if (!me) parts = message ? [notice(message), button("Spróbuj ponownie", () => act(() => open()))] : [empty("Wczytuję ligę…", "Pierwsze połączenie może potrwać kilka sekund.")];
    else parts = [
      el("div", { class: "top" }, el("span", {}, "Grasz jako ", el("strong", {}, me.nick)), button("Wyloguj", logout)),
      inviteBox(),
      el("div", { class: "filters" }, [["typuj", "Typuj"], ["moje", "Moje typy"], ["ranking", "Ranking"]].map(([k, n]) => button(n, () => act(() => open(k), "t-" + k, true), { "aria-pressed": String(tab === k), "data-key": "t-" + k }))),
      message ? el("div", { class: "float" }, notice(message)) : null,
      ...(tab === "typuj" ? pickView() : tab === "moje" ? mineView() : rankingView())];
    root().replaceChildren(...parts.filter(Boolean));
    if (focus) [...root().querySelectorAll("[data-key]")].find((n) => n.dataset.key === focus)?.focus({ preventScroll: true });
  }

  function logout() {
    fetch(`${LIGA.supabase}/auth/v1/logout?scope=local`, { method: "POST", headers: { apikey: LIGA.key, Authorization: "Bearer " + session.access } }).catch(() => {});
    save(null); me = null; inviteLink = ""; message = ""; matches = picks = []; ranking = null; tab = "typuj"; render();
  }

  // Serwer pytamy dopiero po wejściu w zakładkę.
  function enter() {
    const [view, code] = location.hash.slice(1).split("/");
    if (view !== "liga") return;
    if (code && !session) { inviteCode = code; mode = "join"; }
    render();
    if (LIGA.api && session) act(() => open());
  }
  try { session = JSON.parse(localStorage.getItem(KEY)); } catch (e) { console.error(e); }
  addEventListener("storage", (e) => { if (e.key === KEY) { session = JSON.parse(e.newValue); if (!session) me = null; render(); } });
  addEventListener("hashchange", enter);
  return { enter };
})();
Liga.enter();
