"use strict";
// Udostępnianie kuponu: obrazek z biletem powstaje w przeglądarce, nic nie jest wysyłane na serwer.
// Najpierw podgląd, potem wysyłka: telefon otwiera okno udostępniania tylko od razu po kliknięciu, więc obrazek musi być już gotowy.
const Share = (() => {
  const W = 1080, PAD = 60, IN = 44, SHOWN = 8; // szerokość obrazka, margines, margines w bilecie, najwyżej tyle meczów
  const NAVY = "#131b3a", COBALT = "#1f43e0", YELLOW = "#ffd21f", RED = "#c9283e";
  const font = (weight, size) => `${weight} ${size}px "Sofia Sans", sans-serif`, display = (size) => `900 ${size}px "Sofia XC", "Arial Narrow", sans-serif`;
  const RESULT = { won: ["Trafiony", COBALT], lost: ["Przegrany", RED], void: ["Zwrot", NAVY] };
  const link = () => location.origin + location.pathname.replace(/index\.html$/, "");
  const odds = (c) => num(Coupon.totalOdds(c.legs));
  const message = (c) => `${{ won: "Trafiony kupon", lost: "Tym razem się nie udało, kupon" }[c.status] ?? "Mój kupon"} w Typach, kurs ${odds(c)}. Zagraj ze mną: ${link()}`;

  // Dzieli tekst na wiersze o podanej szerokości; za długie słowo skraca wielokropkiem.
  function wrap(g, text, width) {
    const lines = [""];
    for (const word of text.split(" ")) {
      const next = lines.at(-1) ? `${lines.at(-1)} ${word}` : word;
      if (g.measureText(next).width <= width) { lines[lines.length - 1] = next; continue; }
      let cut = word;
      while (g.measureText(cut).width > width) cut = cut.replace(/…$/, "").slice(0, -1) + "…";
      if (lines.at(-1)) lines.push(cut); else lines[0] = cut;
    }
    return lines;
  }
  // Koszulka z kits.js jako obraz. Obrazek nie widzi stylów strony, dlatego obrys i rozmiar są wpisane wprost.
  async function shirt(kit) {
    const s = Kits.shirt(kit), img = new Image();
    s.setAttribute("width", 192); s.setAttribute("height", 192);
    s.querySelector(".edge").setAttribute("stroke", NAVY);
    await new Promise((done, fail) => { img.onload = done; img.onerror = () => fail(new Error("koszulka")); img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(new XMLSerializer().serializeToString(s)); });
    return img;
  }
  // Znak przy rozliczonym typie: ptaszek albo krzyżyk.
  function mark(g, x, y, won) {
    g.fillStyle = won ? COBALT : RED; g.beginPath(); g.arc(x, y, 21, 0, 7); g.fill();
    g.strokeStyle = "#fff"; g.lineWidth = 6; g.lineCap = g.lineJoin = "round"; g.beginPath();
    if (won) { g.moveTo(x - 9, y + 1); g.lineTo(x - 2, y + 8); g.lineTo(x + 10, y - 7); }
    else { g.moveTo(x - 7, y - 7); g.lineTo(x + 7, y + 7); g.moveTo(x + 7, y - 7); g.lineTo(x - 7, y + 7); }
    g.stroke();
  }
  function stamp(g, right, y, [text, color]) {
    g.save(); g.font = display(84);
    const w = g.measureText(text).width + 56;
    g.translate(right - w / 2, y); g.rotate(-.05);
    g.strokeStyle = g.fillStyle = color; g.lineWidth = 9; g.beginPath(); g.roundRect(-w / 2, -60, w, 120, 16); g.stroke();
    g.textAlign = "center"; g.fillText(text, 0, 29); g.restore();
  }

  async function image(c) {
    // bez czcionek obrazek powstanie krojem zastępczym
    await Promise.all([display(80), font(400, 34), font(700, 46)].map((f) => document.fonts.load(f, "Aą"))).catch(console.warn);
    const canvas = el("canvas"), g = canvas.getContext("2d"), all = Coupon.byMatch(c.legs), rest = all.slice(SHOWN).flat().length;
    const textX = PAD + IN + 172, textW = W - PAD - IN - 170 - textX;
    const rows = await Promise.all(all.slice(0, SHOWN).map(async (legs) => {
      const { home, away } = legs[0], kits = await Promise.all(Kits.pair(home, away).map(shirt));
      g.font = font(700, 46);
      const picks = legs.map((l) => { const done = l.status === "won" || l.status === "lost"; return { done, won: l.status === "won", lines: wrap(g, pickLabel(l, l.sel), textW - (done ? 56 : 0)) }; });
      g.font = font(400, 34);
      const match = wrap(g, `${home} – ${away}`, textW);
      return { kits, picks, match, odds: num(groupOdds(legs)), h: Math.max(112, picks.reduce((s, p) => s + p.lines.length * 52, 0) + match.length * 42 + 6) };
    }));
    const legsH = rows.reduce((s, r) => s + r.h + 34, 0) + (rest ? 60 : 0) + 46, ticketH = legsH + 232;
    const H = Math.max(W, 210 + ticketH + 180), top = 210 + (H - 390 - ticketH) / 2;
    canvas.width = W; canvas.height = H;
    g.fillStyle = COBALT; g.fillRect(0, 0, W, H);
    g.fillStyle = "#fff"; g.font = display(120); g.fillText("Typy", PAD, 142);
    // bilet z wycięciami w miejscu, gdzie odrywa się kupon
    g.fillStyle = YELLOW; g.beginPath(); g.roundRect(PAD, top, W - 2 * PAD, ticketH, 36); g.fill();
    let y = top + 46;
    for (const r of rows) {
      r.kits.forEach((k, i) => g.drawImage(k, PAD + IN + i * 66, y + r.h / 2 - 44, 88, 88));
      let line = y + (r.h - r.picks.reduce((s, p) => s + p.lines.length * 52, 0) - r.match.length * 42) / 2 + 40;
      for (const p of r.picks) {
        if (p.done) mark(g, textX + 21, line - 15, p.won);
        g.fillStyle = NAVY; g.font = font(700, 46);
        for (const t of p.lines) { g.fillText(t, textX + (p.done ? 56 : 0), line); line += 52; }
      }
      g.font = font(400, 34);
      for (const t of r.match) { g.fillText(t, textX, line - 6); line += 42; }
      g.font = display(64); g.textAlign = "right"; g.fillText(r.odds, W - PAD - IN, y + r.h / 2 + 22); g.textAlign = "left";
      y += r.h + 34;
    }
    if (rest) { g.font = font(400, 34); g.fillText(`Pozostałe typy: ${rest}`, textX, y + 26); }
    const cut = top + legsH;
    g.strokeStyle = NAVY; g.lineWidth = 5; g.setLineDash([18, 14]); g.beginPath(); g.moveTo(PAD + 40, cut); g.lineTo(W - PAD - 40, cut); g.stroke(); g.setLineDash([]);
    g.fillStyle = COBALT; for (const x of [PAD, W - PAD]) { g.beginPath(); g.arc(x, cut, 26, 0, 7); g.fill(); }
    g.fillStyle = NAVY; g.font = font(400, 38); g.fillText("Kurs", PAD + IN, cut + 66); g.font = display(150); g.fillText(odds(c), PAD + IN - 4, cut + 190);
    if (RESULT[c.status]) stamp(g, W - PAD - IN, cut + 120, RESULT[c.status]);
    g.fillStyle = "#fff"; g.font = font(700, 40); g.fillText(link().replace(/^https?:\/\/|\/$/g, ""), PAD, H - 102);
    g.font = font(400, 34); g.fillText("Zabawa za wirtualne punkty, bez pieniędzy", PAD, H - 52);
    const blob = await new Promise((done) => canvas.toBlob(done, "image/png"));
    if (!blob) throw new Error("Przeglądarka nie utworzyła obrazka");
    return new File([blob], "kupon.png", { type: "image/png" });
  }

  async function open(c) {
    const info = el("p", { class: "muted", role: "status" }, "Przygotowuję obrazek…"), box = el("div", { class: "share-image" }), actions = el("div", { class: "moment-actions" });
    const d = el("dialog", { class: "moment", "aria-label": "Udostępnij kupon" }, el("div", { class: "moment-in" }, el("h2", {}, "Udostępnij kupon"), box, info, actions));
    let url = null;
    const copy = button("Kopiuj tekst z linkiem", async () => {
      try { await navigator.clipboard.writeText(message(c)); info.textContent = "Skopiowano. Wklej w wiadomości."; }
      catch (e) { console.warn(e); info.textContent = `Nie udało się skopiować. Link do aplikacji: ${link()}`; }
    });
    actions.append(copy, button("Zamknij", () => d.close()));
    d.onclose = () => { d.remove(); if (url) URL.revokeObjectURL(url); };
    d.onclick = (e) => { if (e.target === d) d.close(); };
    document.body.append(d);
    d.showModal();
    let file;
    try { file = await image(c); }
    catch (e) { console.error(e); info.textContent = "Nie udało się przygotować obrazka. Możesz skopiować sam tekst z linkiem."; return; }
    if (!d.open) return; // okno zamknięte w trakcie rysowania
    url = URL.createObjectURL(file);
    box.append(el("img", { src: url, alt: `Bilet: ${c.legs.map((l) => `${pickLabel(l, l.sel)} (${l.home} – ${l.away})`).join(", ")}. Kurs ${odds(c)}.` }));
    info.textContent = "Na obrazku nie ma Twojego nicku ani stawki.";
    const data = { files: [file], text: message(c) }, can = Boolean(navigator.canShare?.(data));
    const save = button("Pobierz obrazek", () => { saveFile(file); info.textContent = "Obrazek pobrany."; }, can ? {} : { class: "primary" });
    const send = can ? button("Wyślij", async () => {
      try { await navigator.share(data); }
      catch (e) { if (e.name !== "AbortError") { console.warn(e); info.textContent = "Nie udało się otworzyć udostępniania. Pobierz obrazek i wyślij go samodzielnie."; } }
    }, { class: "primary" }) : null;
    actions.prepend(...[send, save].filter(Boolean));
    (send ?? save).focus();
  }
  return { open, image, message };
})();
