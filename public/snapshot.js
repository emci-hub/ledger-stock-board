/* Loads the stored snapshot (/api/events) for Today, Stock and Calendar.
   Normal case: a plain fetch. When the free server is asleep, the service worker (sw.js) answers after 2.5 s with the saved copy and marks it
   with the header X-Ledger-Cache. Then this file shows "saved copy from ..." and asks for the fresh one in the background; when it arrives the page
   reloads itself once. Display only, nothing is parsed as HTML. */
(function () {
  "use strict";
  var OPTS = { headers: { Accept: "application/json" }, credentials: "same-origin" };
  var KEY = "ledger:snap-reload";

  function when(res) {
    var d = res.headers.get("date"), t = d ? new Date(d) : null;
    if (!t || isNaN(t)) return "an earlier visit";
    return new Intl.DateTimeFormat("en-CA", { timeZone: "America/Edmonton", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }).format(t) + " Calgary time";
  }
  function banner(text) {
    var p = document.getElementById("snap-note");
    if (!p) {
      p = document.createElement("p");
      p.id = "snap-note"; p.className = "tdy-fresh snap"; p.setAttribute("role", "status");
      var main = document.querySelector("main") || document.body;
      main.insertBefore(p, main.firstChild.nextSibling || null);
    }
    p.textContent = text;
  }
  function refreshSoon() {
    var last = 0;
    try { last = Number(sessionStorage.getItem(KEY) || 0); } catch (e) { /* private mode */ }
    if (Date.now() - last < 60000) return;       // reload at most once a minute, never a loop
    fetch("/api/events?fresh=1", OPTS).then(function (r) {
      if (!r.ok || r.headers.get("x-ledger-cache") === "1") return;
      try { sessionStorage.setItem(KEY, String(Date.now())); } catch (e) { /* ignore */ }
      location.reload();
    }).catch(function () { banner("Still showing the saved copy. The server did not answer yet."); });
  }

  function get() {
    return fetch("/api/events", OPTS).then(function (res) {
      if (res.headers.get("x-ledger-cache") === "1") {
        banner("Showing the saved copy from " + when(res) + ". The server is waking up; this page refreshes itself when the newest numbers arrive.");
        refreshSoon();
      }
      return res;
    });
  }
  window.Snapshot = { fetch: get };

  /* Add to Home Screen / offline copy: only registered over https (or localhost) */
  if ("serviceWorker" in navigator && (location.protocol === "https:" || location.hostname === "localhost")) {
    window.addEventListener("load", function () { navigator.serviceWorker.register("/sw.js").catch(function () { /* the site works without it */ }); });
  }
}());
