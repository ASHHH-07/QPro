self.addEventListener("push", event => {
  const { title, body, lang, clinic } = event.data.json();
  event.waitUntil(self.registration.showNotification(title, {
    data: { clinic },
    body, lang, dir: lang === "ar" ? "rtl" : "ltr", icon: "/static/icon-192.png",
  }));
});

// No private link in the notification, browser storage or worker cache.
self.addEventListener("notificationclick", event => {
  event.notification.close();
  const clinic = event.notification.data?.clinic;
  const board = /^[0-9a-f]{16}$/.test(clinic) ? "/board/" + clinic : "/board";
  event.waitUntil(self.clients.openWindow(board));
});
