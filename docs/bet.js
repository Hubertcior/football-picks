"use strict";
// Tryb „Prywatnie”: kupony z dowolną stawką, zapisane tylko w tej przeglądarce.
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

  // Telefon pokazuje okno udostępniania, komputer pobiera plik.
  async function exportFile() {
    const name = `kupony-${localDay(new Date().toISOString())}.json`, file = new File([Coupon.exportText(read())], name, { type: "application/json" });
    if (matchMedia("(pointer: coarse)").matches && navigator.canShare?.({ files: [file] })) {
      try { await navigator.share({ files: [file] }); return "Kopia gotowa."; }
      catch (e) { if (e.name === "AbortError") return null; console.warn(e); } // inny błąd: zwykłe pobranie
    }
    const a = el("a", { href: URL.createObjectURL(file), download: name });
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 60e3);
    return "Kopia gotowa.";
  }
  async function importFile(file) {
    const coupons = file.size <= 5e6 ? Coupon.parseImport(await file.text()) : null;
    if (!coupons) throw new UserError("To nie jest poprawny plik z kuponami. Nic nie zmieniono.");
    const { added, coupons: all } = Coupon.merge(read(), coupons);
    if (!added) throw new UserError("Nie ma nowych kuponów: wszystkie z tego pliku już tu są.");
    write(all);
    const skipped = coupons.length - added;
    return `Dodano kupony: ${added}.` + (skipped ? ` Pominięto te, które już tu były: ${skipped}.` : "");
  }
  function tools(run, count) {
    const input = el("input", { type: "file", accept: ".json,application/json", hidden: "", "aria-label": "Plik z kuponami" });
    input.onchange = () => { const file = input.files[0]; if (file) run(() => importFile(file)); };
    return el("section", { class: "card tools" }, el("strong", {}, "Kopia kuponów"),
      el("p", { class: "muted" }, "Zapisz kupony do pliku, żeby przenieść je na inny telefon lub komputer. Import dokłada brakujące, a obecnych nie zmienia."),
      el("div", { class: "filters actions" }, count ? button("Eksportuj", () => run(exportFile)) : null, button("Importuj z pliku", () => input.click())), input);
  }

  const ui = createBetting({
    root: () => $("view-obstaw"), stake: true, name: "prywatnie",
    profit: (c) => c.payout - c.stake, money: (x) => (x > 0 ? "+" : "") + zl(x),
    home(d) {
      const s = Coupon.stats(d.coupons);
      if (s.settled) return el("div", { class: "quick" }, el("a", { href: "#kupony" }, "Twój bilans"), el("b", { class: "big" }, (s.profit > 0 ? "+" : "") + zl(s.profit)), el("span", { class: "muted" }, `trafione ${s.wins} z ${s.settled}`));
      return Liga.loggedIn() ? null : el("div", { class: "quick" }, el("strong", {}, "Liga znajomych"), el("span", { class: "muted" }, "Typuj za punkty i zajmij miejsce w rankingu."), el("a", { class: "pill", href: "#liga" }, "Wejdź do ligi"));
    },
    async load() {
      if (!offers) [offers, results] = await Promise.all([load("offers"), load("results")])
        .catch((e) => { offers = null; console.error(e); throw new UserError("Nie udało się wczytać meczów. Twoje kupony są bezpieczne."); });
      const saved = read(), coupons = saved.map((c) => Coupon.settle(c, results, Date.now(), offers));
      if (JSON.stringify(coupons) !== JSON.stringify(saved)) write(coupons);
      return { matches: offers.matches, coupons, tax: offers.tax,
        note: `Kursy z ${time(offers.fetched_at, { dateStyle: "long", timeStyle: "short" })}, odświeżane raz dziennie.` +
          (offers.waiting ? ` Mecze czekające na komplet kursów: ${offers.waiting}.` : "") +
          " Podpowiedź to najbardziej prawdopodobny typ z kursem od 1,25. To nie znaczy, że się opłaca: backtest nie wykazał przewagi nad bukmacherem." };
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
    tools,
    win: (stake, legs, d) => zl(Coupon.winnings(stake, legs, d.tax)),
    stakeText: (c) => zl(c.stake),
    outcome: (c, d) => (c.payout === null ? `Możliwa wygrana: ${zl(Coupon.winnings(c.stake, c.legs, d.tax))}` : `Wypłata: ${zl(c.payout)}`),
    summary(list) {
      const s = Coupon.stats(list);
      return [el("div", { class: "tiles" }, tile("Skuteczność", pct(s.hit), `${s.wins} z ${s.settled} rozliczonych`), tile("Zysk", (s.profit > 0 ? "+" : "") + zl(s.profit)),
        tile("ROI", pct(s.roi, true)), tile("W grze", String(s.open)))];
    },
    foot: "Kupony są zapisane tylko w tej przeglądarce i nie liczą się do rankingu. Wyczyszczenie jej danych je usunie, więc warto czasem zrobić kopię. Wygrane liczymy bez podatku 12% od stawki.",
  });
  return ui;
})();
