"use strict";
// Bitwy: wygląd wyzwania i wyniku. Zasad i punktów pilnuje serwer, dane i zapytania są w liga.js.
const Battle = (() => {
  const MAX = 5, pts = (x) => `${num(x)} pkt`;
  const PARTS = [["result", "Kto wygra", ["h", "d", "a"]], ["goals", "Ile padnie goli", null], ["both", "Czy obie drużyny strzelą", ["by", "bn"]]];
  const lines = (odds) => Object.keys(odds).filter((s) => Coupon.goalLine(s) !== null && s[0] === "o" && odds[s.replace("o", "u")]).sort((a, b) => Coupon.goalLine(a) - Coupon.goalLine(b));
  const playable = (odds) => ["h", "d", "a", "by", "bn"].every((s) => odds[s]) && lines(odds).length > 0;
  const short = (m, sel) => ({ h: m.home, d: "Remis", a: m.away, by: "Tak", bn: "Nie" }[sel] ?? `${sel[0] === "o" ? "Powyżej" : "Poniżej"} ${num(Coupon.goalLine(sel), 1)}`);
  const versus = (m, middle) => { // drużyny jak na karcie meczu
    const [h, a] = Kits.pair(m.home, m.away), side = (k, n) => el("div", { class: "side" }, Kits.shirt(k), el("strong", {}, n));
    return el("div", { class: "teams" }, side(h, m.home), el("div", { class: "when" }, middle), side(a, m.away));
  };
  const kickoff = (m) => [el("b", {}, time(m.kickoff, { hour: "2-digit", minute: "2-digit" })), el("span", {}, time(m.kickoff, { weekday: "short", day: "numeric", month: "short" }))];

  // Formularz wyzwania (z wyborem znajomych) albo odpowiedzi. Sam się przerysowuje; send(typy, rywale) zwraca obietnicę.
  function form({ match: m, odds, friends = null, rivals = [], by = "", start = {}, text, send, back }) {
    const box = el("section", { class: "duel" }), all = lines(odds), pick = { result: null, goals: null, both: null, guess: [1, 1], ...start }, chosen = new Set(rivals);
    let line = Math.max(all.indexOf(pick.goals?.replace("u", "o") ?? "o"), 0), hint = "";
    const choice = (part, sel) => {
      const b = button("", () => { pick[part] = pick[part] === sel ? null : sel; hint = ""; paint(sel); }, { class: "bet res", "aria-pressed": String(pick[part] === sel), "data-key": sel });
      b.append(el("span", {}, short(m, sel)), el("b", {}, num(odds[sel])));
      return b;
    };
    const step = (i, name) => {
      const move = (d, sign, word) => button(sign, () => { pick.guess[i] = Math.min(15, Math.max(0, pick.guess[i] + d)); paint(`g${i}${d}`); }, { "aria-label": `${name}: ${word}`, "data-key": `g${i}${d}` });
      return el("div", { class: "goals" }, el("span", {}, name), el("div", {}, move(-1, "−", "mniej goli"), el("b", { class: "big", "aria-live": "polite" }, String(pick.guess[i])), move(1, "+", "więcej goli")));
    };
    function paint(focus) {
      const range = el("input", { type: "range", min: 0, max: all.length - 1, step: 1, id: "linia-bitwy", "aria-label": "Linia goli", "data-key": "linia" });
      const pair = el("div", { class: "bets two" }), show = () => { pair.replaceChildren(choice("goals", all[line]), choice("goals", all[line].replace("o", "u"))); range.setAttribute("aria-valuetext", num(Coupon.goalLine(all[line]), 1)); };
      range.value = line;
      range.oninput = () => { line = Number(range.value); const side = pick.goals?.[0]; if (side) pick.goals = all[line].replace("o", side); show(); total(); }; // wybór przesuwa się razem z linią
      show();
      const sum = el("b", { class: "big" }), total = () => { sum.textContent = pts(PARTS.reduce((s, [k]) => s + (pick[k] ? odds[pick[k]] : 0), 0)); };
      total();
      const go = button(text, () => {
        const missing = [friends && !chosen.size ? "komu rzucasz wyzwanie" : null, ...PARTS.map(([k, title]) => (pick[k] ? null : title.toLowerCase()))].filter(Boolean);
        if (missing.length) { hint = `Wybierz jeszcze: ${missing.join(", ")}.`; paint("send"); return; }
        send({ ...pick }, [...chosen], PARTS.reduce((s, [k]) => s + odds[pick[k]], 0));
      }, { class: "primary", "data-key": "send" });
      box.replaceChildren(...[
        el("div", { class: "card" }, versus(m, kickoff(m)), by ? el("p", { class: "duel-by" }, `Wyzywa Cię ${by}.`) : null),
        friends ? el("div", { class: "card" }, el("h2", {}, "Kogo wyzywasz"), el("div", { class: "filters rivals" }, friends.map((f) => {
          const b = button("", () => { chosen.has(f.id) ? chosen.delete(f.id) : chosen.size < MAX && chosen.add(f.id); hint = !chosen.has(f.id) && chosen.size === MAX ? `W bitwie może być najwyżej ${MAX} rywali.` : ""; paint("f" + f.id); }, { "aria-pressed": String(chosen.has(f.id)), "data-key": "f" + f.id });
          b.append(Kits.player(f.nick, [...f.nick][0].toUpperCase()), el("span", {}, f.nick));
          return b;
        }))) : null,
        el("div", { class: "card" }, el("h2", {}, "Twoje typy"), el("p", { class: "muted" }, "Trafiony typ daje tyle punktów, ile wynosi jego kurs. Nietrafiony daje 0."),
          PARTS.map(([part, title, sels]) => el("div", { class: "group" }, el("div", { class: "duel-q" }, title), part === "goals" ? [all.length > 1 ? range : null, pair] : el("div", { class: sels.length === 3 ? "bets three" : "bets two" }, sels.map((s) => choice(part, s)))))),
        el("div", { class: "card" }, el("h2", {}, "Dokładny wynik"), el("p", { class: "muted" }, "Przy równych punktach wygrywa ten, kto był bliżej."), el("div", { class: "score" }, step(0, m.home), step(1, m.away))),
        el("div", { class: "card duel-end" }, el("div", { class: "pick" }, el("span", {}, "Do zdobycia"), sum), hint ? notice(hint) : null, go, button("Wróć do bitew", back),
          el("p", { class: "muted" }, "Rywale zobaczą Twoje typy dopiero po rozpoczęciu meczu. Do tego czasu możesz je zmienić."))].filter(Boolean));
      if (focus) [...box.querySelectorAll("[data-key]")].find((n) => n.dataset.key === focus)?.focus({ preventScroll: true });
    }
    paint();
    return box;
  }

  const STATE = { open: "przed meczem", live: "typy odkryte", done: "rozstrzygnięta", void: "bez wyniku" };
  const names = (list) => list.map((p) => p.nick + (p.me ? " (Ty)" : "")).join(" i ");
  const winners = (b) => b.players.filter((p) => p.won);
  function headline(b) {
    const me = b.players.find((p) => p.me), w = winners(b);
    if (b.state === "done") return w.length > 1 ? `Remis: ${names(w)}` : w[0].me ? "Wygrywasz" : `Wygrywa ${w[0].nick}`;
    if (b.state === "void") return b.players.filter((p) => p.status === "ready").length < 2 ? "Zabrakło rywala, więc nikt nie wygrał." : "Mecz się nie odbył, więc nikt nie wygrał.";
    if (b.state === "live") return "Wynik pojawi się po nocnym rozliczeniu.";
    return me.status === "waiting" ? `Wyzywa Cię ${b.by ?? "gracz"}.` : "Typy rywali zobaczysz po rozpoczęciu meczu.";
  }
  const note = { ready: "typy gotowe", waiting: "jeszcze nie typuje", declined: "nie gra" }, after = { ready: "", waiting: "bez typów", declined: "nie gra" };
  function row(b, p) {
    const text = (b.state === "open" ? note : after)[p.status], score = p.points === undefined ? null : el("b", { class: "big" }, num(p.points));
    return el("li", { class: ["duelist", p.won && "won", p.me && "me"].filter(Boolean).join(" ") },
      el("div", { class: "duelist-top" }, Kits.player(p.nick, [...p.nick][0].toUpperCase()), el("span", { class: "rank-name" }, el("strong", {}, p.nick + (p.me ? " (Ty)" : "")), text ? el("small", {}, text) : null), score),
      p.picks ? el("ul", { class: "duel-picks" }, p.picks.map((s, i) => el("li", { class: p.hits ? (p.hits[i] ? "hit" : "miss") : null }, el("span", {}, i === 2 ? `Obie strzelą: ${short(b.match, s).toLowerCase()}` : i === 0 && s !== "d" ? `Wygra ${short(b.match, s)}` : short(b.match, s)), el("b", {}, num(b.odds[s])), p.hits ? el("span", { class: "mark" }, p.hits[i] ? "✓" : "✕", el("span", { class: "hidden" }, p.hits[i] ? " trafiony" : " nietrafiony")) : null)),
        el("li", { class: "exact" }, el("span", {}, "Dokładny wynik"), el("b", {}, p.guess.join(":")))) : null);
  }
  function card(b, actions = [], react = null) {
    const middle = b.match.score ? [el("b", {}, b.match.score), el("span", {}, "koniec")] : kickoff(b.match);
    return el("article", { class: "card battle " + b.state, "data-battle": b.id, "aria-label": `Bitwa: ${b.match.home} – ${b.match.away}` },
      el("div", { class: "top" }, el("span", {}, headline(b)), el("span", { class: "status " + (b.state === "open" ? "open" : "") }, STATE[b.state])),
      versus(b.match, middle), el("ul", { class: "duelists" }, b.players.map((p) => row(b, p))), actions.length ? el("div", { class: "filters actions" }, actions) : null, Reactions.bar(b, react));
  }
  const record = (list) => el("ul", { class: "ranks" }, list.map((r) => el("li", {}, el("a", { class: "rank", href: "#gracz/" + r.id }, Kits.player(r.nick, [...r.nick][0].toUpperCase()),
    el("span", { class: "rank-name" }, el("strong", {}, r.nick), el("small", {}, r.drawn ? `remisy: ${r.drawn}` : r.won > r.lost ? "prowadzisz" : r.won < r.lost ? "prowadzi rywal" : "równo")),
    el("b", { class: "big", "aria-label": `Ty ${r.won}, ${r.nick} ${r.lost}` }, `${r.won}:${r.lost}`)))));

  return { form, card, record, playable, winners };
})();
