"use strict";
// Logika kuponów użytkownika, bez wyglądu. Zasady jak w picks/settle.py i picks/selection.py.
const Coupon = (() => {
  const DAY = 864e5, LOCK = 10 * 60e3;
  const RESULT = { h: (h, a) => h > a, d: (h, a) => h === a, a: (h, a) => h < a, hd: (h, a) => h >= a, da: (h, a) => h <= a, ha: (h, a) => h !== a,
    by: (h, a) => h > 0 && a > 0, bn: (h, a) => h === 0 || a === 0 };
  const BASE = ["h", "d", "a", "o", "u"];
  // Linia goli: "o" i "u" to 2,5, a np. "o15" to powyżej 1,5. Dla innych typów null.
  const goalLine = (sel) => (/^[ou]$/.test(sel) ? 2.5 : /^[ou]\d\d$/.test(sel) ? Number(sel.slice(1)) / 10 : null);
  // Kartki (k), rzuty rożne (r) i faule (f): "ko45" to powyżej 4,5 kartki. Dla innych typów null.
  const STATS = ["k", "r", "f"];
  const statLine = (sel) => (/^[krf][ou]\d{2,3}$/.test(sel) ? Number(sel.slice(2)) / 10 : null);
  const wonStat = (sel, stats) => (stats[sel[0]] > statLine(sel)) === (sel[1] === "o");
  const won = (sel, h, a) => (goalLine(sel) === null ? RESULT[sel](h, a) : (h + a > goalLine(sel)) === (sel[0] === "o"));
  // Tych kursów nie podaje bukmacher: liczy je model.
  const modelOdds = (sel) => !BASE.includes(sel) && (goalLine(sel) !== null || statLine(sel) !== null || sel[0] === "b");

  // Dodaje typ, zamienia inny typ z tego samego meczu albo usuwa kliknięty ponownie.
  function toggle(slip, leg) {
    const rest = slip.filter((x) => x.id !== leg.id);
    return slip.some((x) => x.id === leg.id && x.sel === leg.sel) ? rest : [...rest, leg];
  }

  // Cały kupon zamyka się 10 minut przed najwcześniejszym meczem.
  const locksAt = (legs) => Math.min(...legs.map((l) => Date.parse(l.kickoff))) - LOCK;
  const editable = (c, now = Date.now()) => c.status === "open" && c.legs.length > 0 && c.legs.every((l) => l.status === "open") && now < locksAt(c.legs);

  const totalOdds = (legs) => legs.reduce((x, l) => x * (l.status === "void" ? 1 : l.odds), 1);
  const chance = (legs) => legs.reduce((x, l) => x * l.prob, 1);

  function winnings(stake, legs, tax) {
    const gross = stake * totalOdds(legs);
    return Math.round((gross > tax.threshold ? gross * (1 - tax.rate) : gross) * 100) / 100;
  }

  // "12,50" i "1 000" też są poprawne; null, gdy to nie jest dodatnia kwota do 1 000 000.
  function parseStake(text) {
    const clean = text.replace(/\s/g, "").replace(",", ".");
    if (!/^\d+(\.\d{1,2})?$/.test(clean)) return null;
    const value = Number(clean);
    return value > 0 && value <= 1e6 ? value : null;
  }

  function legResult(leg, results, now, voidAfter) {
    let moved = false;
    for (const [league, date, home, away, hg, ag, ...rest] of results) {
      if (league !== leg.league || home !== leg.home || away !== leg.away) continue;
      const gap = Math.round((Date.parse(date) - Date.parse(leg.date)) / DAY);
      if (Math.abs(gap) <= 1) {
        const score = `${hg}:${ag}`;
        if (statLine(leg.sel) === null) return { status: won(leg.sel, hg, ag) ? "won" : "lost", score };
        if (!rest.length) return { status: (now - Date.parse(leg.date)) / DAY > voidAfter + 1 ? "void" : "open", score }; // czeka na statystyki
        const stats = Object.fromEntries(STATS.map((k, i) => [k, rest[i]]));
        return { status: wonStat(leg.sel, stats) ? "won" : "lost", score, stats };
      }
      if (gap > 1 && gap <= 330) moved = true;
    }
    return moved || (now - Date.parse(leg.date)) / DAY > voidAfter + 1 ? { status: "void", score: null } : null;
  }

  // Zwraca kupon z uzupełnionymi wynikami. Raz rozliczony status już się nie zmienia.
  function settle(c, results, now, rules) {
    const legs = c.legs.map((l) => (l.status === "open" ? { ...l, ...legResult(l, results, now, rules.void_after_days) } : l));
    if (c.status !== "open") return { ...c, legs };
    if (legs.some((l) => l.status === "lost")) return { ...c, legs, status: "lost", payout: 0 };
    if (legs.some((l) => l.status === "open")) return { ...c, legs };
    if (legs.every((l) => l.status === "void")) return { ...c, legs, status: "void", payout: c.stake };
    return { ...c, legs, status: "won", payout: winnings(c.stake, legs, rules.tax) };
  }

  // Kopia kuponów prywatnych. Z pliku bierzemy tylko znane pola i tylko poprawne wartości; zły plik daje null.
  const FORMAT = "football-picks";
  const exportText = (coupons) => JSON.stringify({ format: FORMAT, version: 1, coupons }, null, 1);
  function parseImport(text) {
    let file;
    try { file = JSON.parse(text); } catch { return null; }
    if (file?.format !== FORMAT || file.version !== 1 || !Array.isArray(file.coupons)) return null;
    const str = (x) => typeof x === "string" && x.length > 0 && x.length <= 200, date = (x) => str(x) && !Number.isNaN(Date.parse(x));
    const number = (x, min, max) => typeof x === "number" && x >= min && x <= max, state = (x) => ["open", "won", "lost", "void"].includes(x);
    const known = (sel) => str(sel) && (Object.hasOwn(RESULT, sel) || goalLine(sel) !== null || statLine(sel) !== null);
    const leg = (l) => {
      if (![l?.id, l?.league, l?.home, l?.away].every(str) || !date(l.date) || !date(l.kickoff) || !known(l.sel) || !number(l.odds, 1, 1000) || !number(l.prob, 0, 1) || !state(l.status)) return null;
      const stats = l.stats && STATS.every((k) => number(l.stats[k], 0, 200)) ? { stats: Object.fromEntries(STATS.map((k) => [k, l.stats[k]])) } : {};
      return { id: l.id, league: l.league, home: l.home, away: l.away, date: l.date, kickoff: l.kickoff, sel: l.sel, odds: l.odds, prob: l.prob, status: l.status, score: str(l.score) ? l.score : null, ...stats };
    };
    const coupons = file.coupons.map((c) => {
      const legs = Array.isArray(c?.legs) ? c.legs.map(leg) : [];
      if (!str(c?.id) || !date(c.created) || !number(c.stake, 0.01, 1e6) || !state(c.status) || !legs.length || legs.includes(null) || new Set(legs.map((l) => l.id)).size < legs.length) return null;
      if (c.status !== "open" && !number(c.payout, 0, Number.MAX_VALUE)) return null;
      return { id: c.id, created: c.created, stake: c.stake, legs, status: c.status, payout: c.status === "open" ? null : c.payout };
    });
    return coupons.includes(null) ? null : coupons;
  }
  // Dokłada brakujące kupony. Te, które już są na urządzeniu, zostają bez zmian.
  function merge(mine, imported) {
    const ids = new Set(mine.map((c) => c.id)), added = imported.filter((c) => !ids.has(c.id) && ids.add(c.id));
    return { added: added.length, coupons: [...mine, ...added].sort((a, b) => Date.parse(b.created) - Date.parse(a.created)) };
  }

  function stats(coupons) {
    const done = coupons.filter((c) => c.status === "won" || c.status === "lost");
    const stake = done.reduce((s, c) => s + c.stake, 0), profit = done.reduce((s, c) => s + c.payout - c.stake, 0);
    const wins = done.filter((c) => c.status === "won").length;
    return { settled: done.length, open: coupons.filter((c) => c.status === "open").length, wins, profit,
      hit: done.length ? wins / done.length : null, roi: stake ? profit / stake : null };
  }

  // Statystyki profilu. Kupon należy do dnia swojego ostatniego meczu (czas polski); zwroty i kupony w grze się nie liczą.
  const RANGES = [["do 1,5", 0, 1.5], ["1,5–2", 1.5, 2], ["2–3", 2, 3], ["3–5", 3, 5], ["5–10", 5, 10], ["od 10", 10, Infinity]];
  const DAYS = ["poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela"];
  const TYPES = [["Wygrana gospodarzy", "h"], ["Remis", "d"], ["Wygrana gości", "a"], ["Podwójna szansa", "2"], ["Dużo goli (powyżej linii)", "o"], ["Mało goli (poniżej linii)", "u"], ["Obie strzelą: tak lub nie", "b"], ["Kartki", "k"], ["Rzuty rożne", "r"], ["Faule", "f"]];
  const typeOf = (sel) => (goalLine(sel) !== null || statLine(sel) !== null || sel[0] === "b" ? sel[0] : sel.length === 2 ? "2" : sel);
  const plDay = (iso) => new Date(iso).toLocaleDateString("sv-SE", { timeZone: "Europe/Warsaw" });
  function profile(coupons) {
    const end = (c) => c.legs.reduce((x, l) => (Date.parse(l.kickoff) > Date.parse(x) ? l.kickoff : x), c.legs[0].kickoff);
    const done = coupons.filter((c) => c.status === "won" || c.status === "lost").map((c) => ({ won: c.status === "won", profit: c.profit, odds: totalOdds(c.legs), end: end(c), day: plDay(end(c)) }))
      .sort((a, b) => Date.parse(a.end) - Date.parse(b.end));
    const rate = (label, items) => ({ label, n: items.length, won: items.filter((x) => x.won).length });
    const wins = done.filter((c) => c.won), profit = done.reduce((s, c) => s + c.profit, 0);
    let sum = 0;
    const days = [...new Set(done.map((c) => c.day))].map((d) => {
      const list = done.filter((c) => c.day === d), won = list.filter((c) => c.won).length;
      sum += list.reduce((s, c) => s + c.profit, 0);
      return { day: d, won, lost: list.length - won, total: Math.round(sum * 100) / 100 };
    });
    let streak = 0;
    for (let i = done.length - 1; i >= 0 && done[i].won === done.at(-1).won; i--) streak += done.at(-1).won ? 1 : -1;
    const legs = coupons.flatMap((c) => c.legs).filter((l) => l.status === "won" || l.status === "lost").map((l) => ({ sel: l.sel, won: l.status === "won" }));
    return {
      settled: done.length, won: wins.length, open: coupons.filter((c) => c.status === "open").length, profit, days, streak,
      roi: done.length ? profit / done.length : null, best: wins.length ? Math.max(...wins.map((c) => c.profit)) : null,
      wonOdds: wins.length ? wins.reduce((s, c) => s + c.odds, 0) / wins.length : null, form: done.slice(-10).map((c) => c.won),
      byOdds: RANGES.map(([label, lo, hi]) => rate(label, done.filter((c) => c.odds >= lo && c.odds < hi))).filter((r) => r.n),
      byWeekday: DAYS.map((label, i) => rate(label, done.filter((c) => (new Date(c.day + "T12:00:00Z").getUTCDay() + 6) % 7 === i))).filter((r) => r.n),
      byType: TYPES.map(([label, sel]) => rate(label, legs.filter((l) => typeOf(l.sel) === sel))).filter((r) => r.n),
    };
  }

  // Ranking: AI zawsze pierwsze, potem gracze według punktów na kupon, więc sama liczba kuponów nic nie daje.
  // Przy mniej niż 20 kuponach współczynnik to loteria: tacy gracze są niżej, według punktów; bez kuponów na końcu.
  const rank = (players) => {
    const key = (r) => [r.is_model ? 0 : 1, r.roi_ranked ? 0 : 1, r.settled ? 0 : 1, -(r.roi_ranked ? r.roi : r.profit)];
    return [...players].sort((a, b) => { const x = key(a), y = key(b), i = x.findIndex((v, k) => v !== y[k]); return i < 0 ? a.nick.localeCompare(b.nick, "pl") : x[i] - y[i]; });
  };

  // Miejsce gracza i najbliższy rywal przed nim. AI nie ma numeru, więc się nie liczy.
  function standing(players) {
    const people = rank(players).filter((r) => !r.is_model), i = people.findIndex((r) => r.me);
    return i < 0 || !people[i].settled ? null : { place: i + 1, of: people.length, me: people[i], ahead: people[i - 1] ?? null };
  }

  return { STATS, standing, goalLine, statLine, modelOdds, won, rank, profile, LOCK, locksAt, editable, toggle, totalOdds, chance, winnings, parseStake, settle, stats, exportText, parseImport, merge };
})();
if (typeof module !== "undefined") module.exports = Coupon;
