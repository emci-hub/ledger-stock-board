/* Critical dates board: reads structure.calendar from /api/events. Display only: it never picks a door and never states a trade. */
(function () {
  "use strict";
  function $(id) { return document.getElementById(id); }
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function pct(p) { return p == null ? "?" : Math.round(p * 100) + "%"; }
  function mv(m) { return m == null ? "size n/a" : (m > 0 ? "+" : "") + m.toFixed(1) + "%"; }
  var STATE = { wait: "wait: could go either way", good: "good", bad: "bad" };

  function doors(i) {
    if (i.kind !== "binary") return "One-sided date (" + (i.state === "bad" ? "leans bad" : "leans good") + "), the other door is not hidden: it can still go the other way.";
    if (i.thin || !i.good || !i.bad || i.good.p == null) return "Both doors: too few past cases, no percentage stated.";
    return "Both doors: up " + pct(i.good.p) + " (avg " + mv(i.good.move) + ", " + i.good.n + " cases) / down " + pct(i.bad.p) + " (avg " + mv(i.bad.move) + ", " + i.bad.n + " cases).";
  }

  function row(i, showTicker) {
    var r = el("div", "cal-row");
    var w = el("div", "cal-when");
    w.appendChild(el("strong", null, i.when_text + (i.approx ? " (approx)" : "")));
    w.appendChild(el("span", null, i.date_end ? "period to " + i.date_end : (i.days_away === 0 ? "today" : i.days_away === 1 ? "tomorrow" : i.days_away + " days away")));
    r.appendChild(w);
    var tk = el("div", "cal-tk");
    if (showTicker) { var ta = el("a", "cal-tka", i.ticker); ta.href = "/stock/" + encodeURIComponent(i.ticker); tk.appendChild(ta); }
    r.appendChild(tk);
    var what = el("div", "cal-what");
    what.appendChild(el("span", "lbl", i.label));
    var meta = el("div", "cal-meta");
    meta.appendChild(el("span", "cal-chip " + i.state, STATE[i.state] || i.state));
    if (i.manual) meta.appendChild(el("span", "cal-chip manual", "manual"));
    meta.appendChild(el("span", null, doors(i)));
    if (i.implied_pct != null) meta.appendChild(el("span", null, "Options imply about ±" + i.implied_pct.toFixed(1) + "%"));
    meta.appendChild(el("span", null, "Source: " + i.source));
    what.appendChild(meta);
    r.appendChild(what);
    return r;
  }

  var query = "";
  var current = null;

  function render(cal) {
    current = cal;
    var onlyWatch = $("only-watch").checked;
    var view = document.querySelector("input[name=view]:checked").value;
    var watch = {};
    (cal.watch || []).forEach(function (t) { watch[t] = true; });
    var box = $("cal"), warn = $("warn");
    box.textContent = ""; warn.textContent = "";
    var tickers = Object.keys(cal.by_ticker || {}).filter(function (t) { return (!onlyWatch || watch[t]) && (!query || t.indexOf(query) >= 0); });
    tickers.forEach(function (t) {
      (cal.by_ticker[t].clusters || []).forEach(function (c) { warn.appendChild(el("div", "cal-warn", t + ": " + c.text + " (" + c.labels.join("; ") + ")")); });
    });
    if (!tickers.length) { box.appendChild(el("p", "ev-thin", "Nothing dated for this list yet.")); return; }
    if (view === "all") {
      var all = (cal.all || []).filter(function (i) { return tickers.indexOf(i.ticker) >= 0; });
      var last = "";
      all.forEach(function (i) {
        var m = i.lands.slice(0, 7);
        if (m !== last) { box.appendChild(el("h2", "cal-day", new Date(m + "-15").toLocaleString("en-US", { month: "long", year: "numeric" }))); last = m; }
        box.appendChild(row(i, true));
      });
    } else {
      tickers.sort(function (a, b) { return cal.by_ticker[a].next.lands < cal.by_ticker[b].next.lands ? -1 : 1; }).forEach(function (t) {
        var n = cal.by_ticker[t].next;
        box.appendChild(el("h2", "cal-stock", t + ": next is " + n.when_text + " (" + (n.days_away === 0 ? "today" : n.days_away + " days") + "), " + n.label));
        cal.by_ticker[t].items.forEach(function (i) { box.appendChild(row(i, false)); });
      });
    }
  }

  fetch("/api/events", { headers: { Accept: "application/json" }, credentials: "same-origin" })
    .then(function (r) { return r.status === 404 ? null : r.json(); })
    .then(function (doc) {
      var cal = doc && doc.structure && doc.structure.calendar;
      if (!doc) { $("state-msg").textContent = "No snapshot yet: the first one has not been pushed."; return; }
      if (!cal || cal.error) { $("state-msg").textContent = cal && cal.error ? "The calendar could not be built: " + cal.error : "No critical-dates board in the latest snapshot yet."; return; }
      $("state-msg").textContent = "";
      $("asof").textContent = "Board of " + cal.today + " · made " + String((doc.structure.made_at || "")).slice(0, 16).replace("T", " ") + " UTC";
      $("ctl").hidden = false;
      var go = function () { render(cal); };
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
