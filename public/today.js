/* Today board. Reads /api/events (doc.today). Every value is set with textContent (nothing from the data is parsed as HTML).
   Only what the tests earned is shown as a number; anything missing is said to be missing. */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function pct(x, d) { return x == null ? "n/a" : (x * 100).toFixed(d == null ? 1 : d) + "%"; }
  function sgn(x, d) { return x == null ? "n/a" : (x >= 0 ? "+" : "") + (x * 100).toFixed(d == null ? 2 : d) + "%"; }

  /* Weekdays between a date and today in Calgary; more than one behind = STALE. Holidays are unknown here, so it errs toward showing the badge. */
  function weekdaysBehind(iso) {
    var today = new Intl.DateTimeFormat("en-CA", { timeZone: "America/Edmonton" }).format(new Date());
    var d = new Date(iso + "T12:00:00Z"), end = new Date(today + "T12:00:00Z"), n = 0;
    if (isNaN(d) || isNaN(end)) return null;
    while (d < end) { d = new Date(d.getTime() + 86400000); var w = d.getUTCDay(); if (w !== 0 && w !== 6) n += 1; }
    return n;
  }

  var T = null;

  function weather(w) {
    var box = $("weather");
    box.textContent = "";
    if (!w || !w.available) { box.appendChild(el("p", "ev-thin", "Market weather is not available: " + ((w && w.note) || "no data") + ".")); return; }
    var det = el("details");
    det.open = true;                                              // the tape must be readable in a few seconds on every screen; the summary stays tappable to fold it
    var sum = el("summary", null, "Market weather, session of " + w.session + " (context, not a forecast)");
    det.appendChild(sum);
    var g = el("div", "wx-grid");
    function tile(label, value, sub) {
      var t = el("div", "wx-tile");
      t.appendChild(el("span", null, label));
      t.appendChild(el("b", null, value));
      if (sub) t.appendChild(el("span", null, sub));
      g.appendChild(t);
    }
    var gp = w.gaps_at_open || {}, oc = w.open_to_close || {};
    tile("SPY gap at the open", sgn(gp.SPY), "open to close " + sgn(oc.SPY));
    tile("QQQ gap at the open", sgn(gp.QQQ), "open to close " + sgn(oc.QQQ));
    tile("SMH gap at the open", sgn(gp.SMH), "open to close " + sgn(oc.SMH));
    tile("VIX prior close", w.vix_prior_close == null ? "n/a" : String(w.vix_prior_close), "1-day change " + sgn(w.vix_chg1_prior));
    tile("AI names above their 20-day average", pct(w.breadth_above20_prior_close, 0), "at the prior close, of " + w.names_in_breadth + " names");
    tile("AI names gapping up", pct(w.breadth_gap_up, 0), "at the open of " + w.session);
    det.appendChild(g);
    det.appendChild(el("p", "wx-note", w.label));
    if (w.note) det.appendChild(el("p", "wx-note", w.note));
    var behind = weekdaysBehind(w.session);
    if (behind != null && behind > 1) {
      var s = el("span", "tdy-tag warn", "STALE: this weather is " + behind + " sessions old (Calgary date)");
      s.setAttribute("role", "status");
      det.appendChild(s);
    }
    box.appendChild(det);
  }

  function record(r) {
    var box = $("record");
    box.textContent = "";
    if (!r) return;
    var p = el("p", "tdy-line");
    p.textContent = r.top_fifth_big_share != null
      ? "Track record (graded, before-bell guesses): of the days in the top fifth of guesses, " + pct(r.top_fifth_big_share, 0) + " were big (n=" + r.n_top + "); the rest, " + pct(r.others_big_share, 0) + " (n=" + r.n_others + ")."
      : (r.note || "No record yet.");
    box.appendChild(p);
  }

  function section(title, items, render) {
    var s = el("div", "tdy-sec");
    s.appendChild(el("h4", null, title));
    var ul = el("ul");
    items.forEach(function (x) { var li = el("li"); render(li, x); ul.appendChild(li); });
    s.appendChild(ul);
    return s;
  }

  function card(c) {
    var d = el("article", "tdy-card");
    var h = el("div", "tdy-head");
    h.appendChild(el("h3", null, c.ticker));
    if (c.price) h.appendChild(el("span", "tdy-px", c.price.close + " on " + c.price.date + " close (" + c.price.basis + ")"));
    else h.appendChild(el("span", "tdy-px", "no price file"));
    if (c.thin) h.appendChild(el("span", "tdy-tag warn", "thin sample: not in the size model"));
    d.appendChild(h);
    var b = c.big_move;
    if (b && b.p_big != null) {
      var m = el("div", "tdy-meter");
      m.setAttribute("role", "img");
      m.setAttribute("aria-label", "Chance of a big move " + pct(b.p_big, 0) + "; usual " + pct(b.base_rate, 0));
      var f = el("span", "tdy-fill"); f.style.width = Math.max(0, Math.min(100, b.p_big * 100)) + "%"; m.appendChild(f);
      if (b.base_rate != null) { var bs = el("span", "tdy-base"); bs.style.left = Math.max(0, Math.min(100, b.base_rate * 100)) + "%"; m.appendChild(bs); }
      d.appendChild(m);
      var rel = b.base_rate == null ? "" : (b.p_big > b.base_rate ? " (above the usual " : " (at or below the usual ") + pct(b.base_rate, 0) + ")";
      d.appendChild(el("p", "tdy-line", "Chance of a big move over the next 5 sessions: " + pct(b.p_big, 0) + rel + ". Otherwise a quiet stretch."));
      var meta = el("p", "tdy-src", "Guess made " + b.made_at + " from the close of " + b.feature_date + (b.before_bell ? " (before the bell)" : " (after the bell, not scored)"));
      if (b.stale) meta.appendChild(el("span", "tdy-tag warn", "STALE guess"));
      d.appendChild(meta);
    } else {
      d.appendChild(el("p", "tdy-line ev-thin", "No big-move guess stored for this name yet."));
    }
    d.appendChild(el("p", "tdy-dir", "Direction: " + c.direction));
    if (c.events && c.events.length) d.appendChild(section("Events landing", c.events, function (li, e) {
      li.textContent = e.lands + ": " + e.label + (e.merged > 1 ? " (" + e.merged + " sources merged)" : "");
      li.appendChild(el("span", "tdy-src", " [" + e.source + "]"));
    }));
    if (c.speakers && c.speakers.length) d.appendChild(section("Speaker context (not a forecast)", c.speakers, function (li, s) {
      li.textContent = s.speaker + " · " + s.kind.replace(/_/g, " ") + " · " + s.date + " · power " + s.power + " of 3 (" + s.power_basis + ") · earlier events " + s.earlier_events + ": " + s.track;
    }));
    if (c.links && c.links.length) d.appendChild(section("Linked names (sourced facts, no percentages)", c.links, function (li, l) {
      var a = el("a", null, l.relation.replace(/_/g, " ") + ": " + (l.direction === "from" ? "to " : "from ") + l.other);
      a.href = l.source; a.rel = "noopener noreferrer"; a.target = "_blank";
      li.appendChild(a);
      li.appendChild(el("span", "tdy-src", " [" + l.status + ", retrieved " + l.retrieved + "]"));
    }));
    var btn = el("button", "tdy-btn", "Evidence");
    btn.type = "button";
    btn.addEventListener("click", function () { evidence(c); });
    d.appendChild(btn);
    return d;
  }

  function evidence(c) {
    var body = $("sheet-body");
    body.textContent = "";
    $("sheet-title").textContent = "Evidence for " + c.ticker;
    var keys = ["big_move", "direction", "weather"];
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
    body.appendChild(el("p", "tdy-src", "Guess times and the board's own build time are Calgary time. Board built " + T.made_at + "."));
    var dlg = $("sheet");
    if (dlg.showModal) dlg.showModal(); else dlg.setAttribute("open", "");
  }

  function render() {
    var sort = $("sort").value;
    var cards = (T.cards || []).slice();
    cards.sort(function (a, b) {
      if (sort === "name") return a.ticker < b.ticker ? -1 : 1;
      var pa = a.big_move && a.big_move.p_big != null ? a.big_move.p_big : -1, pb = b.big_move && b.big_move.p_big != null ? b.big_move.p_big : -1;
      return pb - pa || (a.ticker < b.ticker ? -1 : 1);
    });
    var box = $("cards");
    box.textContent = "";
    cards.forEach(function (c) { box.appendChild(card(c)); });
  }

  function load() {
    fetch("/api/events", { headers: { Accept: "application/json" }, credentials: "same-origin" })
      .then(function (r) { if (!r.ok) throw new Error("status " + r.status); return r.json(); })
      .then(function (doc) {
        T = doc.today;
        if (!T || T.error || !T.cards) { $("state-msg").textContent = "The Today board has not been pushed yet" + (T && T.error ? " (" + T.error + ")" : "") + "."; return; }
        $("state-msg").textContent = "";
        $("asof").textContent = "Built " + T.made_at + " · Calgary time";
        weather(T.weather);
        record(T.record);
        $("bar").hidden = false;
        $("sort").addEventListener("change", render);
        $("sheet-close").addEventListener("click", function () { $("sheet").close(); });
        render();
      })
      .catch(function () { $("state-msg").textContent = "Could not load the Today board."; });
  }
  load();
}());
