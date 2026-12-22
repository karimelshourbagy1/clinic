/* Clinic OS service worker — offline shell + runtime caching.
   Strategy: navigations are network-first (so a new deploy is picked up online),
   static assets are stale-while-revalidate, and API traffic is never cached. */
const V = "krt-clinic-v1";
const CORE = ["./index.html", "./rt.js", "./config.js", "./manifest.webmanifest",
  "./icons/icon-192.png", "./icons/icon-512.png"];
const CROSS = [
  "https://www.gstatic.com/firebasejs/10.12.5/firebase-app-compat.js",
  "https://www.gstatic.com/firebasejs/10.12.5/firebase-auth-compat.js",
  "https://www.gstatic.com/firebasejs/10.12.5/firebase-firestore-compat.js"
];

self.addEventListener("install", function (e) {
  e.waitUntil(caches.open(V).then(function (c) {
    return Promise.all(CORE.map(function (u) { return c.add(u).catch(function () {}); }))
      .then(function () {
        // opaque cross-origin responses: fetch + put (cache.add rejects them)
        return Promise.all(CROSS.map(function (u) {
          return fetch(new Request(u, { mode: "no-cors" }))
            .then(function (r) { return c.put(u, r); }).catch(function () {});
        }));
      }).then(function () { return self.skipWaiting(); });
  }));
});

self.addEventListener("activate", function (e) {
  e.waitUntil(caches.keys().then(function (ks) {
    return Promise.all(ks.filter(function (k) { return k !== V; }).map(function (k) { return caches.delete(k); }));
  }).then(function () { return self.clients.claim(); }));
});

function cacheable(u) {
  return u.hostname === "www.gstatic.com" || u.hostname === "fonts.googleapis.com" ||
    u.hostname === "fonts.gstatic.com" || u.hostname === self.location.hostname;
}

self.addEventListener("fetch", function (e) {
  const req = e.request;
  if (req.method !== "GET") return;
  const u = new URL(req.url);
  if (!cacheable(u)) return;
  if (u.pathname.endsWith("/pharmacy-prices.json")) return; // always live, never cached

  if (req.mode === "navigate") {
    e.respondWith(
      fetch(req).then(function (r) {
        const cp = r.clone();
        caches.open(V).then(function (c) { c.put("./index.html", cp); });
        return r;
      }).catch(function () {
        return caches.match("./index.html").then(function (h) { return h || caches.match("./"); });
      })
    );
    return;
  }

  e.respondWith(caches.match(req).then(function (hit) {
    const net = fetch(req).then(function (r) {
      if (r && (r.ok || r.type === "opaque")) {
        const cp = r.clone();
        caches.open(V).then(function (c) { c.put(req, cp); });
      }
      return r;
    }).catch(function () { return hit; });
    return hit || net;
  }));
});
