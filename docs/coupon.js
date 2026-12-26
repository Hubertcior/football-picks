"use strict";
// Logika kuponów użytkownika, bez wyglądu. Zasady jak w picks/settle.py i picks/selection.py.
const Coupon = (() => {
  const DAY = 864e5, LOCK = 10 * 60e3;
  const won = { h: (h, a) => h > a, d: (h, a) => h === a, a: (h, a) => h < a, o: (h, a) => h + a > 2.5, u: (h, a) => h + a < 2.5 };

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
    for (const [league, date, home, away, hg, ag] of results) {
      if (league !== leg.league || home !== leg.home || away !== leg.away) continue;
      const gap = Math.round((Date.parse(date) - Date.parse(leg.date)) / DAY);
      if (Math.abs(gap) <= 1) return { status: won[leg.sel](hg, ag) ? "won" : "lost", score: `${hg}:${ag}` };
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

  function stats(coupons) {
    const done = coupons.filter((c) => c.status === "won" || c.status === "lost");
    const stake = done.reduce((s, c) => s + c.stake, 0), profit = done.reduce((s, c) => s + c.payout - c.stake, 0);
    const wins = done.filter((c) => c.status === "won").length;
    return { settled: done.length, open: coupons.filter((c) => c.status === "open").length, wins, profit,
      hit: done.length ? wins / done.length : null, roi: stake ? profit / stake : null };
  }

  return { LOCK, locksAt, editable, toggle, totalOdds, chance, winnings, parseStake, settle, stats };
})();
if (typeof module !== "undefined") module.exports = Coupon;
