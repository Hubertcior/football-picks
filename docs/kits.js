"use strict";
// Koszulki klubów w ich barwach, rysowane w SVG (bez herbów). Nowy klub bez wpisu dostaje stałe kolory z nazwy.
const Kits = (() => {
  // klub: [kolor, drugi kolor, wzór]; wzory: p gładka, s pasy pionowe, h pasy poziome, l inne rękawy, v pół na pół, b szeroki pas
  const R = "#d71920", W = "#ffffff", K = "#1c1c22", B = "#1553b5", N = "#14265c", Y = "#fcd116", G = "#0a7a45", S = "#6cb8ea", C = "#7a1836", O = "#f47a20";
  const LEAGUES = {
    "Premier League": {
      "Arsenal": [R, W, "l"], "Aston Villa": [C, S, "l"], "Bournemouth": [R, K, "s"], "Brentford": [R, W, "s"], "Brighton": [B, W, "s"], "Chelsea": ["#0a3fa8", W, "p"], "Coventry": [S, W, "p"],
      "Crystal Palace": [B, R, "s"], "Everton": ["#123f9c", W, "p"], "Fulham": [W, K, "p"], "Hull": ["#f5971d", K, "s"], "Ipswich": [B, W, "l"], "Leeds": [W, B, "p"], "Liverpool": ["#c60c26", W, "p"],
      "Man City": [S, W, "p"], "Man United": ["#d4151f", K, "p"], "Newcastle": [K, W, "s"], "Nott'm Forest": ["#d5101c", W, "p"], "Sunderland": [R, W, "s"], "Tottenham": [W, N, "p"],
    },
    "La Liga": {
      "Alaves": [B, W, "s"], "Ath Bilbao": [R, W, "s"], "Ath Madrid": ["#c8202c", W, "s"], "Barcelona": ["#1b3c8f", "#a5173a", "s"], "Betis": [G, W, "s"], "Celta": ["#8cc6ec", W, "p"], "Elche": [W, G, "b"],
      "Espanol": ["#1f6fc4", W, "s"], "Getafe": ["#1650a8", W, "p"], "La Coruna": ["#2a63c9", W, "s"], "Levante": ["#1b3c8f", "#b01c36", "s"], "Malaga": ["#5cb1e6", W, "s"], "Osasuna": ["#c4142a", N, "p"],
      "Real Madrid": [W, "#c9a13b", "p"], "Santander": [W, G, "p"], "Sevilla": [W, R, "p"], "Sociedad": [B, W, "s"], "Valencia": [W, K, "p"], "Vallecano": [W, R, "b"], "Villarreal": ["#ffe23b", N, "p"],
    },
    "Serie A": {
      "Atalanta": ["#1d63b8", K, "s"], "Bologna": ["#a71930", N, "s"], "Cagliari": ["#a4132f", N, "v"], "Como": ["#1c4fa3", W, "p"], "Fiorentina": ["#5a2a91", W, "p"], "Frosinone": [Y, B, "p"], "Genoa": ["#a51c30", N, "v"],
      "Inter": ["#1257b0", K, "s"], "Juventus": [W, K, "s"], "Lazio": ["#8fd0f2", W, "p"], "Lecce": [Y, R, "s"], "Milan": ["#d0121f", K, "s"], "Monza": ["#d5132a", W, "p"], "Napoli": ["#1a94dc", W, "p"],
      "Parma": [W, K, "b"], "Roma": ["#8e1f2f", "#f0a01e", "p"], "Sassuolo": ["#0d9152", K, "s"], "Torino": ["#7d1a2b", W, "p"], "Udinese": [W, K, "s"], "Venezia": [K, O, "l"],
    },
    "Bundesliga": {
      "Augsburg": [W, "#ba3733", "p"], "Bayern Munich": ["#d9101f", W, "p"], "Dortmund": ["#fde100", K, "p"], "Ein Frankfurt": [K, R, "p"], "Elversberg": [W, K, "l"], "FC Koln": [W, R, "p"], "Freiburg": ["#cf1322", K, "p"],
      "Hamburg": [W, "#1457a8", "p"], "Hoffenheim": ["#1961b5", W, "p"], "Leverkusen": ["#df1a20", K, "s"], "M'gladbach": [W, K, "l"], "Mainz": ["#ce1126", W, "p"], "Paderborn": ["#1a57a5", K, "p"], "RB Leipzig": [W, R, "l"],
      "Schalke 04": ["#0f4fa8", W, "p"], "Stuttgart": [W, R, "h"], "Union Berlin": ["#d4101c", W, "p"], "Werder Bremen": ["#1d9053", W, "p"],
    },
    "Ligue 1": {
      "Angers": [K, W, "s"], "Auxerre": [W, B, "p"], "Brest": ["#dc1f2c", W, "p"], "Le Havre": ["#7fc0e8", N, "v"], "Le Mans": [R, Y, "b"], "Lens": [Y, R, "s"], "Lille": ["#cf1130", N, "p"], "Lorient": [O, K, "p"],
      "Lyon": [W, "#1c3f94", "b"], "Marseille": [W, "#2fa4dc", "p"], "Monaco": [R, W, "v"], "Nice": ["#c8142c", K, "s"], "Paris FC": [N, "#4a9ddc", "p"], "Paris SG": [N, "#d9203a", "b"], "Rennes": ["#d3141f", K, "l"],
      "Strasbourg": ["#1c86d1", W, "p"], "Toulouse": ["#5b2d86", W, "p"], "Troyes": ["#1a53a0", W, "p"],
    },
  };
  const CLUBS = Object.assign({}, ...Object.values(LEAGUES));
  const PEOPLE = ["#e2445c", "#1f43e0", "#0f8f6b", "#8a3ffc", "#f08c00", "#0b86c4", "#b0338f", "#4b5a2a"];
  const rgb = (c) => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16));
  const far = (a, b) => Math.hypot(...rgb(a).map((x, i) => x - rgb(b)[i]));
  const light = (c) => { const [r, g, b] = rgb(c); return .3 * r + .59 * g + .11 * b > 150; };
  const hash = (s) => [...s].reduce((h, c) => (h * 31 + c.codePointAt(0)) >>> 0, 7);
  const of = (club) => (Object.hasOwn(CLUBS, club) ? CLUBS[club] : [PEOPLE[hash(club) % PEOPLE.length], W, "p"]);
  // Gdy obie koszulki są podobne, goście grają w odwróconych barwach, jak na prawdziwym boisku.
  function pair(home, away) {
    const h = of(home), a = of(away);
    if (far(h[0], a[0]) >= 95) return [h, a];
    const swapped = [a[1], a[0], a[2]];
    return [h, far(h[0], swapped[0]) >= 95 ? swapped : [light(h[0]) ? N : W, a[0], "p"]];
  }

  let id = 0;
  const BODY = "M16 4 5 9 1 21l8 3 3-3v23h24V21l3 3 8-3L43 9 32 4c-2 4.500-14 4.500-16 0Z";
  function shirt([main, second, pattern], text = "") {
    const clip = "kit" + ++id, s = svg("svg", { viewBox: "0 0 48 48", class: "kit", "aria-hidden": "true" });
    const c = svg("clipPath", { id: clip }); c.append(svg("path", { d: BODY }));
    const g = svg("g", { "clip-path": `url(#${clip})` }), rect = (x, y, width, height) => g.append(svg("rect", { x, y, width, height, fill: second }));
    g.append(svg("rect", { width: 48, height: 48, fill: main }));
    if (pattern === "s") for (const x of [14.5, 22, 29.5]) rect(x, 0, 4, 48);
    if (pattern === "h") { rect(0, 21, 48, 4); rect(0, 28, 48, 4); }
    if (pattern === "b") rect(12, 20, 24, 8);
    if (pattern === "v") rect(24, 0, 24, 48);
    if (pattern === "l") { rect(0, 0, 12, 48); rect(36, 0, 12, 48); }
    if (pattern === "p") g.append(svg("path", { d: "M16 4c2 4.500 14 4.500 16 0M5.500 25 .5 20.500M42.500 25l5-4.500", fill: "none", stroke: second, "stroke-width": 4 }));
    s.append(c, g, svg("path", { d: BODY, fill: "none", class: "edge", "stroke-width": 1.6, "stroke-linejoin": "round" }));
    const ink = light(main) ? ["#131b3a", "#fff"] : ["#fff", "#131b3a"]; // na wzorze napis dostaje obwódkę, żeby był czytelny
    if (text) s.append(svg("text", { x: 24, y: 35, "text-anchor": "middle", class: "no", style: `fill:${ink[0]}` + (pattern === "p" ? "" : `;stroke:${ink[1]};stroke-width:5;stroke-linejoin:round;paint-order:stroke`) }, text));
    return s;
  }
  const duo = (home, away) => el("span", { class: "duo" }, pair(home, away).map((k) => shirt(k)));
  // Awatar gracza: koszulka ulubionej drużyny, a bez niej koszulka w stałym kolorze z inicjałem. text to np. miejsce w rankingu.
  const player = (p, text = "") => (p.is_model ? shirt(["#ffd21f", "#131b3a", "l"], text || "AI") : p.club ? shirt(of(p.club), text)
    : shirt([PEOPLE[hash(p.nick) % PEOPLE.length], W, "p"], text || [...p.nick][0].toUpperCase()));
  return { LEAGUES, of, pair, shirt, duo, player };
})();
