/* Today board. Reads /api/events (doc.today). Every value is set with textContent (nothing from the data is parsed as HTML).
   Only what the tests earned is shown as a number; anything missing is said to be missing.
   Card = price, big-move meter, Direction, next event. Everything else opens on the stock page or the detail pane. */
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
  var wide = window.matchMedia ? window.matchMedia("(min-width: 1100px)") : { matches: false };
  var state = { filter: "all", query: "", selected: null };

  var FILTERS = [
    ["all", "All"],
    ["big", "Big-move watch"],
    ["event", "Event soon"],
    ["quiet", "Quiet"]
  ];

  function bigOf(c) { return c.big_move && c.big_move.p_big != null ? c.big_move.p_big : null; }
  function aboveUsual(c) { var b = c.big_move; return !!(b && b.p_big != null && b.base_rate != null && b.p_big > b.base_rate); }
  function nextEvent(c) {
    var ev = (c.events || []).slice().sort(function (a, b) { return String(a.lands) < String(b.lands) ? -1 : 1; });
    return ev.length ? ev[0] : null;
  }
  function daysAway(iso) {
    if (!/^\d{4}-\d{2}-\d{2}/.test(String(iso))) return null;
    var today = new Intl.DateTimeFormat("en-CA", { timeZone: "America/Edmonton" }).format(new Date());
    var n = Math.round((new Date(String(iso).slice(0, 10) + "T12:00:00Z") - new Date(today + "T12:00:00Z")) / 86400000);
    return isNaN(n) ? null : n;
  }
  function passes(c) {
    if (state.query && c.ticker.indexOf(state.query) < 0) return false;
    if (state.filter === "big") return aboveUsual(c);
    if (state.filter === "event") return !!nextEvent(c);
    if (state.filter === "quiet") { var b = c.big_move; return !!(b && b.p_big != null && b.base_rate != null && b.p_big <= b.base_rate); }
    return true;
  }

  /* ---------- weather: one line always, the full tape on tap ---------- */
  function weather(w) {
    var box = $("weather");
    box.textContent = "";
    if (!w || !w.available) { box.appendChild(el("p", "ev-thin", "Market weather is not available: " + ((w && w.note) || "no data") + ".")); return; }
    var gp = w.gaps_at_open || {}, oc = w.open_to_close || {};
    var det = el("details");
    var sum = el("summary", "wx-sum");
    sum.appendChild(el("span", "wx-k", "Weather"));
    sum.appendChild(el("span", "wx-chip", "SPY " + sgn(gp.SPY)));
    sum.appendChild(el("span", "wx-chip wx-opt", "QQQ " + sgn(gp.QQQ)));
    sum.appendChild(el("span", "wx-chip wx-opt", "SMH " + sgn(gp.SMH)));
    sum.appendChild(el("span", "wx-chip", "VIX " + (w.vix_prior_close == null ? "n/a" : String(w.vix_prior_close))));
    sum.appendChild(el("span", "wx-chip wx-opt", pct(w.breadth_above20_prior_close, 0) + " above 20-day"));
    sum.appendChild(el("span", "wx-more", "Details"));
    det.appendChild(sum);
    var body = el("div", "wx-body");
    body.appendChild(el("p", "wx-note", "Market weather, session of " + w.session + " (context, not a forecast)"));
    var g = el("div", "wx-grid");
    function tile(label, value, sub) {
      var t = el("div", "wx-tile");
      t.appendChild(el("span", null, label));
      t.appendChild(el("b", null, value));
      if (sub) t.appendChild(el("span", null, sub));
      g.appendChild(t);
    }
    tile("SPY gap at the open", sgn(gp.SPY), "open to close " + sgn(oc.SPY));
    tile("QQQ gap at the open", sgn(gp.QQQ), "open to close " + sgn(oc.QQQ));
    tile("SMH gap at the open", sgn(gp.SMH), "open to close " + sgn(oc.SMH));
    tile("VIX prior close", w.vix_prior_close == null ? "n/a" : String(w.vix_prior_close), "1-day change " + sgn(w.vix_chg1_prior));
    tile("AI names above their 20-day average", pct(w.breadth_above20_prior_close, 0), "at the prior close, of " + w.names_in_breadth + " names");
    tile("AI names gapping up", pct(w.breadth_gap_up, 0), "at the open of " + w.session);
    body.appendChild(g);
    body.appendChild(el("p", "wx-note", w.label));
    if (w.note) body.appendChild(el("p", "wx-note", w.note));
    det.appendChild(body);
    var behind = weekdaysBehind(w.session);
    if (behind != null && behind > 1) {
      var s = el("span", "tdy-tag warn", "STALE: this weather is " + behind + " sessions old (Calgary date)");
      s.setAttribute("role", "status");
      box.appendChild(s);
    }
    box.appendChild(det);
  }

  function record(r) {
    var box = $("record");
    box.textContent = "";
    if (!r) return;
    var p = el("p", "tdy-line tdy-rec");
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

  function meter(b) {
    var m = el("div", "tdy-meter");
    m.setAttribute("role", "img");
    m.setAttribute("aria-label", "Chance of a big move " + pct(b.p_big, 0) + "; usual " + pct(b.base_rate, 0));
    var f = el("span", "tdy-fill"); f.style.width = Math.max(0, Math.min(100, b.p_big * 100)) + "%"; m.appendChild(f);
    if (b.base_rate != null) { var bs = el("span", "tdy-base"); bs.style.left = Math.max(0, Math.min(100, b.base_rate * 100)) + "%"; m.appendChild(bs); }
    return m;
  }
  function bigLine(b) {
    var rel = b.base_rate == null ? "" : (b.p_big > b.base_rate ? " (above the usual " : " (at or below the usual ") + pct(b.base_rate, 0) + ")";
    return "Chance of a big move over the next 5 sessions: " + pct(b.p_big, 0) + rel + ". Otherwise a quiet stretch.";
  }
  function priceText(c) {
    return c.price ? c.price.close + " · close of " + c.price.date : "no price file";
  }

  /* ---------- the card: 4 facts ---------- */
  function card(c) {
    var d = el("article", "tdy-card");
    d.dataset.ticker = c.ticker;
    if (state.selected === c.ticker) d.classList.add("is-selected");
    var h = el("div", "tdy-head");
    var h3 = el("h3");
    var a = el("a", "tdy-open", c.ticker);
    a.href = "/stock/" + encodeURIComponent(c.ticker);
    h3.appendChild(a);
    h.appendChild(h3);
    h.appendChild(el("span", "tdy-px", priceText(c)));                                   // fact 1
    d.appendChild(h);
    var b = c.big_move;
    if (b && b.p_big != null) {                                                          // fact 2
      d.appendChild(meter(b));
      d.appendChild(el("p", "tdy-line", "Big move: " + pct(b.p_big, 0) + " (usual " + pct(b.base_rate, 0) + ")"));
    } else {
      d.appendChild(el("p", "tdy-line ev-thin", "No big-move guess stored for this name yet."));
    }
    d.appendChild(el("p", "tdy-dir", "Direction: " + c.direction));                       // fact 3
    var ne = nextEvent(c);                                                               // fact 4
    var badge = el("p", "tdy-next");
    if (ne) {
      var n = daysAway(ne.lands);
      badge.textContent = "Next: " + (n == null ? ne.lands : (n === 0 ? "today" : n === 1 ? "tomorrow" : "in " + n + " days")) + " · " + ne.label;
    } else {
      badge.textContent = "No dated event";
      badge.classList.add("none");
    }
    d.appendChild(badge);
    var flags = el("p", "tdy-flags");
    if (c.thin) flags.appendChild(el("span", "tdy-tag warn", "thin sample: not in the size model"));
    if (b && b.stale) flags.appendChild(el("span", "tdy-tag warn", "STALE guess"));
    if (flags.childNodes.length) d.appendChild(flags);
    var btn = el("button", "tdy-btn", "Evidence");
    btn.type = "button";
    btn.addEventListener("click", function (e) { e.stopPropagation(); evidence(c); });
    d.appendChild(btn);
    d.addEventListener("click", function (e) {
      if (e.target.closest("button")) return;
      e.preventDefault();
      if (wide.matches) select(c.ticker); else window.location.href = a.href;
    });
    return d;
  }

  /* ---------- detail pane (wide screens): the longer facts ---------- */
  function detail(c) {
    var box = $("detail");
    box.textContent = "";
    var top = el("div", "tdy-dhead");
    top.appendChild(el("h2", null, c.ticker));
    var close = el("button", "tdy-btn", "Close");
    close.type = "button";
    close.addEventListener("click", function () { select(null); });
    top.appendChild(close);
    box.appendChild(top);
    box.appendChild(el("p", "tdy-px", priceText(c)));
    var b = c.big_move;
    if (b && b.p_big != null) {
      box.appendChild(meter(b));
      box.appendChild(el("p", "tdy-line", bigLine(b)));
      var meta = el("p", "tdy-src", "Guess made " + b.made_at + " from the close of " + b.feature_date + (b.before_bell ? " (before the bell)" : " (after the bell, not scored)"));
      if (b.stale) meta.appendChild(el("span", "tdy-tag warn", "STALE guess"));
      box.appendChild(meta);
    }
    box.appendChild(el("p", "tdy-dir", "Direction: " + c.direction));
    if (c.events && c.events.length) box.appendChild(section("Events landing", c.events, function (li, e) {
      li.textContent = e.lands + ": " + e.label + (e.merged > 1 ? " (" + e.merged + " sources merged)" : "");
      li.appendChild(el("span", "tdy-src", " [" + e.source + "]"));
    }));
    if (c.speakers && c.speakers.length) box.appendChild(section("Speaker context (not a forecast)", c.speakers, function (li, s) {
      li.textContent = s.speaker + " · " + s.kind.replace(/_/g, " ") + " · " + s.date + " · power " + s.power + " of 3 (" + s.power_basis + ") · earlier events " + s.earlier_events + ": " + s.track;
    }));
    if (c.links && c.links.length) box.appendChild(section("Linked names (sourced facts, no percentages)", c.links, function (li, l) {
      var a = el("a", null, l.relation.replace(/_/g, " ") + ": " + (l.direction === "from" ? "to " : "from ") + l.other);
      a.href = l.source; a.rel = "noopener noreferrer"; a.target = "_blank";
      li.appendChild(a);
      li.appendChild(el("span", "tdy-src", " [" + l.status + ", retrieved " + l.retrieved + "]"));
    }));
    var row = el("div", "tdy-actions");
    var full = el("a", "tdy-btn tdy-link", "Open full page");
    full.href = "/stock/" + encodeURIComponent(c.ticker);
    row.appendChild(full);
    var ev = el("button", "tdy-btn", "Evidence");
    ev.type = "button";
    ev.addEventListener("click", function () { evidence(c); });
    row.appendChild(ev);
    box.appendChild(row);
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

  function select(ticker) {
    state.selected = ticker;
    var split = $("split"), box = $("detail");
    var c = ticker ? (T.cards || []).filter(function (x) { return x.ticker === ticker; })[0] : null;
    if (!c) { state.selected = null; split.classList.remove("has-sel"); box.hidden = true; box.textContent = ""; if (location.hash) history.replaceState(null, "", location.pathname); render(); return; }
    split.classList.add("has-sel");
    box.hidden = false;
    detail(c);
    history.replaceState(null, "", "#" + ticker);
    render();
  }

  function render() {
    var sort = $("sort").value;
    var cards = (T.cards || []).filter(passes);
    cards.sort(function (a, b) {
      if (sort === "name") return a.ticker < b.ticker ? -1 : 1;
      var pa = bigOf(a), pb = bigOf(b);
      pa = pa == null ? -1 : pa; pb = pb == null ? -1 : pb;
      return pb - pa || (a.ticker < b.ticker ? -1 : 1);
    });
    var box = $("cards");
    box.textContent = "";
    cards.forEach(function (c) { box.appendChild(card(c)); });
    if (!cards.length) box.appendChild(el("p", "ev-thin", "No stock matches that filter."));
  }

  function pills() {
    var box = $("pills");
    box.textContent = "";
    FILTERS.forEach(function (f) {
      var b = el("button", "tdy-pill", f[1]);
      b.type = "button";
      b.setAttribute("aria-pressed", state.filter === f[0] ? "true" : "false");
      b.addEventListener("click", function () { state.filter = f[0]; pills(); render(); });
      box.appendChild(b);
    });
  }

  function load() {
    fetch("/api/events", { headers: { Accept: "application/json" }, credentials: "same-origin" })
      .then(function (r) { if (!r.ok) throw new Error("status " + r.status); return r.json(); })
      .then(function (doc) {
        T = doc.today;
        if (!T || T.error || !T.cards) { $("state-msg").textContent = "The Today board has not been pushed yet" + (T && T.error ? " (" + T.error + ")" : "") + "."; return; }
        $("state-msg").textContent = "";
        $("asof").textContent = "Built " + T.made_at + " · Calgary time";
        if (window.Shell) window.Shell.setTickers(T.cards.map(function (c) { return c.ticker; }));
        weather(T.weather);
        record(T.record);
        $("bar").hidden = false;
        pills();
        $("sort").addEventListener("change", render);
        $("sheet-close").addEventListener("click", function () { $("sheet").close(); });
        document.addEventListener("shell:search", function (e) { state.query = e.detail || ""; render(); });
        if (window.Shell && window.Shell.searchValue()) state.query = window.Shell.searchValue();
        render();
        var h = decodeURIComponent((location.hash || "").slice(1)).toUpperCase();
        if (h && wide.matches) select(h);
      })
      .catch(function () { $("state-msg").textContent = "Could not load the Today board."; });
  }
  load();
}());
