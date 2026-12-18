// Use a non-authorizing fingerprint to distinguish even identical ticket
// numbers at different desks. Never persist a private ticket URL.
self.addEventListener("install", event => event.waitUntil(self.skipWaiting()));
self.addEventListener("activate", event => event.waitUntil(self.clients.claim()));

self.addEventListener("push", event => {
  const { title, body, lang, ref } = event.data.json();
  const options = {
    body, lang, dir: lang === "ar" ? "rtl" : "ltr", icon: "/static/icon-192.png",
    silent: false, vibrate: [250, 120, 350], requireInteraction: true,
  };
  if (/^[a-f0-9]{32}$/.test(ref)) {
    options.tag = "qpro-" + ref;
    options.renotify = true;
  }
  event.waitUntil(self.registration.showNotification(title, options));
});

async function matches(client, tag) {
  const url = new URL(client.url);
  if (url.origin !== self.location.origin || !/^\/ticket(?:\/[a-f0-9]{16})?$/.test(url.pathname)) return false;
  const secret = url.hash.match(/^#(?:[a-f0-9]{32}\.)?([\w-]{43})$/);
  if (!secret) return false;
  const digest = bytes => crypto.subtle.digest("SHA-256", bytes);
  const hash = await digest(await digest(new TextEncoder().encode(secret[1])));
  const ref = Array.from(new Uint8Array(hash, 0, 16), n => n.toString(16).padStart(2, "0")).join("");
  return tag === "qpro-" + ref;
}

// If the original tab was closed, hand only the already-visible notification
// text to a new page. The random handoff ID expires in memory after 15 seconds.
const pending = new Map();
self.addEventListener("message", event => {
  const id = event.data?.call;
  const deliver = pending.get(id);
  if (!deliver || !event.source || event.source.url !== self.location.origin + "/ticket#call-" + id) return;
  deliver(event.source);
});

async function openCall({ title, body, tag, lang, dir, timestamp }) {
  const tabs = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
  for (const tab of tabs) {
    if (tag && await matches(tab, tag)) {
      try {
        await tab.focus();
        tab.postMessage({ refreshTicket: true });
        return;
      } catch { /* The visitor closed the tab. */ }
    }
  }
  const id = crypto.randomUUID();
  let timeout;
  const handedOff = new Promise(resolve => {
    timeout = setTimeout(resolve, 15000);
    pending.set(id, client => {
      client.postMessage({ id, title, body, lang, dir, timestamp });
      resolve();
    });
  });
  try {
    await self.clients.openWindow("/ticket#call-" + id);
    await handedOff;
  } finally {
    clearTimeout(timeout);
    pending.delete(id);
  }
}

self.addEventListener("notificationclick", event => {
  event.notification.close();
  event.waitUntil(openCall(event.notification));
});
