"use strict";
// Działa w tle i tylko pokazuje powiadomienia. Niczego nie zapisuje w pamięci podręcznej.
addEventListener("install", () => skipWaiting());
const pages = () => clients.matchAll({ type: "window", includeUncontrolled: true });

addEventListener("push", (e) => {
  const m = e.data.json();
  e.waitUntil(Promise.all([
    registration.showNotification(m.title, { body: m.body, tag: m.tag, lang: "pl", icon: "icons/icon-192.png", data: { page: m.page } }),
    pages().then((list) => { for (const c of list) c.postMessage({ type: "news" }); }), // otwarta strona od razu odświeża liczniki
  ]));
});
addEventListener("notificationclick", (e) => {
  e.notification.close();
  const { page } = e.notification.data;
  e.waitUntil(pages().then(async (list) => {
    if (!list.length) return clients.openWindow("./#" + page);
    await list[0].focus();
    list[0].postMessage({ type: "open", page });
  }));
});
