"use strict";
// Powiadomienia na tym urządzeniu: zgoda, zapis w lidze i wypisanie. Pyta tylko po kliknięciu.
const Push = (() => {
  const able = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
  const apple = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  let sub = null, listener = () => {};
  const bytes = (key) => Uint8Array.from(atob(key.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
  const body = () => { const { endpoint, keys } = sub.toJSON(); return { endpoint, p256dh: keys.p256dh, auth: keys.auth }; };
  const ready = !able ? Promise.resolve() : navigator.serviceWorker.register("sw.js").then((r) => r.pushManager.getSubscription()).then((s) => { sub = s; }).catch((e) => console.warn(e));
  if (able) navigator.serviceWorker.addEventListener("message", (e) => listener(e.data));

  const state = () => (!able ? (apple ? "install" : "none") : sub && Notification.permission === "granted" ? "on" : Notification.permission === "denied" ? "denied" : "off");
  async function enable(key) { // zwraca dane dla serwera albo null, gdy gracz odmówił
    if (await Notification.requestPermission() !== "granted") return null;
    const reg = await navigator.serviceWorker.ready;
    const old = await reg.pushManager.getSubscription();
    if (old) await old.unsubscribe(); // mogła powstać ze starszym kluczem
    sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytes(key) });
    return body();
  }
  async function disable() { const s = sub; sub = null; await s?.unsubscribe(); }
  return { ready, state, enable, disable, body: () => (state() === "on" ? body() : null), listen: (fn) => { listener = fn; } };
})();
