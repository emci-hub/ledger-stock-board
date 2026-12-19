/* Key dates board: reads doc.structure.calendar from /api/events. Same colours, tags and wording as the stock page (anchors.js).
   Display only: it never picks a door and never states a trade. Text is set with textContent only. */
(function () {
  "use strict";
  var A = window.Anchors;
  function $(id) { return document.getElementById(id); }
  var el = A.el;
  var STATE_CLS = { wait: "wait", good: "good", bad: "bad" };
  var kindFilter = "all";
  var query = "";

  function dateBlock(i) {
    var p = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(i.lands));
    var w = el("div", "cal-date");
    w.appendChild(el("b", null, p ? String(+p[3]) : "?"));
    w.appendChild(el("span", null, A.short(i.lands).split(" ")[0]));
    return w;
  }

  function row(i, showTicker) {
    var kind = A.kindOf(i.label);
    var r = el("div", "cal-row " + A.KINDS[kind].cls);
    r.appendChild(dateBlock(i));
    var what = el("div", "cal-what");
    var head = el("div", "cal-head");
    head.appendChild(A.tag(kind));
    if (showTicker) { var ta = el("a", "cal-tka", i.ticker); ta.href = "/stock/" + encodeURIComponent(i.ticker); head.appendChild(ta); }
    head.appendChild(el("span", "lbl", i.label));
    what.appendChild(head);
    var when = i.when_text + (i.approx ? " (approx)" : "") + " · " + (i.date_end ? "period to " + i.date_end : A.inWords(i.days_away));
    what.appendChild(el("p", "cal-when", when));
    var meta = el("div", "cal-meta");
    meta.appendChild(el("span", "cal-chip " + (STATE_CLS[i.state] || ""), A.stateName(i.state)));
    if (i.manual) meta.appendChild(el("span", "cal-chip manual", "manual"));
    if (i.implied_pct != null) meta.appendChild(el("span", null, "Options imply about ±" + i.implied_pct.toFixed(1) + "%"));
    what.appendChild(meta);
    var bars = A.doorsBars(i);
    if (bars) what.appendChild(bars); else what.appendChild(el("p", "cal-doors", A.doorsText(i)));
    what.appendChild(el("p", "cal-src", "Source: " + i.source));
    r.appendChild(what);
    return r;
  }

  function bucket(i) {
    var d = i.days_away;
    if (d <= 7) return "This week";
    if (d <= 30) return "Next 30 days";
    return "Later";
  }

  function render(cal) {
    var onlyWatch = $("only-watch").checked;
    var view = document.querySelector("input[name=view]:checked").value;
    var watch = {};
    (cal.watch || []).forEach(function (t) { watch[t] = true; });
    var box = $("cal"), warn = $("warn");
    box.textContent = ""; warn.textContent = "";
    var tickers = Object.keys(cal.by_ticker || {}).filter(function (t) { return (!onlyWatch || watch[t]) && (!query || t.indexOf(query) >= 0); });
    tickers.forEach(function (t) {
      (cal.by_ticker[t].clusters || []).forEach(function (c) { warn.appendChild(el("div", "cal-warn", t + ": several dates close together (" + c.labels.join("; ") + "). Expect a bigger-than-usual stretch, direction unknown.")); });
    });
    var keep = function (i) { return kindFilter === "all" || A.kindOf(i.label) === kindFilter; };
    if (!tickers.length) { box.appendChild(el("p", "ev-thin", "Nothing dated for this list yet.")); return; }
    if (view === "all") {
      var all = (cal.all || []).filter(function (i) { return tickers.indexOf(i.ticker) >= 0 && keep(i); });
      if (!all.length) { box.appendChild(el("p", "ev-thin", "No dates of that type.")); return; }
      var last = "";
      all.forEach(function (i) {
        var b = bucket(i);
        if (b !== last) { box.appendChild(el("h2", "cal-day", b)); last = b; }
        box.appendChild(row(i, true));
      });
    } else {
      tickers.sort(function (a, b) { return cal.by_ticker[a].next.lands < cal.by_ticker[b].next.lands ? -1 : 1; }).forEach(function (t) {
        var items = cal.by_ticker[t].items.filter(keep);
        if (!items.length) return;
        var n = cal.by_ticker[t].next;
        var h = el("h2", "cal-stock");
        var a = el("a", "cal-tka", t); a.href = "/stock/" + encodeURIComponent(t);
        h.appendChild(a);
        h.appendChild(document.createTextNode(": next is " + n.label + ", " + (n.days_away === 0 ? "today" : A.inWords(n.days_away))));
        box.appendChild(h);
        items.forEach(function (i) { box.appendChild(row(i, false)); });
      });
    }
  }

  function pills(go) {
    var box = $("kinds"); box.textContent = "";
    [["all", "All"], ["earnings", "Earnings"], ["macro", "Macro"], ["opex", "OPEX"], ["speaker", "Speakers"], ["filing", "Filings"]].forEach(function (f) {
      var b = el("button", "tdy-pill", f[1]);
      b.type = "button";
      b.setAttribute("aria-pressed", kindFilter === f[0] ? "true" : "false");
      b.addEventListener("click", function () { kindFilter = f[0]; pills(go); go(); });
      box.appendChild(b);
    });
  }

  fetch("/api/events", { headers: { Accept: "application/json" }, credentials: "same-origin" })
    .then(function (r) { return r.status === 404 ? null : r.json(); })
    .then(function (doc) {
      var cal = doc && doc.structure && doc.structure.calendar;
      if (!doc) { $("state-msg").textContent = "No snapshot yet: the first one has not been pushed."; return; }
      if (!cal || cal.error) { $("state-msg").textContent = cal && cal.error ? "The calendar could not be built: " + cal.error : "No key-dates board in the latest snapshot yet."; return; }
      $("state-msg").textContent = "";
      $("asof").textContent = "Board of " + cal.today + " · made " + String((doc.structure.made_at || "")).slice(0, 16).replace("T", " ") + " UTC";
      $("ctl").hidden = false;
      var go = function () { render(cal); };
      pills(go);
      if (window.Shell) window.Shell.setTickers(Object.keys(cal.by_ticker || {}));
      document.addEventListener("shell:search", function (e) { query = e.detail || ""; go(); });
      if (window.Shell && window.Shell.searchValue()) query = window.Shell.searchValue();
      $("only-watch").addEventListener("change", go);
      Array.prototype.forEach.call(document.querySelectorAll("input[name=view]"), function (x) { x.addEventListener("change", go); });
      var n = $("notes");
      (cal.rules || []).forEach(function (t) { n.appendChild(el("p", "ev-thin", t)); });
      go();
    })
    .catch(function () { $("state-msg").textContent = "Could not load the calendar."; });
})();
