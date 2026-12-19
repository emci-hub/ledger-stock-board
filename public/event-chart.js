/* Price line with a date axis and tappable anchor markers for one stock (from /api/events doc.charts[ticker]). Display only.
   Shading = good/bad/mixed news fading; dots on dashed lines = dated anchors (Earnings, Macro, OPEX, Speaker, Filing),
   solid-bright when still ahead; small ticks along the bottom = volume at least 2x normal.
   Anchors come in as opts.anchors [{key, kind, date, upcoming, size}] and every marker is a finger-sized button that calls
   opts.onAnchor(anchor); EventChart.highlight(host, key) rings one marker. Hover titles are a bonus, never the only way in.
   Nothing here is computed from a model: it draws what the snapshot carries. Text is set with textContent only. */
(function () {
  "use strict";
  var SVGNS = "http://www.w3.org/2000/svg";
  var SHADE = { good: "#5fbf8f", bad: "#e0645c", mixed: "#d6a84a", band: "#4a5a78", quiet: "#1a2233" };
  var CODE = { q: "quiet", b: "band", g: "good", r: "bad", m: "mixed" };
  var MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

  function sv(tag, attrs, parent) {
    var n = document.createElementNS(SVGNS, tag);
    Object.keys(attrs || {}).forEach(function (k) { n.setAttribute(k, attrs[k]); });
    if (parent) parent.appendChild(n);
    return n;
  }
  function kindColor(kind) { var K = window.Anchors && window.Anchors.KINDS; return (K && K[kind] ? K[kind].color : "#8a96b0"); }

  /** draw(host, c, opts): c = doc.charts[ticker]; opts.ticker, opts.sessions, opts.narrow, opts.anchors, opts.onAnchor(a). */
  function draw(host, c, opts) {
    opts = opts || {};
    host.textContent = "";
    var total = c.close.length;
    var keep = Math.min(total, opts.sessions || 260);
    var off = total - keep;
    var narrow = !!opts.narrow;
    var W = narrow ? 520 : 900, H = narrow ? 340 : 330, L = narrow ? 46 : 50, R = 12, T = 14, AX = 34, PB = H - AX, FS = narrow ? 13 : 12;
    var svg = sv("svg", { viewBox: "0 0 " + W + " " + H, width: "100%", role: "img", "aria-label": (opts.ticker || "") + " price over time with dated events" }, host);
    var closes = c.close.slice(off);
    var vals = closes.filter(function (x) { return x != null; });
    if (!vals.length) return false;
    var lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals), pad = (hi - lo) * 0.08 || 1;
    lo -= pad; hi += pad;
    var room = 15;                                                        // sessions of space on the right for upcoming dates
    var dx = (W - L - R) / Math.max(1, keep + room);
    var X = function (i) { return L + (i - off) * dx; };
    var Y = function (v) { return T + (hi - v) / (hi - lo) * (PB - T); };
    var text = function (x, y, s, anchor) { var t = sv("text", { x: x, y: y, fill: "#8a96b0", "font-size": FS, "text-anchor": anchor || "start" }, svg); t.textContent = s; return t; };

    /* shading */
    if (c.state) for (var i = off; i < total; i++) {
      var st = CODE[c.state[i]] || "quiet", p = Math.max(c.good_p ? c.good_p[i] : 0, c.bad_p ? c.bad_p[i] : 0);
      if (st !== "quiet") sv("rect", { x: X(i), y: T, width: dx + 0.5, height: PB - T, fill: SHADE[st], opacity: st === "band" ? 0.12 : Math.min(0.5, 0.12 + p * 0.4) }, svg);
    }
    /* price grid and labels */
    [lo + pad, (lo + hi) / 2, hi - pad].forEach(function (v) {
      sv("line", { x1: L, x2: W - R, y1: Y(v), y2: Y(v), stroke: "#1c2542" }, svg);
      text(L - 6, Y(v) + 4, "$" + v.toFixed(0), "end");
    });
    /* date axis: a tick at the first session of every month, the year on the first label and on every January */
    var ticks = [], lastMonth = "";
    for (var k = off; k < total; k++) {
      var d = c.dates[k], mk = d.slice(0, 7);
      if (mk !== lastMonth) { ticks.push({ i: k, y: +d.slice(0, 4), m: +d.slice(5, 7) - 1 }); lastMonth = mk; }
    }
    var minGap = narrow ? 52 : 60, lastX = -999;
    ticks.forEach(function (t, n) {
      var x = X(t.i);
      sv("line", { x1: x, x2: x, y1: PB, y2: PB + 5, stroke: "#44507a" }, svg);
      if (x - lastX < minGap || endX - x < minGap * 0.6) return;
      lastX = x;
      var label = MON[t.m] + ((n === 0 || t.m === 0) ? " " + (narrow ? "'" + String(t.y).slice(2) : t.y) : "");
      text(x, PB + 22, label, n === 0 ? "start" : "middle");
    });
    var endX = X(total - 1);

    /* price line */
    sv("polyline", { points: closes.map(function (v, q) { return v == null ? null : X(off + q) + "," + Y(v); }).filter(Boolean).join(" "), fill: "none", stroke: "#cfd8ea", "stroke-width": narrow ? 2.4 : 1.9, "stroke-linejoin": "round" }, svg);
    /* today marker */
    sv("line", { x1: endX, x2: endX, y1: T, y2: PB, stroke: "#ffffff", opacity: 0.25 }, svg);
    text(endX + 4, T + 10, "last close");

    /* volume ticks */
    (c.volume_flags || []).forEach(function (i2) {
      if (i2 == null || i2 < off) return;
      sv("line", { x1: X(i2) + dx / 2, x2: X(i2) + dx / 2, y1: PB - 8, y2: PB, stroke: "#99aabb", "stroke-width": 2 }, svg);
    });

    /* anchors */
    var lastDate = new Date(c.dates[total - 1] + "T12:00:00Z");
    function slot(date) {                                                  // first session on or after the date
      for (var j = off; j < total; j++) if (c.dates[j] >= date) return j;
      return -1;
    }
    var drawn = {}, stack = {};
    (opts.anchors || []).forEach(function (a) {
      var x = null, y, j = slot(a.date);
      if (a.date <= c.dates[total - 1] && j >= 0) { x = X(j); y = c.close[j] != null ? Y(c.close[j]) : T + 20; }
      else if (a.date > c.dates[total - 1]) {
        var ahead = Math.round((new Date(a.date + "T12:00:00Z") - lastDate) / 86400000 * 5 / 7);
        if (ahead > room) return;                                          // too far ahead to fit: it stays in the strip only
        x = X(total - 1 + Math.max(1, ahead)); y = T + 24;
      }
      if (x == null) return;
      var col = kindColor(a.kind);
      var n = stack[Math.round(x)] = (stack[Math.round(x)] || 0) + 1;
      y = y - (n - 1) * 22;
      var r = a.size || (narrow ? 8 : 7);
      var g = sv("g", { "data-key": a.key, style: "cursor:pointer", tabindex: "0", role: "button", "aria-label": (a.title || a.kind) + ", " + a.date + (a.upcoming ? ", upcoming" : "") }, svg);
      sv("line", { x1: x, x2: x, y1: T, y2: PB, stroke: col, "stroke-width": a.upcoming ? 1.6 : 1.2, "stroke-dasharray": a.upcoming ? "5 4" : "2 4", opacity: a.upcoming ? 0.95 : 0.5 }, g);
      sv("circle", { cx: x, cy: y, r: Math.max(20, r + 10), fill: "transparent" }, g);   // finger-sized hit area
      sv("circle", { class: "ring", cx: x, cy: y, r: r + 5, fill: "none", stroke: "#fff", "stroke-width": 2, opacity: 0 }, g);
      var dot = sv("circle", { class: "dot", cx: x, cy: y, r: r, fill: a.upcoming ? "#0b1020" : col, stroke: col, "stroke-width": a.upcoming ? 3 : 2 }, g);
      sv("title", {}, dot).textContent = (a.title || a.kind) + " · " + a.date;
      var fire = function () { if (opts.onAnchor) opts.onAnchor(a); };
      g.addEventListener("click", fire);
      g.addEventListener("keydown", function (ev) { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); fire(); } });
      drawn[a.key] = true;
    });
    host.__drawn = drawn;
    return true;
  }

  /** highlight(host, key): ring one marker, clear the others. Returns true when that anchor is on the chart. */
  function highlight(host, key) {
    var found = false;
    Array.prototype.forEach.call(host.querySelectorAll("g[data-key]"), function (g) {
      var on = g.getAttribute("data-key") === key;
      if (on) found = true;
      g.querySelector(".ring").setAttribute("opacity", on ? "1" : "0");
      var dot = g.querySelector(".dot");
      dot.setAttribute("r", String(+dot.getAttribute("r") + (on && !g.__big ? 3 : (!on && g.__big ? -3 : 0))));
      g.__big = on;
    });
    return found;
  }

  window.EventChart = { draw: draw, highlight: highlight };
}());
