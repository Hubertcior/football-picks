"use strict";
// Cztery zakładki: Mecze, Moje kupony, Ranking, Model. Dwie pierwsze to ten sam ekran w dwóch trybach:
// „liga” (punkty, konto) i „prywatnie” (własna stawka, tylko ta przeglądarka).
const Nav = (() => {
  const KEY = "football-picks:tryb", MODEL = ["dzis", "historia", "statystyki", "backtest"], LEAGUE = ["ranking", "gracze", "gracz", "znajomi", "bitwy", "bitwa", "konto"];
  let mode = localStorage.getItem(KEY) ?? (Liga.loggedIn() ? "liga" : "prywatnie");

  function setMode(next) {
    mode = next;
    try { localStorage.setItem(KEY, next); } catch (e) { console.error(e); }
  }

  const decode = (x) => { try { return decodeURIComponent(x); } catch { return null; } }; // uszkodzony link: lista meczów
  function route() {
    const [name, code] = location.hash.slice(1).split("/"); // np. #liga/KOD, #gracz/ID
    if (name === "liga") { setMode("liga"); if (code) Liga.invite(code); } // zaproszenia: #liga/KOD
    if (name === "haslo" && code) { setMode("liga"); Liga.reset(code); }   // nowe hasło: #haslo/KOD
    if (name === "obstaw") setMode("prywatnie");                           // starsze linki i zakładki
    const matchId = name === "mecz" && code ? decode(code) : null;            // strona meczu: #mecz/ID
    const view = MODEL.includes(name) || name === "model" || name === "ai" ? "model" : name === "kupony" ? name : LEAGUE.includes(name) ? "ranking" : "mecze";
    const part = MODEL.includes(name) ? name : "dzis", game = view === "mecze" || view === "kupony";
    $("view-gra").hidden = $("tryb").hidden = !game; $("view-ranking").hidden = view !== "ranking"; $("view-model").hidden = view !== "model";
    $("view-liga").hidden = mode !== "liga"; $("view-obstaw").hidden = mode === "liga";
    for (const v of MODEL) $("view-" + v).hidden = v !== part;
    const mark = (links, target) => { for (const a of links) a.hash === "#" + target ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"); };
    mark(document.querySelectorAll("nav a"), name === "konto" ? "" : view);
    mark(document.querySelectorAll("#view-model .filters a"), part);
    for (const b of $("tryb").children) b.setAttribute("aria-pressed", String(b.dataset.mode === mode));
    scrollTo(0, 0);
    if (name === "ai") Profile.ready.then(() => { if (location.hash === "#ai") document.querySelector("#view-dzis .ai-coupon")?.scrollIntoView(); });
    if (view === "ranking") Liga.showRanking(name, code);
    else if (game) (mode === "liga" ? Liga : Bet).show(view === "kupony" ? "moje" : "mecze", matchId);
  }

  // Kupon do ligi, a bez konta albo w trybie prywatnym: do kuponów prywatnych.
  function copy(legs) {
    const league = Liga.loggedIn() && (mode === "liga" || LEAGUE.includes(location.hash.slice(1).split("/")[0]));
    setMode(league ? "liga" : "prywatnie");
    (league ? Liga : Bet).fill(legs);
    go("mecze");
  }

  const go = (view) => { if (location.hash === "#" + view) route(); else location.hash = view; };
  for (const b of $("tryb").children) b.onclick = () => {
    setMode(b.dataset.mode);
    history.replaceState(null, "", /^#(kupony$|mecz\/)/.test(location.hash) ? location.hash : "#mecze");
    route();
  };
  addEventListener("hashchange", route);
  // Aplikacja z ekranu telefonu nie ma przycisku odświeżania. Po dłuższej przerwie wczytujemy ją od nowa,
  // chyba że ktoś jest w trakcie układania kuponu albo wypełnia formularz.
  let hiddenAt = null;
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) { hiddenAt = Date.now(); return; }
    const draft = Liga.draft() || Bet.draft() || [...document.querySelectorAll("form input")].some((i) => i.value);
    if (hiddenAt && Date.now() - hiddenAt > 30 * 60e3 && !draft) location.reload();
  });
  return { go, route, setMode, copy };
})();
Nav.route();
