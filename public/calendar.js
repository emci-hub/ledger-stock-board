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

  /* tight card: [date block] [ticker + title] [options +/- pill + type badge]. Source, doors and state open on tap. */
  function row(i, showTicker) {
    var kind = A.kindOf(i.label);
    var r = el("div", "cal-row " + A.KINDS[kind].cls);
    r.tabIndex = 0; r.setAttribute("role", "button"); r.setAttribute("aria-expanded", "false");
    r.appendChild(dateBlock(i));
    var what = el("div", "cal-what");
    var head = el("div", "cal-head");
    if (showTicker) { var ta = el("a", "cal-tka", i.ticker); ta.href = "/stock/" + encodeURIComponent(i.ticker); ta.addEventListener("click", function (e) { e.stopPropagation(); }); head.appendChild(ta); }
    head.appendChild(el("span", "lbl", i.label));
    what.appendChild(head);
    what.appendChild(el("p", "cal-when", (i.date_end ? "period to " + A.short(i.date_end) : A.inWords(i.days_away)) + (i.approx ? " (approx)" : "") + " · " + A.KINDS[kind].sub));
    r.appendChild(what);
    var side = el("div", "cal-side");
    if (i.implied_pct != null) side.appendChild(el("span", "cal-pm", "±" + i.implied_pct.toFixed(1) + "%"));
    side.appendChild(A.tag(kind));
    r.appendChild(side);
    var more = el("div", "cal-more"); more.hidden = true;
    var built = false;
    function toggle() {
      if (!built) {
        built = true;
        var meta = el("div", "cal-meta");
        meta.appendChild(el("span", "cal-chip " + (STATE_CLS[i.state] || ""), A.stateName(i.state)));
        if (i.manual) meta.appendChild(el("span", "cal-chip manual", "manual"));
        more.appendChild(meta);
        more.appendChild(el("p", "cal-when", i.when_text || ""));
        var bars = A.doorsBars(i);
        if (bars) more.appendChild(bars); else more.appendChild(el("p", "cal-doors", A.doorsText(i)));
        more.appendChild(el("p", "cal-src", "Source: " + i.source));
      }
      more.hidden = !more.hidden; r.setAttribute("aria-expanded", String(!more.hidden));
    }
    r.addEventListener("click", toggle);
    r.addEventListener("keydown", function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggle(); } });
    var wrap = el("div", "cal-card"); wrap.dataset.day = String(i.lands).slice(0, 10); wrap.appendChild(r); wrap.appendChild(more);
    return wrap;
  }

  /* "At a glance": one cell per day for the next 2 weeks. Heat = how many dated items land that day (a count, not a forecast). Tap a day to jump to it. */
  var DOW = ["S", "M", "T", "W", "T", "F", "S"];
  function heatStrip(items) {
    var span = Math.min(14, maxDays === 99999 ? 14 : maxDays), today = A.todayCalgary(), wrap = el("div", "cal-heat"), byDay = {};
    wrap.appendChild(el("p", "cal-heatcap", "Next " + (span >= 14 ? "2 weeks" : span + " days") + " at a glance · dated items per day"));
    wrap.setAttribute("role", "group"); wrap.setAttribute("aria-label", "Dated items per day, next " + span + " days");
    items.forEach(function (i) { var d = String(i.lands).slice(0, 10); (byDay[d] = byDay[d] || []).push(i); });
    var any = false;
    for (var n = 0; n <= span; n++) {
      var d = new Date(new Date(today + "T12:00:00Z").getTime() + n * 86400000), iso = d.toISOString().slice(0, 10), list = byDay[iso] || [];
      if (list.length) any = true;
      var cell = el("button", "cal-hc h" + Math.min(3, list.length)); cell.type = "button";
      var mx = list.reduce(function (m, i) { return i.implied_pct != null && i.implied_pct > m ? i.implied_pct : m; }, 0);
      cell.setAttribute("aria-label", A.short(iso) + ": " + list.length + " dated " + (list.length === 1 ? "item" : "items") + (mx ? ", largest options-implied move ±" + mx.toFixed(1) + "%" : ""));
      cell.appendChild(el("small", null, DOW[d.getUTCDay()]));
      cell.appendChild(el("b", null, String(d.getUTCDate())));
      cell.appendChild(el("i", null, list.length ? String(list.length) : ""));
      cell.addEventListener("click", function (day) { return function () { var t = document.querySelector('.cal-card[data-day="' + day + '"]'); if (t) t.scrollIntoView({ block: "center" }); }; }(iso));
      wrap.appendChild(cell);
    }
    return any ? wrap : null;
  }

  var RANGES = [["1W", 7], ["2W", 14], ["30D", 30], ["All", 99999]];
  var maxDays = 99999;
  function bucket(i) {
    var d = i.days_away;
    if (d <= 7) return "This week";
    if (d <= 14) return "Next week";
    if (d <= 30) return "Rest of 30 days";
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
    var keep = function (i) { return (kindFilter === "all" || A.kindOf(i.label) === kindFilter) && i.days_away <= maxDays; };
    if (!tickers.length) { box.appendChild(el("p", "ev-thin", "Nothing dated for this list yet.")); return; }
    if (view === "all") {
      var all = (cal.all || []).filter(function (i) { return tickers.indexOf(i.ticker) >= 0 && keep(i); });
      if (!all.length) { box.appendChild(el("p", "ev-thin", "Nothing dated in this window.")); return; }
      var last = "", hs = heatStrip(all);
      if (hs) box.appendChild(hs);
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
    [["all", "All"], ["earnings", "Earnings"], ["macro", "Macro"], ["opex", "OPEX"], ["speaker", "Speakers"], ["filing", "Filings"], ["policy", "Policy"]].forEach(function (f) {
      var b = el("button", "tdy-pill", f[1]);
      b.type = "button";
      b.setAttribute("aria-pressed", kindFilter === f[0] ? "true" : "false");
      b.addEventListener("click", function () { kindFilter = f[0]; pills(go); go(); });
      box.appendChild(b);
    });
  }

  function rangePills(go) {
    var box = $("ranges"); box.textContent = "";
    RANGES.forEach(function (f) {
      var b = el("button", "tdy-pill", f[0]);
      b.type = "button";
      b.setAttribute("aria-pressed", maxDays === f[1] ? "true" : "false");
      b.addEventListener("click", function () { maxDays = f[1]; rangePills(go); go(); });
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
      $("asof").textContent = "Updated " + A.mt(/[zZ]|[+-]\d\d:?\d\d$/.test(String(doc.structure.made_at || "")) ? doc.structure.made_at : String(doc.structure.made_at || "") + "Z");
      $("ctl").hidden = false;
      var go = function () { render(cal); };
      pills(go);
      rangePills(go);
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
