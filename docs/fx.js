"use strict";
// Efekty i okna z biletem. Ruch pojawia się tylko w odpowiedzi na działanie gracza, a przy „ogranicz ruch” znika.
const Fx = (() => {
  const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  const buzz = (ms) => { if (!calm() && navigator.userActivation?.hasBeenActive) navigator.vibrate?.(ms); };

  // Liczba przewija się od starej do nowej wartości.
  function roll(node, from, to, format) {
    node.textContent = format(to);
    if (calm() || from === to) return;
    const t0 = performance.now();
    const step = (t) => {
      const p = Math.min(Math.max((t - t0) / 380, 0), 1);
      node.textContent = format(p === 1 ? to : from + (to - from) * (1 - (1 - p) ** 3));
      if (p < 1 && node.isConnected) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }
  // Wybrany kurs leci na kupon, żeby było widać, gdzie trafił.
  function fly(from, to, text) {
    buzz(12);
    if (calm() || !from || !to) return;
    const a = from.getBoundingClientRect(), b = to.getBoundingClientRect(), chip = el("span", { class: "fly", "aria-hidden": "true" }, text);
    chip.style.left = a.left + a.width / 2 + "px"; chip.style.top = a.top + a.height / 2 + "px";
    document.body.append(chip);
    const x = b.left + Math.min(b.width / 2, 60) - a.left - a.width / 2, y = b.top + 28 - a.top - a.height / 2;
    chip.animate([{ transform: "translate(-50%,-50%) scale(1)" }, { transform: `translate(calc(-50% + ${x * .5}px),calc(-50% + ${y * .35 - 40}px)) scale(1.25)`, offset: .4 }, { transform: `translate(calc(-50% + ${x}px),calc(-50% + ${y}px)) scale(.6)`, opacity: .3 }],
      { duration: 460, easing: "cubic-bezier(.4,0,.3,1)" }).finished.catch(() => {}).then(() => { chip.remove(); if (to.isConnected) to.animate([{ transform: "scale(1)" }, { transform: "scale(1.03)" }, { transform: "scale(1)" }], 200); });
  }

  // Konfetti w barwach drużyn z trafionego kuponu.
  function confetti(box, colors) {
    if (calm()) return;
    const canvas = el("canvas", { class: "confetti", "aria-hidden": "true" }), g = canvas.getContext("2d");
    box.append(canvas);
    const W = canvas.width = innerWidth, H = canvas.height = innerHeight, t0 = performance.now();
    const bits = Array.from({ length: 110 }, (_, i) => ({ x: W / 2, y: H * .35, vx: (Math.random() - .5) * W * 1.3, vy: -Math.random() * H * .9 - 80, r: Math.random() * 6, s: 6 + Math.random() * 7, c: colors[i % colors.length] }));
    const draw = (now) => {
      const t = (now - t0) / 1000;
      g.clearRect(0, 0, W, H);
      if (t > 2.6 || !canvas.isConnected) { canvas.remove(); return; }
      g.globalAlpha = Math.min(1, (2.6 - t) * 2);
      for (const b of bits) {
        g.save(); g.translate(b.x + b.vx * t * .6, b.y + b.vy * t + H * .75 * t * t); g.rotate(b.r + t * 5); g.scale(1, Math.cos(b.r + t * 7));
        g.fillStyle = b.c; g.fillRect(-b.s / 2, -b.s / 2, b.s, b.s * .7); g.restore();
      }
      requestAnimationFrame(draw);
    };
    requestAnimationFrame(draw);
  }

  const SHOWN = 4;
  // Bilet z folią, która odbija światło pod palcem.
  function ticket(legs, label, value) {
    const groups = Coupon.byMatch(legs), rest = groups.slice(SHOWN).flat().length;
    const t = el("div", { class: "ticket" },
      el("div", { class: "ticket-legs" }, groups.slice(0, SHOWN).map((g) => el("div", { class: "ticket-leg" }, Kits.duo(g[0].home, g[0].away), el("span", {}, g.map((l) => el("strong", {}, pickLabel(l, l.sel))), el("small", {}, `${g[0].home} – ${g[0].away}`)), el("b", {}, num(groupOdds(g))))),
        rest ? el("small", {}, `Pozostałe typy: ${rest}`) : null),
      el("div", { class: "ticket-foot" }, el("span", {}, el("small", {}, "Kurs"), el("b", {}, num(Coupon.totalOdds(legs)))), el("span", {}, el("small", {}, label), el("b", {}, value))));
    t.onpointermove = (e) => { const r = t.getBoundingClientRect(); t.style.setProperty("--foil", `${100 * (e.clientX - r.left) / r.width}%`); };
    return t;
  }

  function dialog(title, content, actions, celebrate) {
    const d = el("dialog", { class: "moment", "aria-label": title }), close = () => { d.close(); };
    d.append(el("div", { class: "moment-in" }, el("h2", { class: "stamp" }, title), content,
      el("div", { class: "moment-actions" }, actions.map(([text, fn, attrs]) => button(text, () => { close(); fn?.(); }, attrs)))));
    d.onclose = () => d.remove();
    d.onclick = (e) => { if (e.target === d) close(); };
    document.body.append(d);
    d.showModal();
    if (celebrate) confetti(d, celebrate);
  }
  function placed({ legs, label, value, note, onList }) {
    buzz([20, 40, 30]);
    dialog("Kupon postawiony", [ticket(legs, label, value), el("p", { class: "muted" }, note)], [["Wróć do meczów", null, { class: "primary" }], ["Udostępnij", () => Share.open({ legs, status: "open" })], ["Zobacz moje kupony", onList]]);
  }
  // Wyniki od ostatniej wizyty. Suma obejmuje też przegrane, żeby jedno trafienie ich nie zasłaniało.
  function won({ coupon, title, value, note, onList }) {
    buzz([30, 50, 30, 50, 60]);
    dialog(title, [ticket(coupon.legs, "Zysk", value), el("p", {}, note)], [["Zobacz rozliczone", onList, { class: "primary" }], ["Udostępnij", () => Share.open(coupon)], ["Zamknij", null]],
      ["#ffd21f", "#1f43e0", ...coupon.legs.flatMap((l) => Kits.pair(l.home, l.away).flatMap((k) => k.slice(0, 2)))]);
  }

  // Wygrana bitwa: tylko raz, przy pierwszym obejrzeniu wyniku.
  function battle({ match, card, note }) {
    buzz([30, 50, 30, 50, 60]);
    dialog("Wygrywasz bitwę", [card, el("p", {}, note)], [["Zobacz bitwy", null, { class: "primary" }]], ["#ffd21f", "#1f43e0", ...Kits.pair(match.home, match.away).flatMap((k) => k.slice(0, 2))]);
  }

  // Odliczanie do meczu; prawdziwy czas, odświeżany co pół minuty.
  function until(iso) {
    const min = Math.ceil((new Date(iso) - Date.now()) / 60e3);
    if (min <= 0) return "zaczął się";
    if (min < 60) return `za ${min} min`;
    if (min < 24 * 60) return `za ${Math.floor(min / 60)} godz. ${min % 60} min`;
    return time(iso, { weekday: "long" });
  }
  setInterval(() => { for (const n of document.querySelectorAll("[data-until]")) n.textContent = until(n.dataset.until); }, 30e3);
  return { roll, fly, placed, won, battle, until, calm };
})();
