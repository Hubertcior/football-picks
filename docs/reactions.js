"use strict";
// Reakcje pod kuponem i bitwą. Pasek przerysowuje tylko siebie, więc strona nie skacze.
const Reactions = (() => {
  const ALL = [["🔥", "ogień"], ["👏", "brawo"], ["😂", "śmieszne"], ["😮", "niemożliwe"], ["🤞", "trzymam kciuki"]];
  const names = (list) => { const n = [...list].sort((a, b) => b.me - a.me).map((r) => (r.me ? "Ty" : r.nick)); return n.length > 2 ? `${n.slice(0, 2).join(", ")} +${n.length - 2}` : n.join(", "); };

  // item.reactions: lista z serwera; send(emoji albo null) zwraca nową listę. Bez send pasek tylko pokazuje.
  function bar(item, send = null) {
    if (!item.reactions || (!send && !item.reactions.length)) return null;
    const box = el("div", { class: "reactions", role: "group", "aria-label": "Reakcje" });
    let open = false, busy = false, error = "";
    const mine = () => item.reactions.find((r) => r.me)?.emoji;
    async function react(emoji) {
      if (busy) return;
      busy = true; error = ""; box.setAttribute("aria-busy", "true");
      const off = mine() === emoji;
      try { item.reactions = await send(off ? null : emoji); open = false; } catch (e) { error = e.message; }
      busy = false; box.removeAttribute("aria-busy");
      paint(off || error ? null : emoji);
      (box.querySelector(`[data-emoji="${emoji}"]`) ?? box.querySelector(".react-add"))?.focus({ preventScroll: true });
    }
    function paint(fresh = null) {
      const face = (e) => el("span", { class: "emoji", "aria-hidden": "true" }, e);
      const chips = ALL.flatMap(([e, word]) => {
        const who = item.reactions.filter((r) => r.emoji === e);
        if (!who.length) return [];
        const own = who.some((r) => r.me), inside = [face(e), el("span", { class: "hidden" }, word + ": "), el("span", {}, names(who))], cls = "react" + (e === fresh ? " fresh" : "");
        if (!send) return [el("span", { class: cls }, inside)];
        const b = button("", () => react(e), { class: cls, "aria-pressed": String(own), "data-emoji": e });
        b.append(...inside);
        return [b];
      });
      const add = send ? button(open ? "Zamknij" : mine() ? "Zmień" : "Zareaguj", () => { open = !open; paint(); box.querySelector(".react-pick")?.scrollIntoView({ block: "nearest" }); box.querySelector(open ? ".react-pick button" : ".react-add").focus({ preventScroll: true }); }, { class: "react-add", "aria-expanded": String(open) }) : null;
      const pick = open ? el("div", { class: "react-pick" }, ALL.map(([e, word]) => { const b = button("", () => react(e), { "aria-label": word, "aria-pressed": String(mine() === e) }); b.append(face(e)); return b; })) : null;
      box.replaceChildren(...[...chips, add, pick, error ? el("p", { class: "react-error", role: "status" }, error) : null].filter(Boolean));
    }
    paint();
    return box;
  }
  return { bar };
})();
