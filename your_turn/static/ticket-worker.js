self.addEventListener("push", event => {
  const { title, body, lang } = event.data.json();
  event.waitUntil(self.registration.showNotification(title, {
    body, lang, dir: lang === "ar" ? "rtl" : "ltr", icon: "/static/icon-192.png",
  }));
});

// No private link in the notification, browser storage or worker cache.
self.addEventListener("notificationclick", event => {
  event.notification.close();
  event.waitUntil(self.clients.openWindow("/ticket"));
});
