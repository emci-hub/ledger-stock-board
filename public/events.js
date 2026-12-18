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

  var SVGNS = "http://www.w3.org/2000/svg";
  function sv(tag, attrs, parent) {
    var n = document.createElementNS(SVGNS, tag);
    Object.keys(attrs || {}).forEach(function (k) { n.setAttribute(k, attrs[k]); });
    if (parent) parent.appendChild(n);
    return n;
  }
  var CODE = { q: "quiet", b: "band", g: "good", r: "bad", m: "mixed" };
  var TIERCOL = { confirmed: "#e0645c", watch: "#d6a84a", good: "#5fbf8f" };
  function renderCharts(charts, cards, spans) {
    var box = $("charts");
    box.textContent = "";
    var names = Object.keys(charts || {}).filter(function (t) { return charts[t] && charts[t].close; }).sort();
    if (!names.length) return;
    box.appendChild(el("h2", null, "Chart view"));
    box.appendChild(el("p", "ev-thin", "Price line with the timeline along the bottom (green good news fading, red bad news fading, amber both, blue-grey tail of an event, dark quiet; a white dot = a big move on a quiet day nothing explains). Circles are reader events: green good (rule-based), red confirmed bad, amber soft watch; bigger = higher grade; several on one day stack upward. Coloured strips along the top are regime blocks (red COVID, amber rate shock, lilac tariff war, blue AI race, the primary era). Dashed lines are earnings and macro dates, brighter when still ahead. Small ticks under the line = volume at least 2x normal. Click a circle for the details."));
    var sel = el("select", "ev-sel");
    names.forEach(function (t) { var o = el("option", null, t); o.value = t; sel.appendChild(o); });
    box.appendChild(sel);
    var host = el("div", "ev-chart"); box.appendChild(host);
    var detail = el("div", "ev-detail"); box.appendChild(detail);
    function draw(t) {
      var c = charts[t], n = c.close.length, W = 900, H = 330, L = 44, R = 10, T = 10, PB = 250, TB = 262;
      host.textContent = ""; detail.textContent = "";
      var svg = sv("svg", { viewBox: "0 0 " + W + " " + H, width: "100%", role: "img", "aria-label": t + " price chart with reader events" }, host);
      var vals = c.close.filter(function (x) { return x != null; });
      var cn = c.cone && c.cone.bands ? c.cone : null;
      if (cn) ["p25", "p75"].forEach(function (q) { (cn.bands[q] || []).forEach(function (pc) { vals.push(cn.base_close * (1 + pc / 100)); }); });
      var lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals), pad = (hi - lo) * 0.08 || 1;
      lo -= pad; hi += pad;
      var dx = (W - L - R) / Math.max(1, n + 20);                      // room on the right for upcoming dates
      var X = function (i) { return L + i * dx; }, Y = function (v) { return T + (hi - v) / (hi - lo) * (PB - T); };
      var idx = {}; c.dates.forEach(function (d, i) { idx[d] = i; });
      if (c.state) for (var i = 0; i < n; i++) {
        var st = CODE[c.state[i]] || "quiet", p = Math.max(c.good_p ? c.good_p[i] : 0, c.bad_p ? c.bad_p[i] : 0);
        if (st !== "quiet") sv("rect", { x: X(i), y: T, width: dx + 0.5, height: PB - T, fill: SHADE[st], opacity: st === "band" ? 0.12 : Math.min(0.5, 0.12 + p * 0.4) }, svg);
        sv("rect", { x: X(i), y: TB, width: dx + 0.5, height: 14, fill: SHADE[st] }, svg);
      }
      (c.unexplained || []).forEach(function (i) { sv("circle", { cx: X(i) + dx / 2, cy: TB + 7, r: 2.5, fill: "#fff" }, svg); });
      var BLK = { COVID: "#e0645c", RATE_SHOCK: "#d6a84a", TARIFF_WAR: "#b9a6ff", AI_RACE: "#4aa3c9" };
      (spans || []).forEach(function (b, k) {
        var s0 = b.start, e0 = b.end || c.dates[n - 1], a = -1, z = -1;
        c.dates.forEach(function (d, i) { if (d >= s0 && d <= e0) { if (a < 0) a = i; z = i; } });
        if (a < 0) return;
        var bar = sv("rect", { x: X(a), y: 1 + k * 3, width: Math.max(2, X(z) - X(a) + dx), height: 2.5, fill: BLK[b.name] || "#999" }, svg);
        sv("title", {}, bar).textContent = b.label + " block from " + b.start + (b.end ? " to " + b.end : " (still running)");
      });
      if (cn && idx[cn.event.day0] != null) {
        var x0 = X(idx[cn.event.day0]), lowB = cn.bands.p25, hiB = cn.bands.p75, midB = cn.bands.p50;
        var poly = [], k;
        for (k = 0; k < hiB.length; k++) poly.push((x0 + k * dx) + "," + Y(cn.base_close * (1 + hiB[k] / 100)));
        for (k = lowB.length - 1; k >= 0; k--) poly.push((x0 + k * dx) + "," + Y(cn.base_close * (1 + lowB[k] / 100)));
        var band = sv("polygon", { points: poly.join(" "), fill: "#4aa3c9", opacity: cn.thin ? 0.14 : 0.3 }, svg);
        sv("title", {}, band).textContent = "Projection cone: middle half of " + cn.n + " similar closed cases (same kind of event, other companies, same era)" + (cn.thin ? "; thin, not a forecast" : "");
        sv("polyline", { points: midB.map(function (pc, k2) { return (x0 + k2 * dx) + "," + Y(cn.base_close * (1 + pc / 100)); }).join(" "), fill: "none", stroke: "#4aa3c9", "stroke-dasharray": "4 3", "stroke-width": 1.4 }, svg);
      }
      if (cn && cn.related && cn.related.bands && idx[cn.event.day0] != null) {
        var xr = X(idx[cn.event.day0]);
        sv("polyline", { points: cn.related.bands.p50.map(function (pc, k3) { return (xr + k3 * dx) + "," + Y(cn.base_close * (1 + pc / 100)); }).join(" "), fill: "none", stroke: "#e0a64a", "stroke-dasharray": "2 3", "stroke-width": 1.6 }, svg);
      }
      var pts = c.close.map(function (v, i) { return v == null ? null : X(i) + "," + Y(v); }).filter(Boolean).join(" ");
      sv("polyline", { points: pts, fill: "none", stroke: "#cfd8ea", "stroke-width": 1.6 }, svg);
      [lo + pad, (lo + hi) / 2, hi - pad].forEach(function (v) {
        var tx = sv("text", { x: 2, y: Y(v) + 3, fill: "#8a96b0", "font-size": 10 }, svg); tx.textContent = v.toFixed(0);
      });
      (c.volume_flags || []).forEach(function (i) { sv("line", { x1: X(i) + dx / 2, x2: X(i) + dx / 2, y1: PB - 8, y2: PB, stroke: "#9ab", "stroke-width": 2 }, svg); });
      var lastDate = new Date(c.dates[n - 1]);
      (c.anchors || []).forEach(function (a) {
        var x = a.date in idx ? X(idx[a.date]) : (a.upcoming ? X(n - 1 + Math.min(20, Math.round((new Date(a.date) - lastDate) / 86400000 * 5 / 7))) : null);
        if (x == null) return;
        var ln = sv("line", { x1: x, x2: x, y1: T, y2: PB, stroke: a.kind === "earnings" ? "#b9a6ff" : (a.kind === "listing" ? "#e0c050" : "#6f7d99"), "stroke-dasharray": "3 3", opacity: a.upcoming ? 1 : 0.45 }, svg);
        sv("title", {}, ln).textContent = (a.kind === "earnings" ? "Earnings " : (a.kind === "listing" ? "Listing anchor (" + (a.status || "unverified") + ") " + (a.name || "") + " " : "Macro " + (a.name || "") + " ")) + a.date + (a.upcoming ? " (upcoming)" : "") + (a.surprise_pct != null ? ", surprise " + a.surprise_pct + "%" : "");
      });
      var stack = {};
      (c.events || []).forEach(function (e) {
        var i = idx[e.day0]; if (i == null) return;
        var k = stack[i] = (stack[i] || 0) + 1;
        var r = 4 + (e.grade == null ? 2 : e.grade) * 0.9;
        var cy = Y(c.close[i]) - 12 - (k - 1) * 18;
        var dot = sv("circle", { cx: X(i), cy: cy, r: r, fill: TIERCOL[e.tier] || "#999", opacity: 0.85, stroke: "#0b1020", "stroke-width": 1, style: "cursor:pointer" }, svg);
        sv("title", {}, dot).textContent = e.category + " " + e.day0 + ", grade " + (e.grade == null ? "?" : e.grade) + ", Day 0 move " + (e.x == null ? "unavailable" : e.x + "x");
        dot.addEventListener("click", function () { showEvent(e); });
      });
      if (cn && cn.related) detail.appendChild(el("p", "ev-thin", "Orange dotted line = median of the same cases weighted by how related their companies are (same layer 1.0, correlated 0.6, other 0.25): " + Math.round(cn.related.share_same_layer * 100) + "% of the cases are in the same layer, " + Math.round(cn.related.share_linked * 100) + "% linked; effective cases " + cn.related.n_effective + (cn.related.thin ? " (thin)" : "") + "."));
      if (cn) detail.appendChild(el("p", "ev-thin", "Cone from " + cn.event.day0 + " (" + cn.event.category.replace(/_/g, " ") + ", " + cn.event.tier + "): the blue band is the middle half of " + cn.n + " similar closed cases from other companies (price x (1 + their move vs the market)); dashed = median" + (cn.thin ? ". Thin: a band of past cases, not a forecast. " : ". ") + "Latest cases: " + (cn.cases || []).map(function (q) { return q.ticker + " " + q.day0 + " (" + q.day5_pct + "% at day 5, " + q.day20_pct + "% at day 20)"; }).join("; ")));
      else if (c.cone) detail.appendChild(el("p", "ev-thin", "No cone: " + c.cone.note));
      var m = el("p", "ev-thin", t + " · " + c.dates[0] + " to " + c.dates[n - 1] + " · " + (c.events || []).length + " reader events in view");
      detail.appendChild(m);
    }
    function showEvent(e) {
      detail.textContent = "";
      var cd = e.ci != null ? cards[e.ci] : null;
      if (cd) detail.appendChild(card(cd));
      var ctx = e.context || {};
      detail.appendChild(el("p", "ev-thin", "Extra inputs on Day 0: volume " + (ctx.volume_x == null ? "unavailable" : ctx.volume_x + "x normal") +
        " · IV percentile " + (ctx.iv_percentile == null ? "unavailable" : Math.round(ctx.iv_percentile * 100) + "%") +
        " · semis trend " + (ctx.semis_up == null ? "unavailable" : ctx.semis_up ? "up" : "down") +
        " · market trend " + (ctx.market_up == null ? "unavailable" : ctx.market_up ? "up" : "down") +
        " · last earnings surprise " + (ctx.last_earnings_surprise_pct == null ? "unavailable" : ctx.last_earnings_surprise_pct + "%") +
        " · paper signal " + (e.signal || "none (before the ticket start or watch tier)")));
    }
    sel.addEventListener("change", function () { draw(sel.value); });
    draw(names[0]);
  }

  function renderCase(cp) {
    var box = $("case");
    box.textContent = "";
    if (!cp || !cp.categories) return;
    box.appendChild(el("h2", null, "What happens after each kind of event"));
    box.appendChild(el("p", "ev-thin", "Median of each group, as % move versus the market (SPY) from the close before Day 0. Drawdown and run-up are the worst and best point in the next 20 sessions; recovery = sessions from the low back to zero. Size of company is unavailable (no market cap stored). Groups under 30 cases are marked thin."));
    var t = el("table", "ev-cells"), hr = el("tr");
    ["Era", "Group", "Tier", "Cases", "Day 0 %", "Day 5 %", "Day 20 %", "Worst %", "Best %", "Recovery (sessions)", "IV change 5d", "Volume x", "In a regime block", "Note"].forEach(function (h) { hr.appendChild(el("th", null, h)); });
    t.appendChild(hr);
    var f = function (v) { return v == null ? "unavailable" : String(v); };
    cp.categories.forEach(function (c) {
      var r = el("tr");
      [c.era.replace("_", "-"), pool(c.pool), c.tier, c.n, f(c.day0_pct), f(c.day5_pct), f(c.day20_pct), f(c.max_drawdown_pct), f(c.max_runup_pct), f(c.recovery_days), f(c.iv_change_5d), f(c.volume_x), Math.round(c.in_a_regime_block_share * 100) + "%", c.note || ""].forEach(function (v, i) { r.appendChild(el("td", i > 2 && i < 13 ? "n" : null, String(v))); });
      t.appendChild(r);
    });
    box.appendChild(t);
    var sm = cp.sample;
    if (sm && sm.events) {
      box.appendChild(el("h3", null, sm.ticker + " sample timeline"));
      box.appendChild(el("p", "ev-thin", "Each step is looked up in our own filings. Steps without a matching filing say \"not in data\"; nothing is filled in from memory."));
      var ul = el("ul");
      sm.events.forEach(function (e) {
        ul.appendChild(el("li", null, e.label + ": " + (e.found.length ? e.found.map(function (h) { return h.date + " " + h.form + (h.items ? " item " + h.items : "") + (h.day0_move_x != null ? ", Day 0 " + h.day0_move_x + "x" : "") + (h.iv_ratio != null ? ", IV x" + h.iv_ratio : ""); }).join("; ") : e.status)));
      });
      box.appendChild(ul);
      (sm.anchors_asked || []).forEach(function (a) { box.appendChild(el("p", "ev-thin", "Anchor " + a.date + ": " + a.status)); });
      box.appendChild(el("p", null, "Emotion check: " + sm.mismatch));
      if (sm.paper_call) box.appendChild(el("p", null, "Paper call on the latest " + sm.ticker + " event (" + sm.paper_call.event_day0 + "): " + sm.paper_call.call + " (" + sm.paper_call.reasons.join("; ") + "). " + sm.paper_call.note + "."));
    }
    var pr = cp.proof;
    if (pr && pr.status === "ok" && pr.cases.length) {
      box.appendChild(el("h3", null, "Small-sample proof: same pattern or wide spread?"));
      box.appendChild(el("p", null, pr.verdict));
      var W = 700, H = 260, L = 40, mn = 0, mx = 0;
      pr.cases.forEach(function (c) { c.path.forEach(function (v) { mn = Math.min(mn, v); mx = Math.max(mx, v); }); });
      var pad = (mx - mn) * 0.1 || 1; mn -= pad; mx += pad;
      var n = pr.cases[0].path.length, X = function (i) { return L + i * (W - L - 10) / (n - 1); }, Y = function (v) { return 10 + (mx - v) / (mx - mn) * (H - 30); };
      var svg = sv("svg", { viewBox: "0 0 " + W + " " + H, width: "100%", role: "img", "aria-label": "paths of the proof cases" }, box);
      sv("line", { x1: L, x2: W - 10, y1: Y(0), y2: Y(0), stroke: "#6f7d99" }, svg);
      var KC = { "CEO surprise exit": "#e0645c", "clearly good": "#4fbf7a", "clearly bad": "#b9a6ff" };
      pr.cases.forEach(function (c) {
        var ln = sv("polyline", { points: c.path.map(function (v, i) { return X(i) + "," + Y(v); }).join(" "), fill: "none", stroke: KC[c.kind] || "#999", "stroke-width": c.kind === "CEO surprise exit" ? 1.4 : 2.4, opacity: 0.9 }, svg);
        sv("title", {}, ln).textContent = c.kind + " " + c.ticker + " " + c.day0;
      });
      var lb = sv("text", { x: L, y: H - 4, fill: "#8a96b0", "font-size": 10 }, svg); lb.textContent = "sessions from -5 to +20 around Day 0 (% vs market)";
      var t2 = el("table", "ev-cells"), h2 = el("tr");
      ["Kind", "Company", "Day 0", "What", "Day 0 %", "Day 5 %", "Day 20 %", "Worst %", "IV change 5d", "Volume x", "Regime"].forEach(function (h) { h2.appendChild(el("th", null, h)); });
      t2.appendChild(h2);
      pr.cases.forEach(function (c) {
        var r = el("tr");
        [c.kind, c.ticker, c.day0, c.category.replace(/_/g, " "), c.day0_pct, c.day5_pct, c.day20_pct, c.max_drawdown_pct, c.iv_change_5d == null ? "unavailable" : c.iv_change_5d, c.volume_x == null ? "unavailable" : c.volume_x, c.regime].forEach(function (v, i) { r.appendChild(el("td", i > 3 && i < 10 ? "n" : null, String(v))); });
        t2.appendChild(r);
      });
      box.appendChild(t2);
    }
  }

  function renderMagnitude(mg) {
    var box = $("magnitude");
    box.textContent = "";
    if (!mg || !mg.conditioning) return;
    box.appendChild(el("h2", null, "Size of the move: does knowing the company help?"));
    box.appendChild(el("p", "ev-thin", "Direction is often the same across companies; the size is not. Each test event (2025 on) is compared with the median of earlier events from the same group: layer, company size, and how jumpy the stock was before. If the leftover spread is much smaller than the raw spread, the group explains size. Frozen rules, counted, paper only."));
    var t = el("table", "ev-cells"), hr = el("tr");
    ["Side", "Train", "Test", "Raw spread (IQR, pts)", "After grouping", "Ratio", "Direction hit", "Result"].forEach(function (h) { hr.appendChild(el("th", null, h)); });
    t.appendChild(hr);
    Object.keys(mg.conditioning.sides).forEach(function (k) {
      var v = mg.conditioning.sides[k], r = el("tr");
      [k, v.n_train, v.n_test, v.iqr_raw == null ? "n/a" : v.iqr_raw, v.iqr_after == null ? "n/a" : v.iqr_after, v.ratio == null ? "n/a" : v.ratio,
       v.direction_hit == null ? "n/a" : Math.round(v.direction_hit * 100) + "% (" + Math.round(v.direction_band[0] * 100) + "-" + Math.round(v.direction_band[1] * 100) + ")", (v.rating || "").toUpperCase() + ": " + (v.why || "")].forEach(function (x, i) { r.appendChild(el("td", i > 0 && i < 7 ? "n" : null, String(x))); });
      t.appendChild(r);
    });
    box.appendChild(t);
    var es = mg.exit_split;
    if (es && es.status === "ok") {
      box.appendChild(el("h3", null, "CEO surprise exits, split by layer, size and pre-event jumpiness"));
      box.appendChild(el("p", null, es.n + " exits: day-5 spread " + es.iqr_raw + " pts before grouping, " + es.iqr_after + " after (ratio " + es.ratio + "). " + es.note + "."));
      var t2 = el("table", "ev-cells"), h2 = el("tr");
      ["By", "Group", "Exits", "Day-5 median %", "Share up", "Note"].forEach(function (h) { h2.appendChild(el("th", null, h)); });
      t2.appendChild(h2);
      es.groups.forEach(function (g) { var r = el("tr"); [g.by, g.group, g.n, g.day5_median, Math.round(g.up_share * 100) + "%", g.note || ""].forEach(function (x, i) { r.appendChild(el("td", i > 1 && i < 5 ? "n" : null, String(x))); }); t2.appendChild(r); });
      box.appendChild(t2);
    }
    var gs = (mg.groups || []).filter(function (g) { return g.n >= 8; }).slice(0, 24);
    if (gs.length) {
      box.appendChild(el("h3", null, "Move by group (AI-race era, 8+ cases shown; under 30 is thin)"));
      var t3 = el("table", "ev-cells"), h3 = el("tr");
      ["Side", "Layer", "Size", "Cases", "Up", "Day 5 25th / median / 75th %", "Day 20 median %", "Note"].forEach(function (h) { h3.appendChild(el("th", null, h)); });
      t3.appendChild(h3);
      gs.forEach(function (g) { var r = el("tr"); [g.side, g.layer.replace(/_/g, " "), g.size, g.n, Math.round(g.p_up * 100) + "% (" + Math.round(g.band[0] * 100) + "-" + Math.round(g.band[1] * 100) + ")", g.day5_p25 + " / " + g.day5_p50 + " / " + g.day5_p75, g.day20_p50, g.note || ""].forEach(function (x, i) { r.appendChild(el("td", i > 2 && i < 7 ? "n" : null, String(x))); }); t3.appendChild(r); });
      box.appendChild(t3);
    }
    var cp = mg.capture || {}, names = Object.keys(cp).sort();
    if (names.length) {
      box.appendChild(el("h3", null, "Spillover: how much of the move linked names show on the same day"));
      box.appendChild(el("p", "ev-thin", "Capture = the linked name's Day 0 move divided by this name's (both in multiples of normal), median over events where this name moved 2x normal or more. Linked = moved together over the 120 sessions before (correlation 0.6+). Pairs with 8+ events only. Negative = moves the other way."));
      var ul = el("ul");
      names.slice(0, 40).forEach(function (n) { ul.appendChild(el("li", null, n + ": " + cp[n].map(function (c) { return c.linked + " " + c.capture + " (" + c.events + " events)"; }).join(", "))); });
      box.appendChild(ul);
    }
    box.appendChild(el("p", "ev-thin", "Parked: " + Object.keys(mg.parked || {}).map(function (k) { return k.replace(/_/g, " ") + " (" + mg.parked[k] + ")"; }).join("; ") + "."));
  }

  function renderUniverse(u, hidden) {
    var box = $("universe");
    box.textContent = "";
    if (!u || !u.corrections) return;
    box.appendChild(el("h2", null, "Universe audit: every background fact, sourced or marked unverified"));
    box.appendChild(el("p", "ev-thin", u.rule + ". The app shows only the AI tech complex" + (hidden && hidden.length ? "; hidden from this page: " + hidden.join(", ") + " (data kept)" : "") + ". " + (u.audit ? "SEC ticker check ran " + String(u.audit.made).slice(0, 16) + "." : "The SEC ticker check has not run yet.")));
    var t = el("table", "ev-cells"), hr = el("tr");
    ["Subject", "Old belief", "Verified fact", "Status", "Source (read on)"].forEach(function (h) { hr.appendChild(el("th", null, h)); });
    t.appendChild(hr);
    u.corrections.forEach(function (c) {
      var r = el("tr");
      [c.subject, c.old_belief, c.verified_fact, c.status.toUpperCase()].forEach(function (x) { r.appendChild(el("td", null, String(x))); });
      var td = el("td"); if (c.source_url) { var a = el("a", null, c.retrieved_on || "link"); a.href = c.source_url; a.target = "_blank"; a.rel = "noopener"; td.appendChild(a); } else td.appendChild(el("span", null, "no source found")); r.appendChild(td);
      t.appendChild(r);
    });
    box.appendChild(t);
    if (u.anchors && u.anchors.length) {
      box.appendChild(el("h3", null, "Listing, lock-up and index anchors"));
      var ul = el("ul");
      u.anchors.forEach(function (a) { ul.appendChild(el("li", null, a.date + " " + a.ticker + " " + a.kind.replace(/_/g, " ") + ": " + a.detail + " [" + a.status + "]")); });
      box.appendChild(ul);
    }
    if (u.audit && u.audit.new_names) {
      box.appendChild(el("h3", null, "SEC records for the newly listed names"));
      var ul2 = el("ul");
      Object.keys(u.audit.new_names).forEach(function (k) { var v = u.audit.new_names[k]; ul2.appendChild(el("li", null, k + ": " + (v.name ? v.name + ", " + v.exchange + ", first S-1 " + (v.first_s1 || "none") + ", first 424B4 " + (v.first_424b4 || "none") + ", first 10-Q " + (v.first_10q || "none") : v.status))); });
      box.appendChild(ul2);
    }
  }

  function renderGraph(g) {
    var box = $("graph");
    box.textContent = "";
    if (!g || !g.edges) return;
    box.appendChild(el("h2", null, "Relationship graph v" + g.version));
    box.appendChild(el("p", "ev-thin", "Edges: money (investor), customer, supplier, competitor. Sourced edges (verified, reported, 10-K) feed the similar-case weights; unverified ones are hypotheses measured only. Spillover = what the linked name did around this name's big days (2x normal or more), market-adjusted, counted with Wilson bands; needs 8+ events, GREEN at 30+. Non-traded nodes (" + (g.non_traded || []).join(", ") + ") have no price, so their edges are kept but not measured. Anthropic (ANT) is public since 2026-11-19."));
    var W = 520, H = 420, cx = W / 2, cy = H / 2, R = 170, nodes = {};
    g.edges.forEach(function (e) { nodes[e.src] = 1; nodes[e.dst] = 1; });
    var names = Object.keys(nodes).sort(), pos = {};
    names.forEach(function (n, i) { var ang = 2 * Math.PI * i / names.length; pos[n] = [cx + R * Math.cos(ang), cy + R * Math.sin(ang)]; });
    var svg = sv("svg", { viewBox: "0 0 " + W + " " + H, width: "100%", role: "img", "aria-label": "relationship graph" }, box);
    var COL = { verified: "#4fbf7a", reported: "#9fd08a", sec_10k: "#4aa3c9", unverified: "#6f7d99" };
    g.edges.forEach(function (e) {
      var a = pos[e.src], b = pos[e.dst]; if (!a || !b) return;
      var ln = sv("line", { x1: a[0], y1: a[1], x2: b[0], y2: b[1], stroke: COL[e.status] || "#999", "stroke-width": e.rating === "green" ? 2.5 : 1, opacity: e.status === "unverified" ? 0.45 : 0.8, "stroke-dasharray": e.status === "unverified" ? "3 3" : "" }, svg);
      sv("title", {}, ln).textContent = e.src + " -> " + e.dst + " (" + e.type + ", " + e.status + "): " + (e.note || "");
    });
    names.forEach(function (n) { var p = pos[n]; sv("circle", { cx: p[0], cy: p[1], r: 3.5, fill: (g.non_traded || []).indexOf(n) >= 0 ? "#e0a64a" : "#cfd8ea" }, svg); var tx = sv("text", { x: p[0] + 5, y: p[1] + 3, fill: "#8a96b0", "font-size": 9 }, svg); tx.textContent = n; });
    var f = function (v) { return v == null ? "n/a" : String(v); };
    function edgeTable(rows) {
      var t = el("table", "ev-cells"), hr = el("tr");
      ["From", "To", "Type", "Status", "Source events", "Lag -1 %", "Lag 0 %", "Lag +1 %", "Lag +2 %", "Lag +3 %", "Same direction at lag 0", "Capture", "Result"].forEach(function (h) { hr.appendChild(el("th", null, h)); });
      t.appendChild(hr);
      rows.forEach(function (e) {
        var r = el("tr"), L = {}; (e.lags || []).forEach(function (l) { L[l.lag] = l; });
        var l0 = L[0] || {};
        [e.src, e.dst, e.type, e.status, e.n, f((L[-1] || {}).median_pct_with_source), f(l0.median_pct_with_source), f((L[1] || {}).median_pct_with_source), f((L[2] || {}).median_pct_with_source), f((L[3] || {}).median_pct_with_source),
         l0.same_dir_share == null ? "n/a" : Math.round(l0.same_dir_share * 100) + "% (" + Math.round(l0.band[0] * 100) + "-" + Math.round(l0.band[1] * 100) + ")", f(e.capture_median), (e.rating ? e.rating.toUpperCase() + ": " : "") + (e.why || "")].forEach(function (x, i) { r.appendChild(el("td", i > 3 && i < 12 ? "n" : null, String(x))); });
        t.appendChild(r);
      });
      return t;
    }
    if (g.proof && g.proof.length) {
      box.appendChild(el("h3", null, "NVDA events: what MU, ORCL, AVGO and ANT did (percent moved WITH the NVDA move; negative = rotation)"));
      box.appendChild(edgeTable(g.proof));
      var SPL = { source_sharp_drop: "NVDA sharp drops (-3x normal or worse)", source_down: "NVDA down days", source_up: "NVDA up days", inside_regime_block: "inside a regime block", outside_regime_block: "outside regime blocks" };
      var ul0 = el("ul");
      g.proof.forEach(function (e) {
        var mv = e.by_move_days;
        if (mv && mv.lags) {
          ul0.appendChild(el("li", mv.beyond_sector ? null : "ev-thin", (mv.beyond_sector ? "" : "[shared sector movement, not edge-specific] ") + e.dst + " on ALL big NVDA days (2x normal or more, event or not; " + mv.n + " days): sign " + (mv.sign || "unknown") + ", capture " + f(mv.capture_median) + "; vs SMH " + (mv.sign_vs_smh || "unknown") + "; lags " + mv.lags.map(function (l) { return l.median_pct_with_source == null ? "n/a" : (l.lag + ": " + l.median_pct_with_source + "%"); }).join(", ") + ". " + (mv.rating ? mv.rating.toUpperCase() + ": " : "") + (mv.why || "")));
          Object.keys(SPL).forEach(function (k) {
            var v = (mv.splits || {})[k]; if (!v) return;
            var lg = (v.lags || []).map(function (l) { return l.median_pct_with_source == null ? "lag " + l.lag + " n/a" : "lag " + l.lag + " " + l.median_pct_with_source + "%"; }).join(", ");
            ul0.appendChild(el("li", "ev-thin", "   " + e.dst + " after " + SPL[k] + " (" + v.n + " days" + (v.n < 30 ? ", thin" : "") + "): " + (v.sign || "too few days") + (v.capture_median != null ? ", capture " + v.capture_median : "") + " | " + lg));
          });
        } else if (mv && mv.why) ul0.appendChild(el("li", null, e.dst + " on big-move days: " + mv.why));
        if (e.thin_history) ul0.appendChild(el("li", null, e.dst + ": thin, only " + e.listed_sessions + " listed sessions of price history."));
        if (!e.splits) { if (e.why) ul0.appendChild(el("li", null, e.dst + ": " + e.why)); return; }
        ul0.appendChild(el("li", null, e.dst + ": sign " + (e.sign || "unknown") + "; versus the chip sector (SMH) instead of the market: " + (e.sign_vs_smh || "unknown") + "; lag 0 " + f(((e.lags_vs_smh || []).filter(function (l) { return l.lag === 0; })[0] || {}).median_pct_with_source) + "%."));
        Object.keys(SPL).forEach(function (k) {
          var v = e.splits[k]; if (!v) return;
          var lg = (v.lags || []).map(function (l) { return l.median_pct_with_source == null ? "lag " + l.lag + " n/a" : "lag " + l.lag + " " + l.median_pct_with_source + "%"; }).join(", ");
          ul0.appendChild(el("li", "ev-thin", "   " + e.dst + " after " + SPL[k] + " (" + v.n + " events" + (v.n < 30 ? ", thin" : "") + "): " + (v.sign || "too few events") + (v.capture_median != null ? ", capture " + v.capture_median : "") + " | " + lg));
        });
      });
      box.appendChild(ul0);
    }
    var meas = g.edges.filter(function (e) { return e.lags; });
    var mvEdges = g.edges.filter(function (e) { return e.by_move_days && e.by_move_days.lags; }).map(function (e) { var m = e.by_move_days; return { src: e.src, dst: e.dst, type: e.type, status: e.status, n: m.n, lags: m.lags, capture_median: m.capture_median, rating: m.rating, why: m.why }; });
    if (meas.length) { box.appendChild(el("h3", null, "Every edge with 8+ reader-event source days (strict)")); box.appendChild(edgeTable(meas)); }
    if (mvEdges.length) { box.appendChild(el("h3", null, "Every edge with 8+ big-move source days (the source moved 2x normal or more, any cause)")); box.appendChild(edgeTable(mvEdges)); }
    var thin = g.edges.filter(function (e) { return !e.lags; });
    if (thin.length) { var d = el("details"); d.appendChild(el("summary", null, thin.length + " edges without enough events or prices")); var ul = el("ul"); thin.forEach(function (e) { ul.appendChild(el("li", null, e.src + " -> " + e.dst + " (" + e.type + ", " + e.status + "): " + (e.why || "") + (e.note ? " | " + e.note : ""))); }); d.appendChild(ul); box.appendChild(d); }
    if (g.propagation && g.propagation.length) {
      box.appendChild(el("h3", null, "Latest big events and what linked names did (day 0 / day 1 %, market-adjusted)"));
      var ul3 = el("ul");
      g.propagation.forEach(function (p) { ul3.appendChild(el("li", null, p.src + " " + p.day0 + " " + p.category.replace(/_/g, " ") + " (" + p.x0 + "x normal): " + p.targets.map(function (t) { return t.dst + " " + f(t.day0_pct) + " / " + f(t.day1_pct) + " (" + t.type + ", " + t.status + ")"; }).join("; "))); });
      box.appendChild(ul3);
    }
  }

  function renderStructure(d) {
    var box = $("structure");
    box.textContent = "";
    if (!d || !d.pillars) return;
    box.appendChild(el("h2", null, "Board structure: who moves the AI complex"));
    box.appendChild(el("p", "ev-thin", "Pillars as measured from our own price history (their big days, AI-race era). Role is by rule: hub = reaches 20+ names, cluster driver = 5 to 19, watch = fewer. Reach = names that follow the pillar's big days beyond what their own layer peers do (leave-one-out). The raw and sector columns show how much of the reach is the group moving together. Counted, not trained. No trade call."));
    var t = el("table", "ev-cells"), hr = el("tr");
    ["Pillar", "Role", "Names reached", "Raw / vs SMH", "Graph edges", "Biggest followers (weight)"].forEach(function (h) { hr.appendChild(el("th", null, h)); });
    t.appendChild(hr);
    d.pillars.forEach(function (p) {
      var tr = el("tr");
      [p.ticker, p.role, p.names_reached, (p.names_reached_raw == null ? "?" : p.names_reached_raw) + " / " + (p.names_reached_smh == null ? "?" : p.names_reached_smh), p.edges,
        (p.top_names || []).map(function (n) { return n.name + " " + n.weight; }).join(", ")].forEach(function (x, i) { tr.appendChild(el("td", i === 2 || i === 4 ? "n" : null, String(x))); });
      t.appendChild(tr);
    });
    box.appendChild(t);
    box.appendChild(el("h3", null, "Morning read for " + d.board_date + " (made " + String(d.made_at || "").slice(0, 16).replace("T", " ") + " UTC, before the bell)"));
    var an = d.anchors || [];
    var ul = el("ul");
    if (!an.length) ul.appendChild(el("li", "ev-thin", "No anchors stored for the next two days."));
    an.forEach(function (a) { ul.appendChild(el("li", null, a.ticker + " " + a.date + " " + a.timing + " (" + (a.binary ? "binary, direction unknown" : "signed") + ", " + a.source + "): " + a.note)); });
    box.appendChild(ul);
    var ul2 = el("ul");
    (d.read || []).forEach(function (line) { ul2.appendChild(el("li", null, String(line).replace(/\*\*/g, ""))); });
    box.appendChild(ul2);
    (d.notes || []).forEach(function (n) { box.appendChild(el("p", "ev-thin", n)); });
    var sl = d.state_lines || {};
    var slk = Object.keys(sl).sort();
    if (slk.length) {
      box.appendChild(el("h3", null, "State of every stock on the board (" + slk.length + "; display only, size first, direction 50/50)"));
      var ul3 = el("ul");
      slk.forEach(function (k) { ul3.appendChild(el("li", null, String(sl[k]))); });
      box.appendChild(ul3);
    }
    if ((d.flags || []).length) {
      box.appendChild(el("h3", null, "Window flags (display only, paper only, graded at the close)"));
      var ul4 = el("ul");
      d.flags.forEach(function (f) { ul4.appendChild(el("li", null, f.ticker + " " + f.text)); });
      box.appendChild(ul4);
    }
    if (d.guess_board) {
      var gb = d.guess_board;
      box.appendChild(el("h3", null, "Live guesses, paper loop (every morning size guess is stored and graded when its 5-session answer is known)"));
      box.appendChild(el("p", "ev-thin", "Graded before-bell guesses: " + gb.graded + ". Waiting for their answer: " + gb.pending + ". Dry runs, never counted: " + gb.dry_run + ". " + gb.verdict + "."));
      if ((gb.rows || []).length) {
        var gul = el("ul");
        gb.rows.forEach(function (r) { gul.appendChild(el("li", null, r.engine + ": skill vs base rate " + (r.skill_vs_base == null ? "n/a" : r.skill_vs_base.toFixed(3)) + (r.skill_vs_dumb_vol == null ? "" : ", vs dumb volatility " + r.skill_vs_dumb_vol.toFixed(3)))); });
        box.appendChild(gul);
      }
    }
    if (d.knobs) {
      var kb = d.knobs;
      box.appendChild(el("p", "ev-thin", "Trust knobs (0 to 10, dose weight = knob / 10): real " + kb.real + ", reported " + kb.reported + ", hype/rumor " + kb.rumor + ", untiered " + kb.untiered +
        ". Tiers are " + (kb.tiers_apply ? "ON" : "OFF (shadow only)") + ". Door shrink toward 50%: " + (kb.door_shrink && kb.door_shrink.apply ? "ON, k " + kb.door_shrink.k : "OFF") + "."));
    }
    if (d.pipes) {
      var pp = Object.keys(d.pipes).map(function (k) { var v = d.pipes[k]; return k + ": " + v.status + (v.last_ok_minutes_ago != null ? " (" + v.last_ok_minutes_ago + " min ago)" : ""); });
      box.appendChild(el("p", "ev-thin", "News pipes: " + pp.join("; ") + ". A silent pipe is flagged, the others keep running."));
    }
    renderTimeline(box, d.timeline);
  }

  function renderTimeline(box, tl) {
    if (!tl) return;
    box.appendChild(el("h3", null, "Timelines and scenarios: good / bad / wait (both doors always shown, the call is yours)"));
    if (tl.error) { box.appendChild(el("p", "ev-thin", "Not built: " + tl.error)); return; }
    (tl.rules || []).forEach(function (r) { box.appendChild(el("p", "ev-thin", r)); });
    Object.keys(tl.by_ticker || {}).forEach(function (t) {
      var v = tl.by_ticker[t];
      box.appendChild(el("h4", null, t + ((v.wait_days || []).length ? "  WAIT DAYS: " + v.wait_days.join(", ") : "")));
      var ul = el("ul");
      v.events.forEach(function (e) { ul.appendChild(el("li", null, e.text)); });
      if (v.stack) {
        var k = v.stack;
        ul.appendChild(el("li", null, "Stacked, next " + tl.window_sessions + " sessions (" + k.events + " events): expected " + k.expected + "%, middle half " + k.p25 + "% to " + k.p75 + "%, worst " + k.worst + "%, best " + k.best + "% (" + k.combinations + " door combinations; " + k.assumes + ")."));
      }
      box.appendChild(ul);
    });
  }

  function renderIntegration(rows) {
    var box = $("integration");
    box.textContent = "";
    if (!rows || !rows.length) return;
    box.appendChild(el("h2", null, "No silos: every factor in one ticker-day table"));
    box.appendChild(el("p", "ev-thin", "Each row is one factor. 'Linked' = it is an input of the one cell model (trial 4), which reads only from the one ticker-day table. Coverage = share of AI-race ticker-days where the factor is known. Red rows are parked inputs or sources that are still empty, with the reason."));
    var t = el("table", "ev-cells"), hr = el("tr");
    ["Factor", "Linked in the cell model", "Coverage", "Source", "Colour", "Join made, or why parked"].forEach(function (h) { hr.appendChild(el("th", null, h)); });
    t.appendChild(hr);
    rows.forEach(function (r) {
      var tr = el("tr");
      [r.factor, r.linked ? "yes" : "no", Math.round(r.coverage * 100) + "%", r.source, r.rating.toUpperCase(), r.join].forEach(function (x, i) { tr.appendChild(el("td", i === 2 ? "n" : null, String(x))); });
      t.appendChild(tr);
    });
    box.appendChild(t);
  }

  function renderPatterns(rows) {
    var box = $("patterns");
    box.textContent = "";
    if (!rows || !rows.length) return;
    box.appendChild(el("h2", null, "How fast each kind of news fades"));
    box.appendChild(el("p", "ev-thin", "Middle absolute move on Day 0 to Day 5 in multiples of that stock's quiet-day move (25th to 75th percentile in brackets). Needs 30+ cases; thinner groups say so. Stacking uses the measured sub-additive 0.56 from step 0; spillover is parked."));
    var t = el("table", "ev-cells");
    var hr = el("tr"); ["Group", "Era", "Cases", "Day 0", "+1", "+2", "+3", "+4", "+5"].forEach(function (h) { hr.appendChild(el("th", null, h)); }); t.appendChild(hr);
    rows.forEach(function (p) {
      var r = el("tr");
      r.appendChild(el("td", null, pool(p.pool))); r.appendChild(el("td", null, p.era === "ai_race" ? "AI-race era" : "Before the AI race"));
      r.appendChild(el("td", "n", String(p.n)));
      if (p.median_x) p.median_x.forEach(function (m, k) { r.appendChild(el("td", "n", m + " (" + p.p25_x[k] + "–" + p.p75_x[k] + ")")); });
      else { var td = el("td", "ev-thin", p.note); td.colSpan = 6; r.appendChild(td); }
      t.appendChild(r);
    });
    box.appendChild(t);
  }

  var FEAT = { net_dose: "net dose (poison minus antidote)", bad_p: "bad-news poison", good_p: "good-news antidote", since_last: "sessions since last event",
    to_next_earn: "sessions to next earnings", recent_move_x: "recent move vs quiet", volume_x: "volume vs normal", surprise: "earnings surprise",
    iv_pct: "IV percentile", iv_missing: "IV unknown", semis_up: "chip-sector trend", rel20: "chips vs market" };
  function renderModel(m) {
    var box = $("model");
    box.textContent = "";
    if (!m || (!m.quick && !m.full)) return;
    box.appendChild(el("h2", null, "Timeline model (paper only, never the default)"));
    box.appendChild(el("p", "ev-thin", "One model reads each stock's whole news timeline (fading good news (antidote) and bad news (poison) by category, netted into one daily dose, repeats, days to the next filing, quiet baseline, volume, earnings surprise, chip-sector backdrop, IV where it exists) and gives the chance of an up 5-day move versus the market. It was trained on Nov 2022 to 2024 and scored only on 2025 onward days it never saw, against a coin flip, the base rate and our counted odds. Lower log loss is better."));
    box.appendChild(el("p", "ev-thin", "Trial 2 adds the emotion layer (fear from option prices, attention, storm, sector mood, novelty, and how dose and mood interact). It was registered before its result, uses the same split, and looks at the same 2025+ days trial 1 did, so treat it as a second look, not a fresh test."));
    var t = el("table", "ev-cells");
    var hr = el("tr"); ["Test", "Rating", "Train rows", "Test rows", "Log loss: model", "coin", "base rate", "counted odds", "Confident-day hit rate"].forEach(function (h) { hr.appendChild(el("th", null, h)); }); t.appendChild(hr);
    [["quick", "Trial 1 quick: NVDA, AMD, SMCI"], ["full", "Trial 1 all AI-race tickers"], ["quick2", "Trial 2 (emotion layer) quick"], ["full2", "Trial 2 (emotion layer) all tickers"]].forEach(function (p) {
      var v = m[p[0]]; if (!v) return;
      if (v.parked) { box.appendChild(el("p", "ev-thin", p[1] + ": " + v.why)); return; }
      var ll = v.log_loss || {}, r = el("tr");
      r.appendChild(el("td", null, p[1])); r.appendChild(el("td", null, v.rating)); r.appendChild(el("td", "n", String(v.n_train))); r.appendChild(el("td", "n", String(v.n_test)));
      ["model", "coin", "base_rate", "counted_odds"].forEach(function (k) { r.appendChild(el("td", "n", ll[k] == null ? "unavailable" : String(ll[k]))); });
      r.appendChild(el("td", null, v.confident_hit_rate == null ? "too few confident days" : Math.round(v.confident_hit_rate * 100) + "% on " + v.confident_days + " days" + (v.confident_band ? " (band " + Math.round(v.confident_band[0] * 100) + "–" + Math.round(v.confident_band[1] * 100) + "%)" : "")));
      t.appendChild(r);
      box.appendChild(t);
      box.appendChild(el("p", "ev-thin", p[1] + ": " + v.why));
      var rv = v.regime_views;
      if (rv) Object.keys(rv).forEach(function (k2) {
        var w = rv[k2];
        box.appendChild(el("p", "ev-thin", "  " + p[1] + ", " + k2.replace(/_/g, " ") + ": " + (w.log_loss ? w.days + " days, log loss model " + w.log_loss.model + " vs coin " + w.log_loss.coin + ", counted odds " + w.log_loss.counted_odds : w.days + " days, " + w.note)));
      });
    });
    var lat = (m.full && m.full.latest) || {};
    var names = Object.keys(lat).sort();
    if (names.length) {
      box.appendChild(el("h3", null, "Latest reading per stock (what is pushing it)"));
      names.slice(0, 40).forEach(function (n) {
        var x = lat[n];
        box.appendChild(el("div", "ev-thin", n + " " + x.date + ": " + Math.round(x.p_up * 100) + "% chance up over 5 days. Biggest pushes: " +
          x.top_contributions.map(function (c) { return (FEAT[c.feature] || c.feature) + " " + (c.log_odds > 0 ? "+" : "") + c.log_odds; }).join(", ") + "."));
      });
    }
  }

  function wilson(k, n) {
    var z = 1.96, p = k / n, d = 1 + z * z / n, c = p + z * z / (2 * n), m = z * Math.sqrt(p * (1 - p) / n + z * z / (4 * n * n));
    return [(c - m) / d, (c + m) / d];
  }
  function renderHeatmap(charts) {
    var box = $("heatmap");
    box.textContent = "";
    var names = Object.keys(charts || {}).filter(function (t) { return charts[t] && charts[t].net; }).sort();
    if (!names.length) return;
    box.appendChild(el("h2", null, "Calendar heatmap: dose and mood, day by day"));
    box.appendChild(el("p", "ev-thin", "Left half of each day = net dose: green is good news (antidote) still in the price, red is bad news (poison), pale is neither. Right half = fear: purple is stronger the higher the option-implied fear percentile; grey means unknown. A white ring marks volume of at least 2x normal. Click a day for its factors and for similar earlier days across all the AI stocks (counted only with 30+ closed cases)."));
    var sel = el("select", "ev-sel");
    names.forEach(function (t) { var o = el("option", null, t); o.value = t; sel.appendChild(o); });
    box.appendChild(sel);
    var grid = el("div", "ev-heat"); box.appendChild(grid);
    var info = el("div", "ev-detail"); box.appendChild(info);
    function bucketNet(v) { return v == null ? null : v > 0.15 ? "good" : v < -0.15 ? "bad" : "flat"; }
    function bucketFear(v) { return v == null ? "unknown" : v >= 0.66 ? "high" : v <= 0.33 ? "low" : "mid"; }
    function similar(t, i) {
      var c = charts[t], bn = bucketNet(c.net[i]), bf = bucketFear(c.fear ? c.fear[i] : null), day = new Date(c.dates[i]);
      var ups = 0, n = 0, xs = [];
      Object.keys(charts).forEach(function (u) {
        var d = charts[u]; if (!d.net || !d.fwd5) return;
        for (var k = 0; k < d.dates.length; k++) {
          if (d.fwd5[k] == null || bucketNet(d.net[k]) !== bn || bucketFear(d.fear ? d.fear[k] : null) !== bf) continue;
          if ((day - new Date(d.dates[k])) / 86400000 < 10) continue;          // its 5-day outcome had to be closed before this day
          n++; xs.push(d.fwd5[k]); if (d.fwd5[k] > 0) ups++;
        }
      });
      xs.sort(function (a, b) { return a - b; });
      return { n: n, bn: bn, bf: bf, ups: ups, med: n ? xs[Math.floor(n / 2)] : null };
    }
    function show(t, i) {
      var c = charts[t], s = similar(t, i);
      info.textContent = "";
      info.appendChild(el("p", null, t + " " + c.dates[i] + ": net dose " + (c.net[i] == null ? "unavailable" : c.net[i]) + " (" + (s.bn || "unknown") + "), fear percentile " +
        (c.fear && c.fear[i] != null ? Math.round(c.fear[i] * 100) + "%" : "unknown (no option history)") + ", volume " + (c.vol && c.vol[i] != null ? c.vol[i] + "x normal" : "unavailable") +
        ", SEC filings in the last 5 sessions " + (c.burst && c.burst[i] != null ? c.burst[i] : "unavailable") + ", spillover from linked names " + (c.spill && c.spill[i] != null ? c.spill[i] : "none") + ", regime blocks that day: see the strips on the chart."));
      if (s.bn == null) return;
      if (s.n >= 30) {
        var w = wilson(s.ups, s.n);
        info.appendChild(el("p", null, "Similar earlier days across all stocks (dose " + s.bn + ", fear " + s.bf + "): " + s.n + " cases, " + Math.round(s.ups / s.n * 100) + "% were up over the next 5 days versus the market (95% band " +
          Math.round(w[0] * 100) + "–" + Math.round(w[1] * 100) + "%), middle move " + s.med + "x normal." + (w[0] <= 0.5 && w[1] >= 0.5 ? " The band includes 50%, so no clear lean." : "")));
      } else {
        info.appendChild(el("p", "ev-thin", "Similar earlier days (dose " + s.bn + ", fear " + s.bf + "): too few cases (n=" + s.n + "). No odds shown."));
      }
    }
    function draw(t) {
      grid.textContent = ""; info.textContent = "";
      var c = charts[t], hdr = ["Mon", "Tue", "Wed", "Thu", "Fri"];
      hdr.forEach(function (h) { grid.appendChild(el("span", "ev-hh", h)); });
      var first = new Date(c.dates[0]); var pad = (first.getUTCDay() + 6) % 7;
      for (var k = 0; k < pad && pad < 5; k++) grid.appendChild(el("span", "ev-hc"));
      c.dates.forEach(function (d, i) {
        var cell = el("button", "ev-hc"); cell.type = "button";
        var n = c.net[i], f = c.fear ? c.fear[i] : null;
        var left = n == null ? "#222b40" : n >= 0 ? "rgba(95,191,143," + Math.min(1, 0.1 + Math.abs(n)) + ")" : "rgba(224,100,92," + Math.min(1, 0.1 + Math.abs(n)) + ")";
        var right = f == null ? "#2a3248" : "rgba(160,120,230," + (0.15 + 0.85 * f) + ")";
        cell.style.background = "linear-gradient(90deg," + left + " 50%," + right + " 50%)";
        if (c.vol && c.vol[i] != null && c.vol[i] >= 2) cell.style.outline = "2px solid #fff";
        var sp = c.spill ? c.spill[i] : null;
        if (sp != null && Math.abs(sp) >= 0.02) cell.style.boxShadow = "inset 0 -5px 0 " + (sp > 0 ? "rgba(79,191,122," : "rgba(224,100,92,") + Math.min(1, 0.25 + Math.abs(sp)) + ")";
        cell.title = d; cell.appendChild(el("small", null, d.slice(8)));
        cell.addEventListener("click", function () { show(t, i); });
        grid.appendChild(cell);
      });
    }
    sel.addEventListener("change", function () { draw(sel.value); });
    draw(names[0]);
  }

  function renderStory(st) {
    var box = $("story");
    box.textContent = "";
    if (!st || !st.taxonomy) return;
    box.appendChild(el("h2", null, "Story chains and pattern transfer"));
    box.appendChild(el("p", "ev-thin", "The same kind of news at different tech giants, counted step by step. Everything here is read from the filings with fixed word rules (no AI), measured against the chip sector (SMH) in multiples of that stock's normal quiet move. Odds appear only at 30+ closed cases; thinner groups say so."));
    var t = el("table", "ev-cells");
    var hr = el("tr"); ["Event class", "Reader categories", "8-K items", "AI-race events"].forEach(function (h) { hr.appendChild(el("th", null, h)); }); t.appendChild(hr);
    st.taxonomy.forEach(function (c) {
      var r = el("tr"); r.appendChild(el("td", null, c.cls.replace(/_/g, " "))); r.appendChild(el("td", null, c.reader_categories.map(pool).join(", "))); r.appendChild(el("td", null, c.items_8k.join(", "))); r.appendChild(el("td", "n", String(c.events_ai_race))); t.appendChild(r);
    });
    box.appendChild(t);
    var ex = st.exits || {};
    box.appendChild(el("h3", null, "Leader exits (CEO, CFO, chair): " + (ex.found || 0) + " found in cached 8-K Item 5.02 text"));
    if (ex.filings_without_cached_text) box.appendChild(el("p", "ev-thin", ex.filings_without_cached_text + " Item 5.02 filings have no cached text and are not counted."));
    if ((ex.cells || []).length) {
      var t2 = el("table", "ev-cells");
      var h2 = el("tr"); ["Role", "Kind", "Era", "Events", "Closed", "Day 0 move (x normal)", "5-day %", "6–20 day %", "IV vs before", "Volume", "Odds"].forEach(function (h) { h2.appendChild(el("th", null, h)); }); t2.appendChild(h2);
      ex.cells.forEach(function (c) {
        var r = el("tr");
        [c.role, c.kind.toLowerCase(), c.era === "ai_race" ? "AI race" : "before", c.events, c.closed, c.median_day0_x, c.median_5d_pct, c.median_6_20d_pct, c.median_iv_ratio, c.median_volume_x].forEach(function (v) { r.appendChild(el("td", "n", v == null ? "unavailable" : String(v))); });
        r.appendChild(el("td", c.p_up == null ? "ev-thin" : "", c.p_up == null ? c.note : Math.round(c.p_up * 100) + "% up (band " + Math.round(c.band[0] * 100) + "–" + Math.round(c.band[1] * 100) + "%)"));
        t2.appendChild(r);
      });
      box.appendChild(t2);
    }
    (ex.worked_pairs || []).forEach(function (p) {
      var d = el("div", "ev-similar");
      d.textContent = p.pair.join(" vs ") + ": " + (p.both ? p.examples.map(function (x) { return x.ticker + " " + x.day0 + " (" + x.role + " " + x.kind.toLowerCase() + ", Day 0 " + (x.x0 == null ? "unavailable" : x.x0 + "x") + ", 5 days " + (x.fwd_1_5 == null ? "unavailable" : x.fwd_1_5 + "%") + ")"; }).join("  |  ") : "one or both have no leader exit in the cached filings, so there is nothing to compare yet.");
      box.appendChild(d);
    });
    if ((ex.recent || []).length) {
      box.appendChild(el("p", "ev-thin", "Latest exits, each with the earlier same-type exits at other companies (their 5-day outcome had closed before this one):"));
      ex.recent.slice(0, 15).forEach(function (x) {
        box.appendChild(el("div", "ev-similar", x.ticker + " " + x.day0 + " · " + x.role + " " + x.kind.toLowerCase() + " · Day 0 " + (x.x0 == null ? "unavailable" : x.x0 + "x") + " · volume " + (x.volume_x == null ? "unavailable" : x.volume_x + "x") + " · regime " + (x.blocks || "unknown") +
          " · analogs: " + ((x.analogs || []).map(function (a) { return a.ticker + " " + a.day0 + " (" + (a.fwd_1_5 > 0 ? "+" : "") + a.fwd_1_5 + "%)"; }).join(", ") || "none yet")));
      });
    }
    var lg = st.legal || {};
    box.appendChild(el("h3", null, "Legal and government chain: " + (lg.hits || 0) + " ladder hits in cached filings"));
    box.appendChild(el("p", "ev-thin", lg.paper_vs_talk || ""));
    var steps = ["1_PROBE_OR_HEARING", "2_SUBPOENA", "3_REFERRAL", "4_CHARGES_OR_FILING", "5_VERDICT_OR_SETTLEMENT"];
    var by = ((lg.transitions || {}).by_step) || {};
    var t3 = el("table", "ev-cells");
    var h3 = el("tr"); ["Step", "Seen next (count)", "Next-step cases", "Typical days to next step"].forEach(function (h) { h3.appendChild(el("th", null, h)); }); t3.appendChild(h3);
    steps.forEach(function (s) {
      var v = by[s] || { n: 0, next: {}, note: "too few cases (n=0, need 30)" }, r = el("tr");
      r.appendChild(el("td", null, s.replace(/_/g, " ")));
      r.appendChild(el("td", v.n ? "" : "ev-thin", v.n ? Object.keys(v.next).map(function (k) { return k.replace(/_/g, " ") + " " + v.next[k]; }).join(", ") : "nothing observed"));
      r.appendChild(el("td", "n", String(v.n) + (v.odds_shown ? "" : " (thin: no odds)")));
      r.appendChild(el("td", "n", v.days_median == null ? "unavailable" : v.days_median + " (range " + v.days_range[0] + "–" + v.days_range[1] + ")"));
      t3.appendChild(r);
    });
    box.appendChild(t3);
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
      renderCharts(doc.charts || {}, doc.cards || [], doc.regime_spans || []);
      renderPatterns(doc.patterns || []);
      renderStory(doc.story);
      renderCase(doc.case_paths);
      renderMagnitude(doc.magnitude);
      renderStructure(doc.structure);
      renderGraph(doc.graph);
      renderUniverse(doc.universe, doc.hidden_tickers);
      renderIntegration(doc.integration);
      renderHeatmap(doc.charts || {});
      renderModel(doc.timeline_model);
      var box = $("cards");
      box.appendChild(el("h2", null, "Events (newest first)"));
      if (doc.cards_trimmed && doc.cards_trimmed.omitted) {
        box.appendChild(el("p", "muted", doc.cards_trimmed.omitted + " older cards left out to stay under the site limit (oldest kept: " + doc.cards_trimmed.oldest_kept + ")."));
      }
      (doc.cards || []).slice(0, 200).forEach(function (c) { box.appendChild(card(c)); });
    })
    .catch(function () { $("state-msg").textContent = "Could not load the event desk."; });
}());
