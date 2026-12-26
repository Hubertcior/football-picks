"use strict";
// Wspólny profil gracza i modelu AI: nagłówek, kupony w grze, wykresy i rozliczone kupony.
const Profile = (() => {
  const pts = (x) => (x > 0 ? "+" : "") + num(x, 2) + " pkt";
  const PAGE = 10;

  // Trafione w górę, przegrane w dół; ostatnie 14 dni, w które coś się rozliczyło.
  function dayChart(all) {
    const days = all.slice(-14), H = 200, L = 28, R = 8, T = 12, B = 28;
    const up = Math.max(1, ...days.map((d) => d.won)), down = Math.max(1, ...days.map((d) => d.lost));
    return chart({ name: "Trafione i przegrane kupony według dni", n: days.length, height: H,
      summary: "Kupony według dni. " + days.map((d) => `${shortDay(d.day)}: ${d.won} trafionych, ${d.lost} przegranych`).join("; "),
      text: (i) => `${day(days[i].day)}: trafione ${days[i].won}, przegrane ${days[i].lost}`,
      draw(s, W) {
        const slot = (W - L - R) / days.length, w = Math.min(24, slot - 4), unit = (H - T - B) / (up + down), zero = T + up * unit;
        const x = (i) => L + slot * (i + 0.5);
        const step = Math.ceil(niceStep(Math.max(up, down) / 2));
        for (let v = -Math.floor(down / step) * step; v <= up; v += step) if (v) s.append(svg("line", { x1: L, x2: W - R, y1: zero - v * unit, y2: zero - v * unit, stroke: "var(--line)" }), svg("text", { x: L - 8, y: zero - v * unit + 4, "text-anchor": "end" }, String(Math.abs(v))));
        const bars = days.map((d, i) => {
          const g = svg("g", {}), l = x(i) - w / 2, r = Math.min(4, unit / 2);
          const bar = (n, dir, color) => { // zaokrąglony tylko koniec z daną
            if (!n) return;
            const y0 = zero - dir, y1 = zero - dir * n * unit;
            g.append(svg("path", { d: `M${l} ${y0}V${y1 + dir * r}Q${l} ${y1} ${l + r} ${y1}H${l + w - r}Q${l + w} ${y1} ${l + w} ${y1 + dir * r}V${y0}Z`, fill: color }));
          };
          bar(d.won, 1, "var(--link)"); bar(d.lost, -1, "var(--lost)");
          s.append(g);
          return g;
        });
        s.append(svg("line", { x1: L, x2: W - R, y1: zero, y2: zero, stroke: "var(--muted)" }));
        const every = Math.ceil(44 / slot);
        days.forEach((d, i) => { if ((days.length - 1 - i) % every === 0) s.append(svg("text", { x: x(i), y: H - 6, "text-anchor": "middle" }, shortDay(d.day))); });
        return { x, mark: (k) => bars.forEach((g, i) => g.setAttribute("opacity", k === null || k === i ? 1 : 0.45)) };
      } });
  }

  // Poziome paski skuteczności; liczby są obok, więc dymek nie jest potrzebny.
  const rates = (rows) => el("div", { class: "card rates" }, rows.map((r) => el("div", { class: "rate" },
    el("span", {}, r.label), el("span", { class: "muted" }, `${r.won} z ${r.n}`), el("b", {}, num(100 * r.won / r.n, 0) + "%"),
    el("div", { class: "track", "aria-hidden": "true" }, el("i", { style: `width:${100 * r.won / r.n}%` })))));

  function charts(s) {
    if (!s.settled) return [el("h2", {}, "Statystyki"), empty("Wykresy czekają na wyniki", "Pojawią się po pierwszym rozliczonym kuponie. Rozliczamy zwykle wieczorem, po meczach.")];
    const best = [...s.byOdds].sort((a, b) => b.won - a.won || b.won / b.n - a.won / a.n)[0];
    return [
      el("h2", {}, "Saldo punktów"),
      lineChart([{ date: null, value: 0 }, ...s.days.map((d) => ({ date: d.day, value: d.total }))], { name: "Saldo punktów", format: pts, axis: (v) => num(v, Number.isInteger(v) ? 0 : 1), minRange: 4, left: 44 }),
      el("h2", {}, "Trafienia dzień po dniu"),
      el("p", { class: "legend" }, el("span", { class: "won" }, "trafione"), el("span", { class: "lost" }, "przegrane")),
      dayChart(s.days),
      el("details", {}, el("summary", {}, "Pokaż dane wykresów"), table(["Dzień", "Trafione", "Przegrane", "Saldo"], [...s.days].reverse().map((d) => ({ cells: [day(d.day), String(d.won), String(d.lost), pts(d.total)] })))),
      el("h2", {}, "Po jakich kursach trafia"),
      el("p", { class: "muted" }, s.won ? `Średni kurs trafionego kuponu: ${num(s.wonOdds)}. Najwięcej trafień: kurs ${best.label}.` : "Na razie bez trafionego kuponu."),
      rates(s.byOdds),
      el("div", { class: "cards" },
        el("section", {}, el("h2", {}, "W które dni tygodnia"), rates(s.byWeekday)),
        s.byType.length ? el("section", {}, el("h2", {}, "Które typy wchodzą"), rates(s.byType)) : null),
      s.settled < 20 ? el("p", { class: "muted" }, "Przy tak małej liczbie kuponów o wyniku decyduje głównie przypadek.") : null];
  }

  const couponNote = (c) => (c.profit === null ? `Możliwy zysk: ${pts(Coupon.totalOdds(c.legs) - 1)}` : `Wynik: ${pts(c.profit)}`);
  function view(p, { top = [], skip = () => false, under = null, react = null } = {}) {
    const s = Coupon.profile(p.coupons), copy = !p.me;
    const card = (c) => couponCard(c, { copy, title: `kurs ${num(Coupon.totalOdds(c.legs))}`, note: couponNote(c), react: react?.(c) });
    const open = p.coupons.filter((c) => c.status === "open" && !skip(c)), done = p.coupons.filter((c) => c.status !== "open");
    const cards = el("div", { class: "cards" }, done.slice(0, PAGE).map(card));
    const more = done.length > PAGE ? button(`Pokaż wszystkie (${done.length})`, () => { cards.append(...done.slice(PAGE).map(card)); more.remove(); }) : null;
    return [
      el("div", { class: "who" }, Kits.player(p),
        el("div", {}, el("h2", {}, p.nick + (p.is_model ? " (AI)" : p.me ? " (Ty)" : "")),
          el("p", { class: "muted" }, p.is_model ? "Codziennie rano stawia jeden kupon o kursie około 2,0" : `W lidze od ${day(localDay(p.joined))}`),
          p.club ? el("p", {}, "Ulubiona drużyna: ", el("strong", {}, p.club)) : null)),
      under,
      s.form.length ? el("div", { class: "form", role: "img", "aria-label": `Ostatnie kupony, od najstarszego: ${s.form.map((w) => (w ? "trafiony" : "przegrany")).join(", ")}` },
        el("span", { class: "muted" }, "Forma"), s.form.map((w) => el("i", { class: w ? "won" : "lost" }, w ? "✓" : "✕"))) : null,
      el("div", { class: "tiles" }, tile("Zysk", pts(s.profit), "od początku"), tile("Skuteczność", pct(s.settled ? s.won / s.settled : null), `${s.won} z ${s.settled} rozliczonych`),
        tile("Współczynnik", pct(s.roi, true), `w grze: ${s.open}`),
        tile("Najlepszy kupon", s.best === null ? "–" : pts(s.best), !s.streak ? null : s.streak > 0 ? `seria trafień: ${s.streak}` : `seria przegranych: ${-s.streak}`),
        p.battles ? [tile("Wygrane bitwy", String(p.battles.won), p.battles.drawn ? `remisy: ${p.battles.drawn}` : null), tile("Przegrane bitwy", String(p.battles.lost))] : null),
      ...top,
      ...(open.length ? [el("h2", {}, "W grze"), el("div", { class: "cards" }, open.map(card))] : []),
      ...charts(s),
      ...(done.length ? [el("h2", {}, "Rozliczone kupony"), cards, more] : [])].filter(Boolean);
  }

  // Zakładka „Model”: ten sam profil, z publicznego pliku, więc działa bez logowania.
  const key = (c) => c.legs.map((l) => `${l.id}:${l.sel}`).sort().join("+");
  async function renderModel() {
    await Ai.loading;
    try {
      const p = await load("model"), today = Ai.coupon();
      $("view-dzis").replaceChildren(...view({ ...p, me: false }, { top: [Ai.card()], skip: (c) => today && key(c) === key(today) }));
    } catch (e) { console.error(e); $("view-dzis").replaceChildren(Ai.card()); }
  }
  return { view, ready: renderModel(), couponNote };
})();
