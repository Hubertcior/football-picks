"use strict";
// Zakładka „Obstaw”: prywatne kupony z dowolną stawką, zapisane tylko w tej przeglądarce.
const Bet = (() => {
  const KEY = "football-picks:kupony:v1";
  let offers, results;
  const read = () => { const v = JSON.parse(localStorage.getItem(KEY) || "[]"); return Array.isArray(v) ? v : []; };
  function write(next) {
    try { localStorage.setItem(KEY, JSON.stringify(next)); }
    catch (e) { console.error(e); throw new UserError("Przeglądarka nie pozwala zapisać kuponu (np. tryb prywatny)."); }
  }
  const zl = (x) => `${num(x)} zł`;
  const gone = (legs, margin) => legs.some((l) => new Date(l.kickoff) - margin <= Date.now());
  function current(c) {
    const now = read().find((x) => x.id === c.id);
    if (!now || !Coupon.editable(now)) throw new UserError("Edycja tego kuponu jest już zamknięta (10 minut przed pierwszym meczem).");
    return now;
  }

  const ui = createBetting({
    root: () => $("view-obstaw"), stake: true,
    async load() {
      if (!offers) [offers, results] = await Promise.all([load("offers"), load("results")])
        .catch((e) => { offers = null; console.error(e); throw new UserError("Nie udało się wczytać meczów. Twoje kupony są bezpieczne."); });
      const saved = read(), coupons = saved.map((c) => Coupon.settle(c, results, Date.now(), offers));
      if (JSON.stringify(coupons) !== JSON.stringify(saved)) write(coupons);
      return { matches: offers.matches, coupons, tax: offers.tax,
        note: `Kursy z ${time(offers.fetched_at, { dateStyle: "long", timeStyle: "short" })}, odświeżane raz dziennie.` +
          (offers.waiting ? ` Mecze czekające na komplet kursów: ${offers.waiting}.` : "") +
          " Podpowiedź to najbardziej prawdopodobny typ z kursem od 1,5. To nie znaczy, że się opłaca: backtest nie wykazał przewagi nad bukmacherem." };
    },
    async place(legs, stake) {
      if (gone(legs, 0)) throw new UserError("Usunięto mecz, który już się zaczął. Sprawdź kupon i postaw ponownie.", 409);
      write([{ id: crypto.randomUUID(), created: new Date().toISOString(), stake, legs, status: "open", payout: null }, ...read()]);
      navigator.storage?.persist?.(); // prosi przeglądarkę, by nie kasowała danych
    },
    async change(c, legs, stake) {
      const now = current(c);
      if (gone(legs, Coupon.LOCK)) throw new UserError("Nie można dodać meczu, który zaczyna się za mniej niż 10 minut.");
      write(read().map((x) => (x.id === now.id ? { ...now, legs, stake } : x)));
    },
    async cancel(c) { const now = current(c); write(read().filter((x) => x.id !== now.id)); },
    win: (stake, legs, d) => zl(Coupon.winnings(stake, legs, d.tax)),
    stakeText: (c) => zl(c.stake),
    outcome: (c, d) => (c.payout === null ? `Możliwa wygrana: ${zl(Coupon.winnings(c.stake, c.legs, d.tax))}` : `Wypłata: ${zl(c.payout)}`),
    summary(list) {
      const s = Coupon.stats(list);
      return [el("div", { class: "tiles" }, tile("Skuteczność", pct(s.hit), `${s.wins} z ${s.settled} rozliczonych`), tile("Zysk", (s.profit > 0 ? "+" : "") + zl(s.profit)),
        tile("ROI", pct(s.roi, true)), tile("W grze", String(s.open))), el("h2", {}, "Kupony")];
    },
    foot: "Kupony są zapisane tylko w tej przeglądarce i nie liczą się do ligi. Wyczyszczenie jej danych je usunie. Wygrane liczymy bez podatku 12% od stawki.",
  });
  ui.render(); ui.start();
  return ui;
})();
