const test = require("node:test");
const assert = require("node:assert/strict");
const C = require("../docs/coupon.js");

const rules = { tax: { threshold: 2280, rate: 0.1 }, void_after_days: 30 };
const leg = (over = {}) => ({ id: "x", league: "E0", home: "A", away: "B", date: "2026-09-01", sel: "h", odds: 2, prob: 0.5, status: "open", score: null, ...over });
const coupon = (legs, stake = 100) => ({ stake, legs, status: "open", payout: null });
const at = (d) => Date.parse(d + "T12:00:00Z");
const run = (c, results, day = "2026-09-03") => C.settle(c, results, at(day), rules);

test("w meczu po jednym typie z rodzaju: zastępuje tylko swój rodzaj, ponowny klik usuwa", () => {
  assert.deepEqual(C.toggle(["h"], "ko45"), ["h", "ko45"]);
  assert.deepEqual(C.toggle(["h", "ko45"], "hd"), ["ko45", "hd"]);
  assert.deepEqual(C.toggle(["o", "by"], "u35"), ["by", "u35"]);
  assert.deepEqual(C.toggle(["o", "by"], "o"), ["by"]);
});

// Rozkład: 1:0 30%, 2:1 30%, 1:1 20%, 0:2 20%.
const m = { grid: { "1:0": .3, "2:1": .3, "1:1": .2, "0:2": .2 }, picks: Object.fromEntries(Object.entries({ h: .6, d: .2, a: .2, o: .3, u: .7, by: .5, bn: .5, o15: .7, u05: .01, ko45: .5, ku45: .5, fo235: .5, ro95: .5 }).map(([s, prob]) => [s, { prob, odds: 1 / prob }])) };
const near = (a, b) => assert.ok(Math.abs(a - b) < .006, `${a} zamiast ${b}`);
test("kurs łączny liczy, jak często typy wchodzą razem", () => {
  near(C.combine(m, ["h"]).odds, 1.67);
  near(C.combine(m, ["h", "o"]).odds, 1 / .3);                    // powyżej 2,5 pada tylko przy 2:1, więc wygrana nic nie dokłada
  near(C.combine(m, ["h", "o"]).prob, .3);
  near(C.combine(m, ["d", "by"]).odds, 5);
  near(C.combine(m, ["h", "by"]).odds, 1 / .3);
  near(C.combine(m, ["h", "ko45"]).odds, 2 / .6);                 // kartki niezależne od wyniku
  near(C.combine(m, ["ko45", "fo235"]).odds, 4 / 1.2);            // kartki i faule idą w parze
  near(C.combine(m, ["ku45", "fo235"]).odds, 5);
  assert.match(C.combine(m, ["d", "o"]).error, /nie da się trafić razem/);
  assert.match(C.combine({ ...m, grid: {} }, ["h", "o"]).error, /porannej/);
  assert.equal(C.combine({ picks: m.picks }, ["h", "ko45"]).error, undefined);
});
test("udziały typów mnożą się do kursu łącznego, a dołożenie typu go nie obniża", () => {
  const shares = C.share(m, ["fo235", "by", "ro95", "h", "o15", "ko45"]);
  assert.deepEqual(shares.map((x) => x.sel), ["h", "o15", "by", "ko45", "ro95", "fo235"]);
  near(C.totalOdds(shares), C.combine(m, shares.map((x) => x.sel)).odds);
  near(C.chance(shares), .3 * .5 * .25 * 1.2);
  assert.ok(shares.every((x) => x.odds >= 1 && x.prob <= 1));
  const pricey = { ...m, picks: { ...m.picks, by: { odds: 1.8, prob: .5 }, o15: { odds: 1.3, prob: .7 } } }; // z marżą
  assert.equal(C.combine(pricey, ["by", "o15"]).odds, 1.8);
});
test("mecz z kilkoma typami: przegrywa jeden, przegrywa kupon; grupowanie po meczach", () => {
  const legs = [leg(), leg({ sel: "by" }), leg({ id: "y", home: "C", away: "D" })];
  assert.deepEqual(C.byMatch(legs).map((g) => g.length), [2, 1]);
  assert.equal(run(coupon(legs), [["E0", "2026-09-01", "A", "B", 1, 0]]).status, "lost");
  assert.equal(run(coupon(legs.slice(0, 2)), [["E0", "2026-09-01", "A", "B", 2, 1]]).payout, 400);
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

test("profil: dni, kursy, seria i rodzaje typów", () => {
  const c = (status, profit, legs) => ({ status, profit, legs: legs.map(([sel, odds, st, kickoff]) => ({ sel, odds, status: st, kickoff })) });
  const p = C.profile([
    c("open", null, [["h", 2, "open", "2026-12-28T19:00:00Z"]]),
    c("won", 2, [["o", 1.5, "won", "2026-12-26T14:00:00Z"], ["h", 2, "won", "2026-12-26T23:30:00Z"]]), // w Polsce już niedziela
    c("won", 0.9, [["h", 1.9, "won", "2026-12-26T14:00:00Z"]]),
    c("lost", -1, [["d", 3.4, "lost", "2026-12-25T14:00:00Z"]]),
    c("void", 0, [["a", 3, "void", "2026-12-25T14:00:00Z"]]),
  ]);
  assert.deepEqual(p.days, [{ day: "2026-12-25", won: 0, lost: 1, total: -1 }, { day: "2026-12-26", won: 1, lost: 0, total: -0.1 }, { day: "2026-12-27", won: 1, lost: 0, total: 1.9 }]);
  assert.deepEqual([p.settled, p.won, p.open, p.streak, p.best, p.wonOdds], [3, 2, 1, 2, 2, 2.45]);
  assert.deepEqual(p.form, [false, true, true]);
  assert.deepEqual(p.byOdds, [{ label: "1,5–2", n: 1, won: 1 }, { label: "3–5", n: 2, won: 1 }]);
  assert.deepEqual(p.byWeekday.map((x) => x.label), ["piątek", "sobota", "niedziela"]);
  assert.deepEqual(p.byType, [{ label: "Wygrana gospodarzy", n: 2, won: 2 }, { label: "Remis", n: 1, won: 0 }, { label: "Dużo goli (powyżej linii)", n: 1, won: 1 }]);
  const none = C.profile([]);
  assert.deepEqual([none.settled, none.roi, none.best, none.streak, none.days.length], [0, null, null, 0, 0]);
});

test("ranking: AI pierwsze, potem punkty na kupon, a masowe stawianie nie pomaga", () => {
  const r = (nick, settled, profit, is_model = false) => ({ nick, settled, profit, is_model, roi: settled ? profit / settled : null, roi_ranked: settled >= 20 });
  const rows = [r("nowy", 0, 0), r("masowy", 30000, 300), r("szczęściarz", 1, 9), r("dobry", 20, 4), r("pechowiec", 3, -3), r("AI", 50, -20, true), r("słaby", 40, -8)];
  assert.deepEqual(C.rank(rows).map((x) => x.nick), ["AI", "dobry", "masowy", "słaby", "szczęściarz", "pechowiec", "nowy"]);
});

test("dodatkowe typy: te same wyniki co w Pythonie", () => {
  const all = ["o05", "u05", "o15", "u15", "o35", "u35", "hd", "da", "ha", "by", "bn"], won = (h, a) => all.filter((s) => C.won(s, h, a));
  assert.deepEqual(won(0, 0), ["u05", "u15", "u35", "hd", "da", "bn"]);
  assert.deepEqual(won(2, 0), ["o05", "o15", "u35", "hd", "ha", "bn"]);
  assert.deepEqual(won(1, 3), ["o05", "o15", "o35", "da", "ha", "by"]);
  assert.deepEqual(["o", "u15", "by", "hd", "h"].map(C.modelOdds), [false, true, true, false, false]);
});

test("kartki: wynik od razu, rozliczenie dopiero ze statystykami", () => {
  const leg = { id: "m", league: "E0", home: "A", away: "B", date: "2026-08-20", kickoff: "2026-08-20T18:00:00Z", sel: "ko45", odds: 2, status: "open", score: null };
  const c = { legs: [leg], status: "open", stake: 10 }, rules = { void_after_days: 30, tax: { threshold: 2280, rate: .1 } }, now = Date.parse("2026-08-21T06:00:00Z");
  const score = ["E0", "2026-08-20", "A", "B", 1, 0];
  const waiting = C.settle(c, [score], now, rules);
  assert.equal(waiting.status, "open"); assert.equal(waiting.legs[0].score, "1:0");
  const won = C.settle(c, [[...score, 5, 9, 24]], now, rules);
  assert.equal(won.status, "won"); assert.equal(won.payout, 20); assert.equal(won.legs[0].stats.k, 5);
  assert.equal(C.settle(c, [[...score, 4, 9, 24]], now, rules).status, "lost");
  assert.equal(C.settle(c, [score], now + 40 * 864e5, rules).status, "void"); // statystyki nie przyszły: zwrot
});

test("eksport i import: ta sama treść, złe pliki odrzucone", () => {
  const leg = { id: "m", league: "E0", home: "A", away: "B", date: "2026-08-20", kickoff: "2026-08-20T18:00:00Z", sel: "ko45", odds: 2, prob: .5, status: "won", score: "1:0", stats: { k: 5, r: 9, f: 24 } };
  const one = { id: "1", created: "2026-08-19T10:00:00Z", stake: 10, legs: [leg], status: "won", payout: 20 };
  const two = { ...one, id: "2", created: "2026-08-20T10:00:00Z", status: "open", payout: null, legs: [{ ...leg, sel: "h", status: "open", score: null, stats: undefined }] };
  const back = C.parseImport(C.exportText([two, one]));
  assert.deepEqual(back, JSON.parse(JSON.stringify([two, one])));
  assert.deepEqual(C.parseImport(C.exportText([])), []);
  const bad = (change) => C.parseImport(C.exportText([{ ...one, ...change }]));
  for (const x of ["", "[]", "null", '{"format":"inny","version":1,"coupons":[]}']) assert.equal(C.parseImport(x), null);
  for (const x of [{ id: 5 }, { stake: "10" }, { stake: -1 }, { status: "x" }, { payout: null }, { legs: [] }, { legs: [null] }, { legs: [leg, leg] }, { legs: [{ ...leg, sel: "toString" }] },
    { legs: [{ ...leg, odds: "2" }] }, { legs: [{ ...leg, kickoff: "kiedyś" }] }]) assert.equal(bad(x), null, JSON.stringify(x));
  assert.equal("zly" in C.parseImport(C.exportText([{ ...one, zly: 1 }]))[0], false); // nieznane pola odpadają
});

test("import nie nadpisuje i nie dubluje kuponów", () => {
  const a = { id: "1", created: "2026-08-19T10:00:00Z", stake: 10 }, b = { id: "2", created: "2026-08-20T10:00:00Z", stake: 5 };
  const r = C.merge([a], [{ ...a, stake: 999 }, b, b]);
  assert.equal(r.added, 1); assert.deepEqual(r.coupons, [b, a]);
});

test("miejsce w lidze: bez AI w numeracji, z najbliższym rywalem", () => {
  const r = (nick, settled, profit, more) => ({ nick, settled, profit, is_model: false, roi: settled ? profit / settled : null, roi_ranked: settled >= 20, ...more });
  const s = C.standing([r("AI", 30, 9, { is_model: true }), r("Ola", 25, 5), r("Ja", 25, 2, { me: true }), r("Jan", 3, 9)]);
  assert.equal(s.place, 2); assert.equal(s.of, 3); assert.equal(s.ahead.nick, "Ola");
  assert.equal(C.standing([r("Ja", 5, 2, { me: true })]).ahead, null);
  assert.equal(C.standing([r("Ja", 0, 0, { me: true })]), null); // bez rozliczonych kuponów nie ma miejsca
});
