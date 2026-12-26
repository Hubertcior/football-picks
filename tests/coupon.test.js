const test = require("node:test");
const assert = require("node:assert/strict");
const C = require("../docs/coupon.js");

const rules = { tax: { threshold: 2280, rate: 0.1 }, void_after_days: 30 };
const leg = (over = {}) => ({ id: "x", league: "E0", home: "A", away: "B", date: "2026-09-01", sel: "h", odds: 2, prob: 0.5, status: "open", score: null, ...over });
const coupon = (legs, stake = 100) => ({ stake, legs, status: "open", payout: null });
const at = (d) => Date.parse(d + "T12:00:00Z");
const run = (c, results, day = "2026-09-03") => C.settle(c, results, at(day), rules);

test("jeden typ na mecz: drugi zastępuje, ponowny klik usuwa", () => {
  let slip = C.toggle([], leg());
  slip = C.toggle(slip, leg({ sel: "o" }));
  assert.deepEqual(slip.map((l) => l.sel), ["o"]);
  assert.equal(C.toggle(slip, leg({ id: "y" })).length, 2);
  assert.equal(C.toggle(slip, leg({ sel: "o" })).length, 0);
});

test("stawka", () => {
  assert.equal(C.parseStake("12,50"), 12.5);
  assert.equal(C.parseStake("1 000"), 1000);
  for (const bad of ["", "0", "-5", "abc", "1e9", "1.234", "9999999"]) assert.equal(C.parseStake(bad), null, bad);
});

test("wygrana i podatek powyżej 2280", () => {
  assert.equal(C.winnings(10, [leg(), leg({ odds: 1.55 })], rules.tax), 31);
  assert.equal(C.winnings(1140, [leg()], rules.tax), 2280);
  assert.equal(C.winnings(1150, [leg()], rules.tax), 2070);
});

test("wszystkie rodzaje typów", () => {
  for (const [sel, ok] of [["h", "won"], ["d", "lost"], ["a", "lost"], ["o", "won"], ["u", "lost"]])
    assert.equal(run(coupon([leg({ sel })]), [["E0", "2026-09-01", "A", "B", 2, 1]]).status, ok, sel);
});

test("czeka na wynik, a jedna przegrana kończy kupon", () => {
  const two = coupon([leg(), leg({ id: "y", home: "C", away: "D" })]);
  assert.equal(run(two, []).status, "open");
  assert.equal(run(two, [["E0", "2026-09-01", "A", "B", 1, 0]]).status, "open");
  const lost = run(two, [["E0", "2026-09-02", "C", "D", 0, 1]]);
  assert.deepEqual([lost.status, lost.payout], ["lost", 0]);
  const later = run(lost, [["E0", "2026-09-01", "A", "B", 1, 0]]);
  assert.deepEqual([later.status, later.legs[0].score], ["lost", "1:0"]);
});

test("przełożony mecz to zwrot, wynik z poprzedniego sezonu jest pomijany", () => {
  assert.equal(run(coupon([leg()]), [["E0", "2025-09-01", "A", "B", 1, 0]]).status, "open");
  const v = run(coupon([leg()]), [["E0", "2026-09-20", "A", "B", 1, 0]], "2026-09-21");
  assert.deepEqual([v.status, v.payout], ["void", 100]);
  assert.equal(run(coupon([leg()]), [], "2026-10-05").status, "void");
  const mixed = run(coupon([leg(), leg({ id: "y", home: "C", away: "D", odds: 3 })]),
    [["E0", "2026-09-20", "A", "B", 1, 0], ["E0", "2026-09-01", "C", "D", 1, 0]], "2026-09-21");
  assert.deepEqual([mixed.status, mixed.payout], ["won", 300]);
});

test("statystyki pomijają zwroty i kupony w grze", () => {
  const s = C.stats([{ stake: 50, payout: 100, status: "won" }, { stake: 100, payout: 0, status: "lost" },
    { stake: 9, payout: 9, status: "void" }, { stake: 9, payout: null, status: "open" }]);
  assert.deepEqual([s.settled, s.open, s.profit, s.hit], [2, 1, -50, 0.5]);
});

test("kupon od 16:00 zamyka się o 15:50, nawet gdy inne mecze są później", () => {
  const c = coupon([leg({ kickoff: "2026-12-27T19:00:00+01:00" }), leg({ id: "y", kickoff: "2026-12-26T16:00:00+01:00" })]);
  assert.equal(new Date(C.locksAt(c.legs)).toISOString(), "2026-12-26T14:50:00.000Z");
  assert.equal(C.editable(c, Date.parse("2026-12-26T15:49:59+01:00")), true);
  assert.equal(C.editable(c, Date.parse("2026-12-26T15:50:00+01:00")), false);
  assert.equal(C.editable({ ...c, status: "won" }, 0), false);
});
