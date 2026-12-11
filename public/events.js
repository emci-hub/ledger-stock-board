(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function num(v, suffix) { return v == null || v !== v ? "unavailable" : (Math.round(v * 100) / 100) + (suffix || ""); }
  var POOLS = { RESULTS_OUTLOOK: "Results and outlook", DISTRESS_AND_FUNDING: "Distress and funding",
    ACCOUNTING_LEGAL_RISK: "Accounting, legal, risk", LEADERSHIP: "Leadership", OTHER: "Other",
    GOOD_RESULTS: "Good: beats and raised guidance", GOOD_CAPITAL: "Good: buybacks and dividend raises",
    GOOD_BUSINESS: "Good: contracts, approvals, partnerships", GOOD_READER_TONE: "Good: reader read it as good news" };
  function tierName(t) { return t === "confirmed" ? "Confirmed bad" : t === "good" ? "Good (rule-based, not reader-validated)" : "Watch (soft list)"; }
  var ERAS = { ai_race: "AI-race era (from 30 Nov 2022)", pre_race: "Before the AI race (shown apart, never pooled)" };
  function pool(p) { return POOLS[p] || p; }

  function renderCells(cells) {
    var box = $("cells");
    box.textContent = "";
    box.appendChild(el("h2", null, "How many cases each group has"));
    ["ai_race", "pre_race"].forEach(function (era) {
      var rows = cells.filter(function (c) { return c.era === era; });
      if (!rows.length) return;
      box.appendChild(el("h3", null, ERAS[era]));
      var t = el("table", "ev-cells");
      var hr = el("tr");
      ["Group", "Reader", "Cases (current / older reader)", "With a closed 5-day result", "Middle 5-day move", "Odds"].forEach(function (h) { hr.appendChild(el("th", null, h)); });
      t.appendChild(hr);
      rows.forEach(function (c) {
        var r = el("tr");
        r.appendChild(el("td", null, pool(c.pool)));
        r.appendChild(el("td", null, tierName(c.tier)));
        r.appendChild(el("td", "n", c.events + " (" + c.events_current_reader + " / " + c.events_older_reader + ")"));
        r.appendChild(el("td", "n", String(c.with_outcome)));
        r.appendChild(el("td", "n", c.median_n ? num(c.median_move, "%") + " (n=" + c.median_n + ")" : "unavailable"));
        r.appendChild(el("td", c.earns_odds ? "" : "ev-thin", c.earns_odds
          ? Math.round(c.p_up * 100) + "% up / " + Math.round(c.p_down * 100) + "% down (band " + Math.round(c.band_lo * 100) + "–" + Math.round(c.band_hi * 100) + "%)"
          : (c.note || "too few cases") + (c.pooled_estimate_p_up != null
            ? " · pooled estimate (borrows from all " + c.tier + " events, n=" + c.parent_n + "): " + Math.round(c.pooled_estimate_p_up * 100) + "% up, band " + Math.round(c.pooled_estimate_lo * 100) + "–" + Math.round(c.pooled_estimate_hi * 100) + "%" : "")));
        t.appendChild(r);
      });
      box.appendChild(t);
    });
  }

  function renderDayTypes(rows) {
    var box = $("daytypes");
    box.textContent = "";
    if (!rows || !rows.length) return;
    box.appendChild(el("h2", null, "Good days, bad days, mixed days"));
    box.appendChild(el("p", "ev-thin", "One row per company-day. Mixed = a good and a bad item on the same day. Good items are rule-based, not reader-validated."));
    var t = el("table", "ev-cells");
    var hr = el("tr");
    ["Period", "Day type", "Days", "With a closed 5-day result", "Middle 5-day move", "Odds"].forEach(function (h) { hr.appendChild(el("th", null, h)); });
    t.appendChild(hr);
    rows.forEach(function (c) {
      var r = el("tr");
      r.appendChild(el("td", null, c.era === "ai_race" ? "AI-race era" : "Before the AI race"));
      r.appendChild(el("td", null, c.day_type));
      r.appendChild(el("td", "n", String(c.days)));
      r.appendChild(el("td", "n", String(c.with_outcome)));
      r.appendChild(el("td", "n", c.with_outcome ? num(c.median_move, "%") + " (n=" + c.with_outcome + ")" : "unavailable"));
      r.appendChild(el("td", c.earns_odds ? "" : "ev-thin", c.earns_odds
        ? Math.round(c.p_up * 100) + "% up / " + Math.round(c.p_down * 100) + "% down (band " + Math.round(c.band_lo * 100) + "–" + Math.round(c.band_hi * 100) + "%)"
        : (c.note || "too few cases")));
      t.appendChild(r);
    });
    box.appendChild(t);
  }

  function renderParked(list) {
    var box = $("parked");
    box.textContent = "";
    if (!list || !list.length) return;
    box.appendChild(el("h2", null, "Parked or thin on purpose"));
    var ul = el("ul", "ev-thin");
    list.forEach(function (x) { ul.appendChild(el("li", null, x)); });
    box.appendChild(ul);
  }
  var MAPC = { green: ["#5fbf8f", "Pass"], yellow: ["#d6a84a", "Thin"], red: ["#e0645c", "Failed: parked"] };
  function renderMap(rows) {
    var box = $("map");
    box.textContent = "";
    if (!rows || !rows.length) return;
    box.appendChild(el("h2", null, "Build map"));
    box.appendChild(el("p", "ev-thin", "Each section got a fast test on NVDA, AMD and SMCI (AI-race era, cached data, $0). Green = passed, yellow = works but thin, red = failed and parked."));
    rows.forEach(function (m) {
      var c = MAPC[m.rating] || MAPC.yellow;
      var r = el("div", "ev-map");
      var dot = el("span", "ev-dot"); dot.style.background = c[0]; r.appendChild(dot);
      r.appendChild(el("strong", null, m.section + ". " + m.name + " — " + c[1]));
      r.appendChild(el("span", "ev-thin", " " + m.why));
      box.appendChild(r);
    });
  }
  var SHADE = { good: "#5fbf8f", bad: "#e0645c", mixed: "#d6a84a", band: "#4a5a78", quiet: "#1a2233" };
  function renderTimelines(tls) {
    var box = $("timelines");
    box.textContent = "";
    var names = Object.keys(tls || {}).sort();
    if (!names.length) return;
    box.appendChild(el("h2", null, "Where each stock stands (last 120 sessions)"));
    box.appendChild(el("p", "ev-thin", "Green = good news still fading, red = bad news still fading, amber = both at once, grey-blue = tail of an event (not clean quiet), dark = quiet. Alarm = more unexplained big quiet-day moves lately than this stock's own history."));
    names.forEach(function (t) {
      var g = tls[t].gauge || {}, segs = tls[t].segments || [];
      var row = el("div", "ev-tl");
      row.appendChild(el("strong", null, t));
      var bar = el("div", "ev-bar");
      var total = segs.reduce(function (a, s) { return a + Math.max(1, (new Date(s.to) - new Date(s.from)) / 86400000 + 1); }, 0) || 1;
      segs.forEach(function (s) {
        var w = Math.max(1, (new Date(s.to) - new Date(s.from)) / 86400000 + 1) / total * 100;
        var b = el("span"); b.style.width = w + "%"; b.style.background = SHADE[s.state] || SHADE.quiet; b.title = s.state + " " + s.from + " to " + s.to; bar.appendChild(b);
      });
      row.appendChild(bar);
      row.appendChild(el("span", "ev-thin", (g.state || "unknown") + (g.alarm ? " · ALARM: unexplained quiet-day moves" : "") +
        " · unexplained recent " + (g.unexplained_quiet_days_recent == null ? "unavailable" : g.unexplained_quiet_days_recent)));
      box.appendChild(row);
    });
  }

  function renderTickets(t) {
    var box = $("tickets");
    box.textContent = "";
    if (!t) return;
    box.appendChild(el("h2", null, "Paper tickets (NO TRADE is scored too)"));
    box.appendChild(el("p", "ev-thin", "Paper only, never real trades. A ticket is CALL or PUT only when similar past events earned odds, the band excludes 50%, and the counted move beats what the options price in. Otherwise NO TRADE, with the reasons. The old signal model stays the default until these pass a pre-registered bar."));
    box.appendChild(el("p", null, t.tickets + " tickets: " + t.open + " open, " + t.closed + " closed. NO TRADE closed: " + t.no_trade_closed +
      (t.no_trade_with_implied_known ? " (the stock moved more than the options priced in " + t.no_trade_stock_moved_more_than_implied + " of " + t.no_trade_with_implied_known + ")" : "") +
      ". CALL/PUT closed: " + t.calls_puts_closed + ", direction right " + t.direction_hits + "."));
  }

  function card(c) {
    var d = el("article", "ev-card");
    var h = el("div", "ev-head");
    h.appendChild(el("h3", null, c.ticker + " · " + c.day0));
    h.appendChild(el("span", "ev-tag " + c.tier, c.tier === "confirmed" ? "Confirmed bad news" : c.tier === "good" ? "Good news · rule-based grade " + (c.grade == null ? "?" : c.grade) + "/10, not reader-validated" : "Watch: soft list, not graded"));
    h.appendChild(el("span", "ev-tag", pool(c.pool)));
    h.appendChild(el("span", "ev-tag", c.era === "ai_race" ? "AI-race era" : "Before the AI race"));
    d.appendChild(h);
    var g = el("div", "ev-grid");
    [["Day 0 move (× normal)", c.day0_move_x == null ? "unavailable" : c.day0_move_x + "×"],
     ["5 days before (vs market)", num(c.pre_drift_pct, "%")],
     ["Option IV vs before", c.iv_ratio == null ? "unavailable" : c.iv_ratio + "×"],
     ["Cases in this group", c.cell_events + " (" + c.cell_current_reader + " current / " + c.cell_older_reader + " older reader)"]].forEach(function (p) {
      var x = el("div"); x.appendChild(el("span", null, p[0])); x.appendChild(el("strong", null, p[1])); g.appendChild(x);
    });
    d.appendChild(g);
    if (c.explain && c.explain.text) d.appendChild(el("p", "ev-explain", c.explain.text));
    var o = el("div", "ev-odds");
    if (c.odds) {
      var lean = c.odds.band[0] <= 0.5 && c.odds.band[1] >= 0.5 ? " The band includes 50%, so there is no clear lean." : "";
      var soft = c.tier === "watch" ? " This group is the soft WATCH list (not graded)." : "";
      o.textContent = "Counted odds from " + c.cell_with_outcome + " similar past events: " + Math.round(c.odds.p_up * 100) + "% rose, " +
        Math.round(c.odds.p_down * 100) + "% fell over the next 5 days (95% band " + Math.round(c.odds.band[0] * 100) + "–" + Math.round(c.odds.band[1] * 100) + "%)." + lean + soft;
    } else {
      o.className = "ev-odds ev-thin";
      o.textContent = (c.odds_note || "too few cases") + ". No odds shown." +
        (c.descriptive ? " Middle move after similar events: " + num(c.descriptive.median_move_5d_pct, "%") + " (n=" + c.descriptive.n + ")." : "");
    }
    d.appendChild(o);
    if (c.similar && c.similar.length) {
      var s = el("div", "ev-similar", "Similar past events: " + c.similar.map(function (x) {
        return x.ticker + " " + x.day0 + " (" + num(x.fwd_1_5, "%") + " over 5 days)";
      }).join("; "));
      d.appendChild(s);
    }
    return d;
  }

  fetch("/api/events", { headers: { Accept: "application/json" }, credentials: "same-origin" })
    .then(function (r) { return r.status === 404 ? null : r.json(); })
    .then(function (doc) {
      if (!doc) { $("state-msg").textContent = "No events yet: the first snapshot has not been pushed."; return; }
      $("state-msg").textContent = "";
      $("asof").textContent = "Event Desk · updated " + String(doc.received_at || "").slice(0, 16).replace("T", " ") + " UTC · " + (doc.scope || "");
      renderMap(doc.map || []);
      renderParked(doc.parked || []);
      renderCells(doc.cells || []);
      renderDayTypes(doc.day_types || []);
      renderTimelines(doc.timelines || {});
      renderTickets(doc.tickets);
      var box = $("cards");
      box.appendChild(el("h2", null, "Events (newest first)"));
      (doc.cards || []).slice(0, 200).forEach(function (c) { box.appendChild(card(c)); });
    })
    .catch(function () { $("state-msg").textContent = "Could not load the event desk."; });
}());
