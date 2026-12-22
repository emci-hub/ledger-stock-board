/* "Who's looking": a name (no password) that keeps starred stocks in sync between a phone and a PC. The name is a label, not a login:
   the site login still guards every call. Stars still work with no name (this browser only). Last write wins per name.
   Everything is set with textContent. */
(function () {
  "use strict";
  var AS = window.AiStack;
  if (!AS) return;
  var WHO = "ledger:who", AT = "ledger:stars-at", DIRTY = "ledger:stars-dirty", CLAIMED = "ledger:who-claimed";
  var OPTS = { headers: { Accept: "application/json" }, credentials: "same-origin" };
  var applying = false, timer = null, box = null, panel = null;

  function ls(k, v) { try { if (v === undefined) return localStorage.getItem(k); if (v === null) localStorage.removeItem(k); else localStorage.setItem(k, v); } catch (e) { /* private mode */ } return null; }
  function name() { return ls(WHO); }
  function url(n) { return "/api/stars/" + encodeURIComponent(n); }
  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }
  function apply(list, at) {
    applying = true;
    try { AS.setStars(list); } finally { applying = false; }
    if (at) ls(AT, at);
  }

  function push() {
    var n = name(); if (!n) return Promise.resolve();
    return fetch(url(n), { method: "PUT", headers: { "Content-Type": "application/json", Accept: "application/json" }, credentials: "same-origin", body: JSON.stringify({ stars: AS.getStars() }) })
      .then(function (r) { return r.ok ? r.json() : Promise.reject(new Error("status " + r.status)); })
      .then(function (d) { ls(DIRTY, null); ls(AT, d.updatedAt); paint(); })
      .catch(function () { /* stays marked as not yet saved; the next page load tries again */ });
  }
  function pull() {
    var n = name(); if (!n) return Promise.resolve();
    return fetch(url(n), OPTS).then(function (r) { return r.ok ? r.json() : null; }).then(function (d) {
      if (!d) return;
      var local = AS.getStars(), first = ls(CLAIMED) !== n.toLowerCase();
      if (first) {                                           // first time this browser uses this name: keep both lists
        var merged = d.stars.slice();
        local.forEach(function (t) { if (merged.indexOf(t) < 0) merged.push(t); });
        ls(CLAIMED, n.toLowerCase());
        apply(merged, d.updatedAt);
        if (merged.length !== d.stars.length) { ls(DIRTY, "1"); return push(); }
        return;
      }
      if (ls(DIRTY) === "1") return push();                  // this browser changed stars while offline
      if (d.updatedAt && d.updatedAt !== ls(AT)) apply(d.stars, d.updatedAt);
    }).catch(function () { /* offline: stars keep working in this browser */ });
  }

  document.addEventListener("stars:change", function () {
    if (applying || !name()) return;
    ls(DIRTY, "1");
    clearTimeout(timer);
    timer = setTimeout(push, 500);
  });

  function setName(n) {
    var prev = name();
    ls(WHO, n);
    ls(DIRTY, null); ls(AT, null);
    if (prev && prev.toLowerCase() !== n.toLowerCase()) { ls(CLAIMED, null); apply([], null); }   // another person's list never leaks into this one
    paint();
    return pull();
  }
  function signOut() { ls(WHO, null); ls(CLAIMED, null); ls(DIRTY, null); ls(AT, null); paint(); }

  function paint() {
    if (!box) return;
    box.textContent = "";
    var n = name();
    var b = el("button", "as-whobtn", n ? "Looking as " + n : "Who\u2019s looking? Pick your name");
    b.type = "button"; b.setAttribute("aria-expanded", panel && !panel.hidden ? "true" : "false");
    b.addEventListener("click", function () { togglePanel(); });
    box.appendChild(b);
    if (n) box.appendChild(el("span", "as-whonote", ls(DIRTY) === "1" ? "saving\u2026" : "stars synced"));
    if (panel) box.appendChild(panel);
  }
  function togglePanel() {
    if (panel && !panel.hidden) { panel.hidden = true; paint(); return; }
    panel = el("div", "as-whopanel"); panel.hidden = false;
    panel.appendChild(el("p", "as-whohelp", "Pick your name so your starred stocks follow you to your phone and PC. It is a label, not a password."));
    var list = el("div", "as-whonames");
    panel.appendChild(list);
    function nameBtn(n) {
      var x = el("button", "tdy-pill", n); x.type = "button";
      x.setAttribute("aria-pressed", name() && name().toLowerCase() === n.toLowerCase() ? "true" : "false");
      x.addEventListener("click", function () { setName(n).then(function () { panel.hidden = true; paint(); }); });
      return x;
    }
    fetch("/api/stars/profiles", OPTS).then(function (r) { return r.ok ? r.json() : { names: [] }; }).then(function (d) {
      (d.names || []).forEach(function (n) { list.appendChild(nameBtn(n)); });
    }).catch(function () { /* no list: a new name can still be typed */ });
    var form = el("form", "as-whoform");
    var inp = el("input"); inp.type = "text"; inp.maxLength = 20; inp.placeholder = "Add a name"; inp.setAttribute("aria-label", "Add a name"); inp.autocomplete = "off";
    var go = el("button", "tdy-btn", "Use this name"); go.type = "submit";
    var msg = el("span", "as-whomsg"); msg.setAttribute("role", "status");
    form.appendChild(inp); form.appendChild(go); form.appendChild(msg);
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      var v = inp.value.trim().replace(/\s+/g, " ");
      if (!/^[A-Za-z0-9][A-Za-z0-9 .'-]{0,19}$/.test(v)) { msg.textContent = "Use 1 to 20 letters, numbers or spaces."; return; }
      setName(v).then(function () { return push(); }).then(function () { panel.hidden = true; paint(); });
    });
    panel.appendChild(form);
    if (name()) { var so = el("button", "tdy-btn", "Stop syncing on this device"); so.type = "button"; so.addEventListener("click", function () { signOut(); panel.hidden = true; paint(); }); panel.appendChild(so); }
    paint();
  }

  function mount() {
    box = document.getElementById("who");
    if (!box) return;
    box.classList.add("as-who");
    paint();
    pull();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mount); else mount();
  window.Who = { name: name, pull: pull };
}());
