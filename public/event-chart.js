/* Price line with event markers for one stock (from /api/events doc.charts[ticker]). Display only.
   Green/red/amber shading = good/bad/mixed news fading; circles = reader events (bigger = higher grade);
   dashed lines = earnings and macro dates (brighter when still ahead); small ticks = volume at least 2x normal.
   Nothing here is computed from a model: it draws what the snapshot carries. Text is set with textContent only. */
(function () {
  "use strict";
  var SVGNS = "http://www.w3.org/2000/svg";
  var SHADE = { good: "#5fbf8f", bad: "#e0645c", mixed: "#d6a84a", band: "#4a5a78", quiet: "#1a2233" };
  var CODE = { q: "quiet", b: "band", g: "good", r: "bad", m: "mixed" };
  var TIERCOL = { confirmed: "#e0645c", watch: "#d6a84a", good: "#5fbf8f" };

  function sv(tag, attrs, parent) {
    var n = document.createElementNS(SVGNS, tag);
    Object.keys(attrs || {}).forEach(function (k) { n.setAttribute(k, attrs[k]); });
    if (parent) parent.appendChild(n);
    return n;
  }

  /** draw(host, c, opts): c = doc.charts[ticker]; opts.ticker, opts.sessions (how many recent sessions), opts.onEvent(e). */
  function draw(host, c, opts) {
    opts = opts || {};
    host.textContent = "";
    var total = c.close.length;
    var keep = Math.min(total, opts.sessions || 260);
    var off = total - keep;
    var W = 900, H = 300, L = 40, R = 10, T = 10, PB = 270;
    var svg = sv("svg", { viewBox: "0 0 " + W + " " + H, width: "100%", role: "img", "aria-label": (opts.ticker || "") + " price chart with reader events" }, host);
    var closes = c.close.slice(off);
    var vals = closes.filter(function (x) { return x != null; });
    if (!vals.length) return false;
    var lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals), pad = (hi - lo) * 0.08 || 1;
    lo -= pad; hi += pad;
    var dx = (W - L - R) / Math.max(1, keep + 15);                       // room on the right for upcoming dates
    var X = function (i) { return L + (i - off) * dx; };
    var Y = function (v) { return T + (hi - v) / (hi - lo) * (PB - T); };
    var idx = {};
    c.dates.forEach(function (d, i) { idx[d] = i; });
    var vis = function (i) { return i != null && i >= off; };
    if (c.state) for (var i = off; i < total; i++) {
      var st = CODE[c.state[i]] || "quiet", p = Math.max(c.good_p ? c.good_p[i] : 0, c.bad_p ? c.bad_p[i] : 0);
      if (st !== "quiet") sv("rect", { x: X(i), y: T, width: dx + 0.5, height: PB - T, fill: SHADE[st], opacity: st === "band" ? 0.12 : Math.min(0.5, 0.12 + p * 0.4) }, svg);
    }
    sv("polyline", { points: closes.map(function (v, k) { return v == null ? null : X(off + k) + "," + Y(v); }).filter(Boolean).join(" "), fill: "none", stroke: "#cfd8ea", "stroke-width": 1.8 }, svg);
    [lo + pad, (lo + hi) / 2, hi - pad].forEach(function (v) {
      var tx = sv("text", { x: 2, y: Y(v) + 3, fill: "#8a96b0", "font-size": 11 }, svg);
      tx.textContent = v.toFixed(0);
    });
    (c.volume_flags || []).forEach(function (i) {
      if (!vis(i)) return;
      sv("line", { x1: X(i) + dx / 2, x2: X(i) + dx / 2, y1: PB - 8, y2: PB, stroke: "#99aabb", "stroke-width": 2 }, svg);
    });
    var lastDate = new Date(c.dates[total - 1]);
    (c.anchors || []).forEach(function (a) {
      var x = null;
      if (a.date in idx) { if (!vis(idx[a.date])) return; x = X(idx[a.date]); }
      else if (a.upcoming) x = X(total - 1 + Math.min(15, Math.round((new Date(a.date) - lastDate) / 86400000 * 5 / 7)));
      if (x == null) return;
      var ln = sv("line", { x1: x, x2: x, y1: T, y2: PB, stroke: a.kind === "earnings" ? "#b9a6ff" : (a.kind === "listing" ? "#e0c050" : "#6f7d99"), "stroke-dasharray": "3 3", opacity: a.upcoming ? 1 : 0.45 }, svg);
      sv("title", {}, ln).textContent = (a.kind === "earnings" ? "Earnings " : (a.kind === "listing" ? "Listing anchor (" + (a.status || "unverified") + ") " + (a.name || "") + " " : "Macro " + (a.name || "") + " ")) + a.date + (a.upcoming ? " (upcoming)" : "") + (a.surprise_pct != null ? ", surprise " + a.surprise_pct + "%" : "");
    });
    var stack = {};
    (c.events || []).forEach(function (e) {
      var i = idx[e.day0];
      if (!vis(i) || c.close[i] == null) return;
      var k = stack[i] = (stack[i] || 0) + 1;
      var r = 4 + (e.grade == null ? 2 : e.grade) * 0.9;
      var cx = X(i), cy = Y(c.close[i]) - 12 - (k - 1) * 18;
      var tip = (e.category || "event") + " " + e.day0 + ", grade " + (e.grade == null ? "?" : e.grade) + ", Day 0 move " + (e.x == null ? "unavailable" : e.x + "x");
      var g = sv("g", { style: "cursor:pointer", tabindex: "0", role: "button", "aria-label": tip }, svg);
      sv("circle", { cx: cx, cy: cy, r: Math.max(14, r + 6), fill: "transparent" }, g);   // finger-sized hit area
      var dot = sv("circle", { cx: cx, cy: cy, r: r, fill: TIERCOL[e.tier] || "#999", opacity: 0.85, stroke: "#0b1020", "stroke-width": 1 }, g);
      sv("title", {}, dot).textContent = tip;
      var fire = function () { if (opts.onEvent) opts.onEvent(e); };
      g.addEventListener("click", fire);
      g.addEventListener("keydown", function (ev) { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); fire(); } });
    });
    return true;
  }

  window.EventChart = { draw: draw };
}());
