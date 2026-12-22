/* Ledger service worker: opens the three pages instantly from a saved copy while the free server wakes up.
   Network first; if the network has not answered in 2.5 s (or fails, or errors), the saved copy is returned and marked X-Ledger-Cache: 1.
   Saved: the Today / Stock / Calendar pages, their scripts and styles, icons, and the snapshot (/api/events). Nothing else, nothing sent anywhere.
   Logging out deletes the saved copy. */
"use strict";
var CACHE = "ledger-v1";
var WAIT_MS = 2500;
var slowUntil = 0;   // after one request times out, the next minute of requests go straight to the saved copy (no 2.5 s wait per file)
var PAGE = /^\/(today|calendar|stock)(\/.*)?$/;
var ASSET = /\.(js|css|png|webmanifest)$/;

self.addEventListener("install", function () { self.skipWaiting(); });
self.addEventListener("activate", function (e) {
  e.waitUntil(caches.keys().then(function (keys) {
    return Promise.all(keys.filter(function (k) { return k !== CACHE; }).map(function (k) { return caches.delete(k); }));
  }).then(function () { return self.clients.claim(); }));
});

function fromCache(res) {
  var h = new Headers(res.headers);
  h.set("X-Ledger-Cache", "1");
  return new Response(res.body, { status: res.status, statusText: res.statusText, headers: h });
}

self.addEventListener("fetch", function (event) {
  var req = event.request;
  var url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  var p = url.pathname;
  if (p === "/logout") { event.waitUntil(caches.delete(CACHE)); return; }   // logging out (a POST) clears the saved copy
  if (req.method !== "GET") return;
  var isData = p === "/api/events";
  if (!isData && !PAGE.test(p) && !ASSET.test(p)) return;
  if (p === "/sw.js") return;
  var fresh = isData && url.searchParams.has("fresh");
  var key = new Request(url.origin + p);
  event.respondWith(serve(event, req, key, fresh));
});

async function serve(event, req, key, fresh) {
  var cache = await caches.open(CACHE);
  var net = fetch(req).then(async function (res) {
    if (res.ok) slowUntil = 0;   // the server answered: stop skipping the wait
    if (res.ok && !res.redirected && res.type === "basic" && new URL(res.url).pathname === new URL(req.url).pathname) {
      await cache.put(key, res.clone());
    }
    return res;
  });
  if (fresh) return net;
  var saved = await cache.match(key);
  if (!saved) return net;
  var winner = Date.now() < slowUntil ? null : await Promise.race([
    net.catch(function () { return null; }),
    new Promise(function (r) { setTimeout(function () { r(null); }, WAIT_MS); })
  ]);
  if (!winner) slowUntil = Date.now() + 60000;
  /* a real answer wins: ok, or a redirect (for example to the login page), which must reach the person */
  if (winner && (winner.ok || winner.redirected || winner.type === "opaqueredirect" || (winner.status >= 300 && winner.status < 400))) return winner;
  event.waitUntil(net.catch(function () { /* keep the cache fresh when it finally answers */ }));
  return fromCache(saved);
}
