/* Past Results receipts: tap a signal, gauge, event or contract and see the real track record for that exact call.
   A slide-over drawer (bottom sheet on phones) plus a full "Past Results" section on /stock. Paper only, not advice; Direction stays 50/50.
   Reads GET /api/receipts (counted by the server from rows the PC pushed). Nothing is computed or made up here: the page only words what it is given.
   Everything is set with textContent. Works in the browser (window.Receipts) and in Node (require) for the pure helpers. */
(function (root) {
  "use strict";

  var FOOTER = "Paper receipts only \u2014 not advice. Direction stays 50/50.";
  var CUE = "Receipts";
  var HORIZONS = ["1", "5", "10"];

  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }
  function sgn(v, d) { return v == null ? "n/a" : (v >= 0 ? "+" : "\u2212") + Math.abs(v).toFixed(d == null ? 1 : d) + "%"; }
  function usd0(v) { return "$" + Math.round(Math.abs(v)).toLocaleString("en-US"); }
  function usd2(v) { return "$" + Math.abs(v).toFixed(2); }
  /* a move of p percent measured from a base close, dollars first: "$4.91 (3.5%)"; no base stored = percent only, said plainly */
  function moveSize(pct, base, withGe) {
    if (pct == null) return "n/a";
    var p = pct.toFixed(1) + "%", ge = withGe ? "\u2265 " : "";
    return base > 0 ? ge + usd2(base * pct / 100) + " (" + p + ")" : ge + p + " ($ unknown until the next update)";
  }
  function pctOrNa(v) { return v == null ? "n/a" : v.toFixed(1) + "%"; }
  function when(iso) { var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || "")); return m ? ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][+m[2] - 1] + " " + (+m[3]) + (m[1] === String(new Date().getUTCFullYear()) ? "" : ", " + m[1]) : "n/a"; }

  /* ---- pure helpers (tested without a page) ---- */
  /** Which receipts a click on a Today/Stock/Calendar event label opens. Earnings, CPI and FOMC have their own receipts; other labels have none (no tap cue is drawn). */
  function topicForEvent(label) {
    var s = String(label || "").toLowerCase();
    if (/^news: /.test(s)) return null;
    if (/earn|results|quarter/.test(s)) return "earnings";
    if (/\bcpi\b|inflation/.test(s)) return "cpi";
    if (/fomc|\bfed\b|rate decision/.test(s)) return "fomc";
    return null;
  }
  /** Big move likely vs Quiet day likely, the same split the Today page uses ("above the usual chance" or not). */
  function topicForBig(b) { return b && b.p_big != null && b.base_rate != null ? (b.p_big > b.base_rate ? "big" : "quiet") : (b && b.p_big != null ? "big" : null); }
  function callLabel(topic) { return { big: "Big move likely", quiet: "Quiet day likely", iv_cheap: "Cheap IV", iv_mid: "Mid IV", iv_expensive: "Expensive IV", earnings: "Earnings", cpi: "CPI day", fomc: "FOMC day", options: "Options paper log", iv: "IV Rank" }[topic] || topic; }

  function hitWord(r) { return r.hit == null ? "No call" : (r.hit ? "Hit" : "Miss"); }
  function moveLine(r) { return when(r.date) + " \u00B7 called \u201C" + r.called + "\u201D \u00B7 expected " + moveSize(r.expected_pct, r.base_close, true) + " \u00B7 real " + moveSize(r.actual_pct, r.base_close) + " \u00B7 " + hitWord(r); }
  function contractName(t) { return (t.type === "C" ? "Call " : "Put ") + "$" + t.strike + " \u00B7 exp " + when(t.expiry) + " \u00B7 " + t.horizon + " \u00B7 " + (t.strike_key === "near" ? "near the price" : "further out"); }
  function gradeCell(t, n) {
    var g = t.grades && t.grades[n];
    if (!g) return { text: "waiting", cls: "wait" };
    if (g.status === "missed") return { text: "no quote", cls: "wait" };
    if (g.bid != null && t.entry_ask > 0) {                      // dollars first: profit or loss on one contract (x100), then percent; entry ask -> exit bid spelled out
      var pl = (g.bid - t.entry_ask) * 100;
      return { text: (pl < 0 ? "\u2212" : "+") + usd0(pl) + " (" + sgn(g.ret_pct, 0) + ")", cls: g.ret_pct >= 0 ? "up" : "dn", detail: "Ask " + usd2(t.entry_ask) + " \u2192 Bid " + usd2(g.bid) };
    }
    return { text: sgn(g.ret_pct, 0), cls: g.ret_pct >= 0 ? "up" : "dn" };
  }

  /* ---- drawer ---- */
  var dlg = null, body = null, ttl = null, lastFocus = null, moreLink = null;
  function ensureDrawer() {
    if (dlg) return;
    dlg = el("dialog", "rc-drawer"); dlg.setAttribute("aria-labelledby", "rc-title");
    var inn = el("div", "rc-in");
    var head = el("div", "rc-head");
    ttl = el("h2", null, ""); ttl.id = "rc-title"; head.appendChild(ttl);
    var x = el("button", "rc-x", "Close"); x.type = "button"; x.addEventListener("click", close); head.appendChild(x);
    inn.appendChild(head);
    body = el("div", "rc-body"); inn.appendChild(body);
    var foot = el("div", "rc-fix");                       // stays in view under the scrolling receipts
    moreLink = el("a", "rc-more", ""); foot.appendChild(moreLink);
    foot.appendChild(el("p", "rc-foot", FOOTER));
    inn.appendChild(foot);
    dlg.appendChild(inn);
    dlg.addEventListener("click", function (e) { if (e.target === dlg) close(); });
    dlg.addEventListener("close", function () { if (lastFocus && lastFocus.focus) { try { lastFocus.focus(); } catch (e) { /* gone */ } } });
    document.body.appendChild(dlg);
  }
  function close() { if (dlg && dlg.open) dlg.close(); }

  function url(spec) {
    var q = ["ticker=" + encodeURIComponent(spec.ticker), "topic=" + encodeURIComponent(spec.topic)];
    if (spec.rank != null) q.push("rank=" + encodeURIComponent(spec.rank));
    if (spec.type) q.push("type=" + encodeURIComponent(spec.type));
    if (spec.horizon) q.push("horizon=" + encodeURIComponent(spec.horizon));
    return "/api/receipts?" + q.join("&");
  }

  function renderMoves(box, d) {
    var m = d.moves;
    var top = el("div", "rc-top");
    top.appendChild(el("span", "rc-big", m.headline));
    if (m.badge) top.appendChild(el("span", "rc-badge", m.badge));
    box.appendChild(top);
    if (m.all_stocks && m.all_stocks.n) box.appendChild(el("p", "rc-note", "All stocks together: " + m.all_stocks.headline + (m.all_stocks.badge ? " \u00B7 " + m.all_stocks.badge : "")));
    if (d.baseline) box.appendChild(el("p", "rc-note", d.baseline));
    if (!m.rows.length) { box.appendChild(el("p", "rc-empty", "No past calls of this kind stored for " + d.ticker + " yet. Receipts fill in as data is pushed; nothing is made up.")); return; }
    var list = el("ul", "rc-rows");
    m.rows.forEach(function (r) {
      var li = el("li", "rc-row rc-" + (r.hit == null ? "none" : (r.hit ? "hit" : "miss")));
      var a = el("div", "rc-r1"); a.appendChild(el("b", null, when(r.date))); a.appendChild(el("span", "rc-pill", hitWord(r))); li.appendChild(a);
      li.appendChild(el("div", "rc-r2", "Called: " + r.called));
      var c = el("div", "rc-r3");
      c.appendChild(el("span", null, "Expected " + moveSize(r.expected_pct, r.base_close, true)));
      c.appendChild(el("span", null, "Real " + moveSize(r.actual_pct, r.base_close)));
      li.appendChild(c);
      if (r.note) li.appendChild(el("div", "rc-r4", r.note));
      list.appendChild(li);
    });
    box.appendChild(list);
    if (m.shown > m.rows.length) box.appendChild(el("p", "rc-note", "Showing the newest " + m.rows.length + " of " + m.shown + "."));
  }

  function summaryTable(S) {
    var t = el("table", "rc-tbl");
    var h = el("tr"); ["", "+1 session", "+5 sessions", "+10 sessions"].forEach(function (x) { h.appendChild(el("th", null, x)); }); t.appendChild(h);
    [["Graded", function (n) { return String(S.horizons[n].graded); }], ["Average return", function (n) { return S.horizons[n].avg_ret_pct == null ? "n/a" : sgn(S.horizons[n].avg_ret_pct); }],
     ["Cleared +20%", function (n) { var c = S.horizons[n].clears["20"]; return c ? c.n + " of " + S.horizons[n].graded + " (" + c.pct + "%)" : "n/a"; }],
     ["Cleared +50%", function (n) { var c = S.horizons[n].clears["50"]; return c ? c.n + " of " + S.horizons[n].graded + " (" + c.pct + "%)" : "n/a"; }]].forEach(function (r) {
      var tr = el("tr"); tr.appendChild(el("th", null, r[0])); HORIZONS.forEach(function (n) { tr.appendChild(el("td", null, r[1](n))); }); t.appendChild(tr);
    });
    return t;
  }
  function bucketTable(S) {
    var t = el("table", "rc-tbl");
    var h = el("tr"); ["IV Rank when logged", "Logged", "+5 avg", "+5 cleared +20%"].forEach(function (x) { h.appendChild(el("th", null, x)); }); t.appendChild(h);
    ["cheap", "mid", "expensive"].forEach(function (k) {
      var b = S.buckets[k]; if (!b) return;
      var p = b.per["5"], tr = el("tr");
      tr.appendChild(el("th", null, b.label)); tr.appendChild(el("td", null, String(b.logged)));
      tr.appendChild(el("td", null, p.avg_ret_pct == null ? "n/a" : sgn(p.avg_ret_pct)));
      tr.appendChild(el("td", null, p.clears["20"] == null ? "n/a" : p.clears["20"] + "% of " + p.graded)); t.appendChild(tr);
    });
    return t;
  }

  function renderOptions(box, d, spec, reload) {
    var o = d.options, S = o.stock;
    var seg = el("div", "rc-seg");
    [["", "Call + Put"], ["C", "Calls"], ["P", "Puts"]].forEach(function (x) { var b = el("button", null, x[1]); b.type = "button"; b.setAttribute("aria-pressed", String((spec.type || "") === x[0])); b.addEventListener("click", function () { reload({ type: x[0] || null }); }); seg.appendChild(b); });
    [["", "All"], ["50d", "~50 day"], ["30d", "~30 day"]].forEach(function (x) { var b = el("button", null, x[1]); b.type = "button"; b.setAttribute("aria-pressed", String((spec.horizon || "") === x[0])); b.addEventListener("click", function () { reload({ horizon: x[0] || null }); }); seg.appendChild(b); });
    box.appendChild(seg);
    var top = el("div", "rc-top");
    top.appendChild(el("span", "rc-big", S.logged ? S.logged + " contracts logged for " + d.ticker : "Nothing logged for " + d.ticker + " yet"));
    if (S.badge) top.appendChild(el("span", "rc-badge", S.badge));
    box.appendChild(top);
    box.appendChild(el("p", "rc-note", "Entry = the ask on the day. Exit = the real closing bid 1, 5 and 10 sessions later, from the same daily Yahoo pull. A missing quote is shown as \u201Cno quote\u201D, never filled in."));
    box.appendChild(el("h3", "rc-h", d.ticker + " by itself")); box.appendChild(summaryTable(S));
    box.appendChild(el("h3", "rc-h", "All stocks, grouped by 6m IV Rank when logged" + (o.all_stocks.badge ? " \u00B7 " + o.all_stocks.badge : "")));
    box.appendChild(summaryTable(o.all_stocks)); box.appendChild(bucketTable(o.all_stocks));
    if (S.trades.length) {
      box.appendChild(el("h3", "rc-h", "Each contract (newest first)"));
      var list = el("ul", "rc-rows");
      S.trades.forEach(function (t) {
        var li = el("li", "rc-row");
        var a = el("div", "rc-r1"); a.appendChild(el("b", null, when(t.entry_date))); a.appendChild(el("span", "rc-pill", t.bucket ? { cheap: "Cheap", mid: "Mid", expensive: "Expensive" }[t.bucket] + (t.iv_rank != null ? " \u00B7 " + Math.round(t.iv_rank) : "") : "Rank n/a")); li.appendChild(a);
        li.appendChild(el("div", "rc-r2", contractName(t)));
        var c = el("div", "rc-r3"); c.appendChild(el("span", null, "Cost " + usd0(t.entry_ask * 100) + " (ask " + usd2(t.entry_ask) + " \u00D7 100)"));
        var c2 = el("div", "rc-r3 rc-r5");
        HORIZONS.forEach(function (n) { var g = gradeCell(t, n); c.appendChild(el("span", "rc-g rc-" + g.cls, "+" + n + ": " + g.text)); if (g.detail) c2.appendChild(el("span", null, "+" + n + " " + g.detail)); });
        li.appendChild(c); if (c2.firstChild) li.appendChild(c2); list.appendChild(li);
      });
      box.appendChild(list);
    }
  }

  function render(box, d, spec, reload) {
    box.textContent = "";
    box.appendChild(el("p", "rc-what", d.what));
    if (d.moves) renderMoves(box, d);
    if (d.options) { if (d.moves) box.appendChild(el("h3", "rc-h", "Options paper log")); renderOptions(box, d, spec, reload); }
  }

  /** Fill any box with the receipts for one spec (used by the drawer and the /stock section). */
  function load(box, spec, after) {
    box.textContent = "";
    box.appendChild(el("p", "rc-empty", "Loading receipts\u2026"));
    fetch(url(spec), { headers: { Accept: "application/json" }, credentials: "same-origin" })
      .then(function (r) { if (!r.ok) throw new Error("status " + r.status); return r.json(); })
      .then(function (d) {
        spec.topic = d.topic;
        render(box, d, spec, function (change) { var s2 = {}; Object.keys(spec).forEach(function (k) { s2[k] = spec[k]; }); Object.keys(change).forEach(function (k) { s2[k] = change[k]; }); load(box, s2, after); });
        if (after) after(d);
      })
      .catch(function () { box.textContent = ""; box.appendChild(el("p", "rc-empty", "Could not load the receipts. Try again in a moment.")); });
  }

  function open(spec) {
    if (typeof document === "undefined" || !spec || !spec.ticker || !spec.topic) return;
    ensureDrawer();
    lastFocus = document.activeElement;
    ttl.textContent = spec.ticker + " \u2014 " + (spec.label || callLabel(spec.topic));
    body.textContent = "";
    var content = el("div"); body.appendChild(content);
    moreLink.textContent = "Open all Past Results for " + spec.ticker; moreLink.href = "/stock/" + encodeURIComponent(spec.ticker) + "#past-results";
    if (!dlg.open) { if (dlg.showModal) dlg.showModal(); else dlg.setAttribute("open", ""); }
    load(content, { ticker: spec.ticker, topic: spec.topic, rank: spec.rank, type: spec.type, horizon: spec.horizon }, function (d) { ttl.textContent = d.title; });
  }

  /** Make any node tap-to-open. Keyboard works (Enter / Space). A small "Receipts" cue shows unless cue === false. */
  function attach(node, spec, opts) {
    if (!node || !spec || !spec.ticker || !spec.topic) return node;
    var o = opts || {};
    node.classList.add("rc-tap");
    if (!node.hasAttribute("tabindex") && node.tagName !== "BUTTON" && node.tagName !== "A") node.tabIndex = 0;
    if (node.tagName !== "BUTTON" && node.tagName !== "A") node.setAttribute("role", "button");
    node.setAttribute("aria-haspopup", "dialog");
    node.setAttribute("data-receipts", spec.topic);
    if (o.cue !== false) {
      var c = el("span", "rc-cue", CUE); c.setAttribute("aria-hidden", "true");
      node.appendChild(c);
      node.title = "Past results for this call";
    }
    function go(e) { if (e.target.closest && e.target.closest("a[href]") && e.target.closest("a[href]") !== node) return; e.preventDefault(); e.stopPropagation(); open(spec); }
    node.addEventListener("click", go);
    node.addEventListener("keydown", function (e) { if (e.key === "Enter" || e.key === " ") go(e); });
    return node;
  }

  /** Mark a node the page just built so wire() makes it tappable. Used by the gauge and contract builders, which have no ticker. */
  function mark(node, topic, extra, cue) {
    if (!node) return node;
    node.setAttribute("data-rc", topic);
    Object.keys(extra || {}).forEach(function (k) { if (extra[k] != null) node.setAttribute("data-rc-" + k, String(extra[k])); });
    node.classList.add("rc-tap");
    node.tabIndex = 0; node.setAttribute("role", "button"); node.setAttribute("aria-haspopup", "dialog");
    if (cue !== false) { var c = el("span", "rc-cue", CUE); c.setAttribute("aria-hidden", "true"); node.appendChild(c); }
    return node;
  }
  /** One delegated listener per container: any [data-rc] inside opens its receipts for `ticker`, even after the container is redrawn. */
  function wire(container, ticker) {
    if (!container || container.__rcWired) return;
    container.__rcWired = true;
    function go(e) {
      var n = e.target.closest && e.target.closest("[data-rc]");
      if (!n || !container.contains(n)) return;
      if (e.type === "keydown" && e.key !== "Enter" && e.key !== " ") return;
      if (e.target.closest("a[href], select, input")) return;
      e.preventDefault(); e.stopPropagation();
      open({ ticker: ticker, topic: n.getAttribute("data-rc"), rank: n.getAttribute("data-rc-rank"), type: n.getAttribute("data-rc-type"), horizon: n.getAttribute("data-rc-horizon") });
    }
    container.addEventListener("click", go);
    container.addEventListener("keydown", go);
  }

  /** The full "Past Results" section on /stock/NVDA: one tab per kind of call. */
  var TABS = [["big", "Big move likely"], ["quiet", "Quiet day likely"], ["iv_cheap", "Cheap IV"], ["iv_expensive", "Expensive IV"], ["iv_mid", "Mid IV"], ["earnings", "Earnings"], ["cpi", "CPI"], ["fomc", "FOMC"], ["options", "Options paper log"]];
  function mount(box, ticker, startTopic) {
    box.textContent = "";
    box.hidden = false;
    box.id = box.id || "past-results";
    box.appendChild(el("h2", "an-h", "Past Results"));
    var chips = el("div", "as-chips"); chips.appendChild(el("span", "an-pill dir", "Direction: 50/50")); chips.appendChild(el("span", "an-pill", "Paper receipts")); box.appendChild(chips);
    box.appendChild(el("p", "et-note", "What the app really called for " + ticker + " in the past, next to what the stock really did. Tap a tab."));
    var tabs = el("div", "rc-tabs"), pane = el("div", "rc-pane");
    var cur = startTopic || "big";
    function show(t) {
      cur = t;
      Array.prototype.forEach.call(tabs.children, function (b) { b.setAttribute("aria-pressed", String(b.dataset.t === t)); });
      load(pane, { ticker: ticker, topic: t });
    }
    TABS.forEach(function (x) { var b = el("button", "rc-tab", x[1]); b.type = "button"; b.dataset.t = x[0]; b.addEventListener("click", function () { show(x[0]); }); tabs.appendChild(b); });
    box.appendChild(tabs); box.appendChild(pane);
    box.appendChild(el("p", "rc-foot", FOOTER));
    show(cur);
    return { show: show };
  }

  var api = { topicForEvent: topicForEvent, topicForBig: topicForBig, callLabel: callLabel, moveLine: moveLine, moveSize: moveSize, contractName: contractName, gradeCell: gradeCell, url: url, open: open, close: close, attach: attach, mark: mark, wire: wire, mount: mount, FOOTER: FOOTER };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.Receipts = api;
})(typeof window !== "undefined" ? window : globalThis);
