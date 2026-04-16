// Optional: cache Tesseract WASM + language data after the first load so
// subsequent visits don't redownload ~15MB.
//
// This file is intentionally conservative — it only caches responses from
// the two known CDN origins. It is NOT registered by default; the app works
// without it. To enable, register from main.js via
//   navigator.serviceWorker.register('sw.js').

const CACHE_NAME = "parchment-v1";
const CACHEABLE_HOSTS = ["cdn.jsdelivr.net", "unpkg.com", "tessdata.projectnaptha.com"];

self.addEventListener("install", (event) => {
  event.waitUntil(self.skipWaiting());
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  let url;
  try { url = new URL(req.url); } catch (_) { return; }
  if (!CACHEABLE_HOSTS.includes(url.hostname)) return;

  event.respondWith(
    (async () => {
      const cache = await caches.open(CACHE_NAME);
      const cached = await cache.match(req);
      if (cached) return cached;
      const fresh = await fetch(req);
      if (fresh && fresh.status === 200) {
        try { await cache.put(req, fresh.clone()); } catch (_) { /* ignore quota errors */ }
      }
      return fresh;
    })()
  );
});
