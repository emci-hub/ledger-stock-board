/**
 * Marks the current tab from the address, and keeps that tab inside the
 * header when the row scrolls sideways on a phone. Does not change page data.
 *
 * Also makes sure every page's nav has the Stock Desk link, and adds the
 * owner-only Signals link when the owner is signed in (GET /api/session).
 * The server still guards /signals; this only decides whether to show the link.
 */
(function () {
  "use strict";

  var nav = document.querySelector("nav.site-nav");
  if (!nav) return;

  var path = window.location.pathname.replace(/\/+$/, "") || "/";

  function addLink(href, text, attrs) {
    if (nav.querySelector("a[href='" + href + "']")) return null;
    var a = document.createElement("a");
    a.href = href;
    a.textContent = text;
    for (var k in attrs || {}) a.setAttribute(k, attrs[k]);
    nav.appendChild(a);
    return a;
  }

  function markCurrent() {
    var links = Array.prototype.slice.call(nav.querySelectorAll("a[href]"));
    var match = null;
    for (var i = 0; i < links.length; i++) {
      var href = links[i].getAttribute("href");
      if (href === path || (href !== "/" && path.indexOf(href + "/") === 0 && !match)) match = links[i];
    }
    if (match) {
      for (var j = 0; j < links.length; j++) {
        if (links[j] === match) links[j].setAttribute("aria-current", "page");
        else links[j].removeAttribute("aria-current");
      }
    }
    var current = nav.querySelector("[aria-current='page']");
    if (!current || nav.scrollWidth <= nav.clientWidth + 1) return;
    var target = current.offsetLeft - (nav.clientWidth - current.offsetWidth) / 2;
    nav.scrollLeft = target > 0 ? target : 0;
  }

  addLink("/desk", "Stock Desk");
  addLink("/today", "Today");
  addLink("/events", "Event Desk");
  addLink("/calendar", "Critical dates");
  markCurrent();

  if (!window.fetch) return;
  fetch("/api/session", { headers: { Accept: "application/json" }, credentials: "same-origin" })
    .then(function (r) { return r.ok ? r.json() : null; })
    .then(function (s) {
      var signals = nav.querySelector("a[href='/signals']");
      if (s && s.role === "owner") {
        addLink("/signals", "Signals", { "data-owner": "1", title: "Owner only" });
        markCurrent();
      } else if (signals && path !== "/signals") {
        signals.parentNode.removeChild(signals);
      }
    })
    .catch(function () { /* nav still works without the owner link */ });
})();
