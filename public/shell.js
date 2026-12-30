/* App shell for Today, Stock and Calendar. Builds the top bar (desktop tabs + ticker search + More), the 3-tab
   bottom bar (phone) and the More sheet. Display only: no data is read here except GET /api/session (is the owner
   signed in, to show the owner links; the server still guards those pages). Everything is set with textContent. */
(function () {
  "use strict";
  var SVGNS = "http://www.w3.org/2000/svg";
  var TABS = [
    { href: "/today", label: "Today", match: /^\/today\/?$/, icon: ["M4 4h7v7H4z", "M13 4h7v7h-7z", "M4 13h7v7H4z", "M13 13h7v7h-7z"] },
    { href: "/stock", label: "Stock", match: /^\/stock(\/|$)/, icon: ["M3 17l5-6 4 3 8-9", "M3 21h18"] },
    { href: "/calendar", label: "Calendar", match: /^\/calendar\/?$/, icon: ["M5 5h14a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1z", "M4 10h16", "M8 3v4", "M16 3v4"] }
  ];
  /* [href, label, one plain line]. Family pages first; experiments next; owner-only pages are added after sign-in is checked. */
  var MORE = [
    { title: "For the family", items: [["/board", "Family board", "The classic stock board: prices and plain-English notes."], ["/overview", "Overview", "Pretend-money practice accounts at a glance."], ["/watchlist", "GOD-Tier watchlist", "Graded list of stocks and why each got its grade."], ["/accounts", "Accounts", "Each practice account: picks, trades and a report card."], ["/archive", "Archive", "Stocks that were rotated off the live board."]] },
    { title: "Experiments (advanced, paper only)", items: [["/desk", "Stock Desk board", "Research cards ranked by how many signals are lit."], ["/lab", "Strategy Lab", "Compares practice strategies with SPY and QQQ."], ["/beta", "Beta list", "Early test list. Expect rough edges."]] }
  ];
  var OWNER = [["/signals", "Signals", "Paper options tickets and how they graded."], ["/desk/approve", "Approve drafts", "Review and approve draft cards."], ["/dev-status", "Dev status", "Health of the data pipes."], ["/debug", "Debug (event audits)", "Checks on the event data."]];
  var TICKER_RE = /^[A-Za-z][A-Za-z0-9.\-]{0,9}$/;
  var path = window.location.pathname;

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function icon(paths) {
    var s = document.createElementNS(SVGNS, "svg");
    s.setAttribute("viewBox", "0 0 24 24");
    s.setAttribute("aria-hidden", "true");
    paths.forEach(function (d) { var p = document.createElementNS(SVGNS, "path"); p.setAttribute("d", d); s.appendChild(p); });
    return s;
  }
  function tabLink(t, withIcon) {
    var a = el("a");
    a.href = t.href;
    if (withIcon) a.appendChild(icon(t.icon));
    a.appendChild(el("span", null, t.label));
    if (t.match.test(path)) a.setAttribute("aria-current", "page");
    return a;
  }

  /* Add to Home Screen: name, icon and full-screen look. Facts only, no data. The manifest is fetched with the login cookie. */
  (function () {
    function add(tag, attrs) { var n = document.createElement(tag); Object.keys(attrs).forEach(function (k) { n.setAttribute(k, attrs[k]); }); document.head.appendChild(n); }
    if (!document.querySelector('link[rel="manifest"]')) add("link", { rel: "manifest", href: "/manifest.webmanifest", crossorigin: "use-credentials" });
    add("link", { rel: "apple-touch-icon", href: "/icons/icon-180.png" });
    add("meta", { name: "apple-mobile-web-app-capable", content: "yes" });
    add("meta", { name: "mobile-web-app-capable", content: "yes" });
    add("meta", { name: "apple-mobile-web-app-title", content: "Ledger" });
    add("meta", { name: "apple-mobile-web-app-status-bar-style", content: "black" });
    add("meta", { name: "theme-color", content: "#07090f" });
  }());

  var tickers = [];
  try { tickers = JSON.parse(window.localStorage.getItem("ledger:tickers") || "[]"); } catch (e) { tickers = []; }

  /* top bar */
  var bar = el("header", "shell-bar");
  var brand = el("a", "shell-brand", "Ledger"); brand.href = "/today";
  bar.appendChild(brand);
  var top = el("nav", "shell-top"); top.setAttribute("aria-label", "Main");
  TABS.forEach(function (t) { top.appendChild(tabLink(t, false)); });
  bar.appendChild(top);

  var form = el("form", "shell-search"); form.setAttribute("role", "search");
  var q = el("input"); q.type = "search"; q.id = "shell-q"; q.placeholder = "Ticker, e.g. NVDA";
  q.autocomplete = "off"; q.autocapitalize = "characters"; q.spellcheck = false; q.setAttribute("aria-label", "Search a ticker");
  q.setAttribute("enterkeyhint", "go"); q.setAttribute("list", "shell-tickers");
  var dl = el("datalist"); dl.id = "shell-tickers";
  form.appendChild(q); form.appendChild(dl);
  bar.appendChild(form);

  var moreBtn = el("button", "shell-more-btn"); moreBtn.type = "button"; moreBtn.setAttribute("aria-label", "More pages"); moreBtn.setAttribute("aria-haspopup", "dialog");
  moreBtn.appendChild(icon(["M5 12h.01", "M12 12h.01", "M19 12h.01"]));
  bar.appendChild(moreBtn);

  /* bottom bar */
  var bottom = el("nav", "shell-bottom"); bottom.setAttribute("aria-label", "Main");
  TABS.forEach(function (t) { bottom.appendChild(tabLink(t, true)); });

  /* More sheet */
  var sheet = el("dialog", "shell-sheet"); sheet.setAttribute("aria-label", "More pages");
  var inner = el("div", "shell-sheet-in"); sheet.appendChild(inner);
  function moreLink(i) {
    var a = el("a"); a.href = i[0]; a.appendChild(el("b", null, i[1])); if (i[2]) a.appendChild(el("small", null, i[2]));
    return a;
  }
  function group(title, items) {
    var h = el("h2", null, title); inner.appendChild(h);
    items.forEach(function (i) { inner.appendChild(moreLink(i)); });
  }
  MORE.forEach(function (g) { group(g.title, g.items); });
  var ownerBox = el("div"); inner.appendChild(ownerBox);
  inner.appendChild(el("p", "shell-note", "Research only, not advice. All times are Calgary time."));
  var out = el("button", "shell-out", "Sign out"); out.type = "button";
  out.addEventListener("click", function () {
    fetch("/logout", { method: "POST", credentials: "same-origin" }).then(function () { window.location.href = "/login"; }, function () { window.location.href = "/login"; });
  });
  inner.appendChild(out);
  moreBtn.addEventListener("click", function () { if (sheet.showModal) sheet.showModal(); else sheet.setAttribute("open", ""); });
  sheet.addEventListener("click", function (e) { if (e.target === sheet) sheet.close(); });

  document.body.insertBefore(bar, document.body.firstChild);
  document.body.appendChild(bottom);
  document.body.appendChild(sheet);

  function fillTickers() {
    dl.textContent = "";
    tickers.forEach(function (t) { var o = el("option"); o.value = t; dl.appendChild(o); });
  }
  fillTickers();

  /* typing filters the page (Today listens); Enter opens the stock page */
  q.addEventListener("input", function () {
    document.dispatchEvent(new CustomEvent("shell:search", { detail: q.value.trim().toUpperCase() }));
  });
  form.addEventListener("submit", function (e) {
    e.preventDefault();
    var v = q.value.trim();
    if (TICKER_RE.test(v)) window.location.href = "/stock/" + encodeURIComponent(v.toUpperCase());
  });

  window.Shell = {
    /** pages that already hold the ticker list hand it over; it is kept for the search box on the next page */
    setTickers: function (list) {
      tickers = (list || []).filter(function (t) { return typeof t === "string"; }).sort();
      try { window.localStorage.setItem("ledger:tickers", JSON.stringify(tickers)); } catch (e) { /* private mode */ }
      fillTickers();
    },
    searchValue: function () { return q.value.trim().toUpperCase(); }
  };

  if (window.fetch) {
    fetch("/api/session", { headers: { Accept: "application/json" }, credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (s) {
        if (!s || s.role !== "owner") return;
        ownerBox.appendChild(el("h2", null, "Owner only"));
        OWNER.forEach(function (i) { ownerBox.appendChild(moreLink(i)); });
      })
      .catch(function () { /* the sheet still works without the owner links */ });
  }
}());
