// LedgerMind service worker: shows Web Push notifications and opens their link on click. It caches nothing.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

// Payload from the API: {title, body, url, tag?}.
self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch {
    data = { body: event.data ? event.data.text() : "" };
  }
  event.waitUntil(
    self.registration.showNotification(data.title || "LedgerMind", {
      body: data.body || "",
      tag: data.tag,
      data: { url: data.url || "/" },
    }),
  );
});

// Open the notification's page in a LedgerMind tab (bare paths like /reminders get the language prefix
// from the app's routing). Links to any other site are ignored.
self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = new URL((event.notification.data && event.notification.data.url) || "/", self.location.origin);
  if (url.origin !== self.location.origin) return;
  event.waitUntil(
    (async () => {
      const tabs = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
      const tab = tabs.find((c) => new URL(c.url).origin === url.origin);
      if (tab) {
        try {
          await tab.navigate(url.href);
          return tab.focus();
        } catch {
          /* not controlled by this worker yet: open a new tab instead */
        }
      }
      return self.clients.openWindow(url.href);
    })(),
  );
});
