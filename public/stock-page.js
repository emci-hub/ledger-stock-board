/* Stock page: price chart with event markers, upcoming and recent events, speaker context and sourced links for one
   ticker, read from /api/events (the same payload Today uses). No new data path, no model, no AI. Direction stays 50/50.
   /stock with no ticker shows a picker. The Stock Desk card (stock.js) sits below, collapsed. Text via textContent only. */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function pct(x, d) { return x == null ? "n/a" : (x * 100).toFixed(d == null ? 0 : d) + "%"; }
  var POOLS = { RESULTS_OUTLOOK: "Results and outlook", DISTRESS_AND_FUNDING: "Distress and funding",
    ACCOUNTING_LEGAL_RISK: "Accounting, legal, risk", LEADERSHIP: "Leadership", OTHER: "Other",
    GOOD_RESULTS: "Good: beats and raised guidance", GOOD_CAPITAL: "Good: buybacks and dividend raises",
    GOOD_BUSINESS: "Good: contracts, approvals, partnerships", GOOD_READER_TONE: "Good: reader read it as good news" };
  function tierName(t) { return t === "confirmed" ? "Confirmed bad news" : t === "good" ? "Good news (rule-based, not reader-validated)" : "Watch (soft list, not graded)"; }

  var parts = location.pathname.split("/").filter(Boolean);
  var ticker = parts.length > 1 ? decodeURIComponent(parts[parts.length - 1]).toUpperCase() : "";
  var narrow = window.matchMedia ? window.matchMedia("(max-width: 760px)").matches : false;
  var doc = null;

  function remember(t) {
    try {
      var list = JSON.parse(localStorage.getItem("ledger:recent") || "[]").filter(function (x) { return x !== t; });
      list.unshift(t);
      localStorage.setItem("ledger:recent", JSON.stringify(list.slice(0, 8)));
    } catch (e) { /* private mode */ }
  }
  function recent() {
    try { return JSON.parse(localStorage.getItem("ledger:recent") || "[]"); } catch (e) { return []; }
  }

  function chip(t, cards) {
    var a = el("a", "sk-chip", t);
    a.href = "/stock/" + encodeURIComponent(t);
    var c = (cards || []).filter(function (x) { return x.ticker === t; })[0];
    if (c && c.price) a.appendChild(el("span", null, String(c.price.close)));
    return a;
  }

  function picker(cards) {
    $("pick").hidden = false;
    var r = recent().filter(function (t) { return cards.some(function (c) { return c.ticker === t; }); });
    var rb = $("recent"); rb.textContent = "";
    if (r.length) {
      rb.appendChild(el("h2", "sk-h", "Last viewed"));
      var row = el("div", "sk-chips");
      r.forEach(function (t) { row.appendChild(chip(t, cards)); });
      rb.appendChild(row);
    }
    var box = $("all"); box.textContent = "";
    box.appendChild(el("h2", "sk-h", "All " + cards.length + " AI stocks"));
    var grid = el("div", "sk-chips");
    cards.map(function (c) { return c.ticker; }).sort().forEach(function (t) { grid.appendChild(chip(t, cards)); });
    box.appendChild(grid);
  }

  function upcoming(t, c) {
    var box = $("upcoming"); box.textContent = "";
    var cal = doc.structure && doc.structure.calendar && doc.structure.calendar.by_ticker && doc.structure.calendar.by_ticker[t];
    var items = cal && cal.items ? cal.items : [];
    if (items.length) {
      var ul = el("ul", "sk-list");
      items.slice(0, 8).forEach(function (i) {
        var li = el("li");
        var when = i.when_text + (i.approx ? " (approx)" : "") + (i.days_away != null ? (i.days_away === 0 ? ", today" : ", " + i.days_away + " days away") : "");
        li.appendChild(el("strong", null, when));
        li.appendChild(el("span", null, " " + i.label));
        li.appendChild(el("span", "sk-src", " [Source: " + i.source + (i.manual ? "; typed from desk notes" : "") + "]"));
        ul.appendChild(li);
      });
      box.appendChild(ul);
    } else if (c && c.events && c.events.length) {
      var ul2 = el("ul", "sk-list");
      c.events.forEach(function (e) {
        var li = el("li");
        li.appendChild(el("strong", null, e.lands));
        li.appendChild(el("span", null, " " + e.label));
        li.appendChild(el("span", "sk-src", " [" + e.source + "]"));
        ul2.appendChild(li);
      });
      box.appendChild(ul2);
    } else {
      box.appendChild(el("p", "ev-thin", "No dated event in the stored board."));
    }
    var link = el("a", "sk-more", "All critical dates");
    link.href = "/calendar";
    box.appendChild(link);
  }

  function eventLine(e) {
    var li = el("li");
    li.appendChild(el("strong", null, e.day0));
    li.appendChild(el("span", null, " " + tierName(e.tier) + " · " + (POOLS[e.pool] || e.pool)));
    li.appendChild(el("span", "sk-src", " · Day 0 move " + (e.day0_move_x == null ? "unavailable" : e.day0_move_x + "× normal") + " · " + (e.cell_events != null ? e.cell_events + " similar past events" : "no group count")));
    return li;
  }

  function recentEvents(t) {
    var box = $("recent-ev"); box.textContent = "";
    var list = (doc.cards || []).filter(function (c) { return c.ticker === t; }).sort(function (a, b) { return a.day0 < b.day0 ? 1 : -1; }).slice(0, 8);
    if (!list.length) { box.appendChild(el("p", "ev-thin", "No reader-labelled event for this stock in the stored data.")); return; }
    var ul = el("ul", "sk-list");
    list.forEach(function (e) { ul.appendChild(eventLine(e)); });
    box.appendChild(ul);
  }

  function showEvent(e) {
    var box = $("chart-detail"); box.textContent = "";
    var p = el("p", null, (e.category ? String(e.category).replace(/_/g, " ") + " · " : "") + e.day0 + " · " + tierName(e.tier) + " · grade " + (e.grade == null ? "unavailable" : e.grade) + " · Day 0 move " + (e.x == null ? "unavailable" : e.x + "× normal"));
    box.appendChild(p);
    var ctx = e.context || {};
    box.appendChild(el("p", "sk-src", "Volume " + (ctx.volume_x == null ? "unavailable" : ctx.volume_x + "× normal") + " · last earnings surprise " + (ctx.last_earnings_surprise_pct == null ? "unavailable" : ctx.last_earnings_surprise_pct + "%")));
  }

  function context(c) {
    var sp = $("speakers"); sp.textContent = "";
    if (c && c.speakers && c.speakers.length) {
      sp.appendChild(el("h2", "sk-h", "Speaker context (not a forecast)"));
      var ul = el("ul", "sk-list");
      c.speakers.forEach(function (s) {
        ul.appendChild(el("li", null, s.speaker + " · " + s.kind.replace(/_/g, " ") + " · " + s.date + " · power " + s.power + " of 3 (" + s.power_basis + ") · earlier events " + s.earlier_events + ": " + s.track));
      });
      sp.appendChild(ul);
    }
    var lk = $("links"); lk.textContent = "";
    if (c && c.links && c.links.length) {
      lk.appendChild(el("h2", "sk-h", "Linked names (sourced facts, no percentages)"));
      var ul2 = el("ul", "sk-list");
      c.links.forEach(function (l) {
        var li = el("li");
        var a = el("a", null, l.relation.replace(/_/g, " ") + ": " + (l.direction === "from" ? "to " : "from ") + l.other);
        a.href = l.source; a.rel = "noopener noreferrer"; a.target = "_blank";
        li.appendChild(a);
        li.appendChild(el("span", "sk-src", " [" + l.status + ", retrieved " + l.retrieved + "]"));
        ul2.appendChild(li);
      });
      lk.appendChild(ul2);
    }
  }

  function evidence(c) {
    var T = doc.today || {};
    var body = $("sheet-body"); body.textContent = "";
    $("sheet-title").textContent = "Evidence for " + c.ticker;
    var keys = ["big_move", "direction"];
    if (c.speakers && c.speakers.length) keys.push("witness");
    if (c.links && c.links.length) keys.push("links");
    var dl = el("dl");
    keys.forEach(function (k) {
      var e = T.evidence && T.evidence[k];
      if (!e) return;
      var row = el("div", "tdy-ev");
      row.appendChild(el("dt", null, e.claim));
      row.appendChild(el("dd", null, "Test: " + e.test));
      row.appendChild(el("dd", null, "Result: " + e.result));
      row.appendChild(el("dd", null, "Verdict: " + e.verdict));
      row.appendChild(el("dd", null, "Written down in: " + e.doc));
      dl.appendChild(row);
    });
    body.appendChild(dl);
    var dlg = $("sheet");
    if (dlg.showModal) dlg.showModal(); else dlg.setAttribute("open", "");
  }

  function stockView(t) {
    var cards = (doc.today && doc.today.cards) || [];
    var c = cards.filter(function (x) { return x.ticker === t; })[0] || null;
    document.title = "Ledger — " + t;
    remember(t);
    $("ev").hidden = false;
    $("ev-title").textContent = t;
    $("ev-px").textContent = c && c.price ? c.price.close + " · close of " + c.price.date : "no price file";
    var big = $("ev-big"); big.textContent = "";
    var b = c && c.big_move;
    if (b && b.p_big != null) {
      var m = el("div", "tdy-meter");
      m.setAttribute("role", "img");
      m.setAttribute("aria-label", "Chance of a big move " + pct(b.p_big) + "; usual " + pct(b.base_rate));
      var f = el("span", "tdy-fill"); f.style.width = Math.max(0, Math.min(100, b.p_big * 100)) + "%"; m.appendChild(f);
      if (b.base_rate != null) { var bs = el("span", "tdy-base"); bs.style.left = Math.max(0, Math.min(100, b.base_rate * 100)) + "%"; m.appendChild(bs); }
      big.appendChild(m);
      big.appendChild(el("p", "tdy-line", "Chance of a big move over the next 5 sessions: " + pct(b.p_big) + " (usual " + pct(b.base_rate) + "). Otherwise a quiet stretch."));
      big.appendChild(el("p", "tdy-src", "Guess made " + b.made_at + " from the close of " + b.feature_date + (b.before_bell ? " (before the bell)" : " (after the bell, not scored)")));
    } else {
      big.appendChild(el("p", "tdy-line ev-thin", "No big-move guess stored for this name yet."));
    }
    big.appendChild(el("p", "tdy-dir", "Direction: " + (c ? c.direction : "50/50")));
    var ch = doc.charts && doc.charts[t];
    var chartBox = $("chart"); chartBox.textContent = "";
    if (ch && ch.close && window.EventChart && window.EventChart.draw(chartBox, ch, { ticker: t, sessions: narrow ? 120 : 260, onEvent: showEvent })) {
      /* drawn */
    } else {
      chartBox.appendChild(el("p", "ev-thin", "No price chart is stored for " + t + "."));
    }
    upcoming(t, c);
    recentEvents(t);
    context(c);
    if (c) {
      $("ev-evidence").addEventListener("click", function () { evidence(c); });
      $("sheet-close").addEventListener("click", function () { $("sheet").close(); });
    } else {
      $("ev-evidence").hidden = true;
    }
  }

  fetch("/api/events", { headers: { Accept: "application/json" }, credentials: "same-origin" })
    .then(function (r) { if (r.status === 404) return null; if (!r.ok) throw new Error("status " + r.status); return r.json(); })
    .then(function (d) {
      doc = d;
      var cards = d && d.today && d.today.cards ? d.today.cards : [];
      if (!d || !cards.length) {
        $("state-msg").textContent = ticker ? "" : "The board has not been pushed yet.";
        if (!ticker) return;
        // still show the page: the Stock Desk card below may exist even without a board
        $("ev").hidden = false; $("ev-title").textContent = ticker; $("chart").appendChild(el("p", "ev-thin", "No board is stored yet, so no chart or events."));
        $("ev-evidence").hidden = true;
        return;
      }
      $("state-msg").textContent = "";
      if (window.Shell) window.Shell.setTickers(cards.map(function (c) { return c.ticker; }));
      if (ticker) stockView(ticker); else picker(cards);
    })
    .catch(function () { $("state-msg").textContent = "Could not load the board."; });
}());
