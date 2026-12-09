/**
 * Face-card chart (spec §10.4): actual history left, scenario branches right,
 * dashed pre-story anchor across the whole chart, the all-good branch in two
 * stages (leg at the gate, then the climb), price band + chance at each branch
 * end, and a date axis. It draws only numbers the record and pushed closes
 * carry; a branch without numeric bands is listed as text, never guessed.
 */
(function (global) {
  "use strict";
  var NS = "http://www.w3.org/2000/svg";
  function s(tag, attrs, text) {
    var n = document.createElementNS(NS, tag);
    for (var k in attrs) n.setAttribute(k, attrs[k]);
    if (text != null) n.textContent = text;
    return n;
  }
  function day(ymd) { return Date.parse(ymd + "T12:00:00Z"); }
  function isNum(x) { return typeof x === "number" && isFinite(x); }

  function draw(c) {
    var ch = c.chart || {};
    var hist = (c.history && c.history.closes && c.history.closes.length ? c.history.closes.map(function (h) { return { date: h.date, price: h.close }; }) : (ch.points || []))
      .filter(function (p) { return p.date && isNum(p.price); });
    var nowYmd = (c.computedAt || "").slice(0, 10);
    var price = c.price && isNum(c.price.value) ? c.price.value : null;
    if (!hist.length && price === null) return null;
    if (price !== null && (!hist.length || hist[hist.length - 1].date < nowYmd)) hist.push({ date: nowYmd, price: price });
    var branches = (ch.branches || []).filter(function (b) { return isNum(b.low) && isNum(b.high); });

    var W = 900, H = 340, ml = 56, mr = 190, mt = 18, mb = 56;
    var xNow = ml + (W - ml - mr) * 0.62, xEnd = W - mr;
    var gate = c.header && c.header.nextGate && c.header.nextGate.date;
    var dated = (ch.dates || []).filter(function (d) { return d.date; }).map(function (d) { return d.date; });
    var start = [hist[0].date].concat(dated).sort()[0];
    var later = dated.concat(gate ? [gate] : []).filter(function (d) { return d > nowYmd; }).sort();
    var end = later.length ? later[later.length - 1] : null;

    function x(ymd) {
      var t = day(ymd);
      if (ymd <= nowYmd) return ml + (xNow - ml) * ((t - day(start)) / Math.max(1, day(nowYmd) - day(start)));
      if (!end) return xEnd;
      return xNow + (xEnd - 24 - xNow) * ((t - day(nowYmd)) / Math.max(1, day(end) - day(nowYmd)));
    }
    var vals = hist.map(function (h) { return h.price; });
    if (isNum(ch.anchor)) vals.push(ch.anchor);
    branches.forEach(function (b) { vals.push(b.low, b.high); if (isNum(b.legLow)) vals.push(b.legLow, b.legHigh); });
    var lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals), pad = (hi - lo) * 0.08 || 1;
    lo -= pad; hi += pad;
    function y(v) { return mt + (H - mt - mb) * (1 - (v - lo) / (hi - lo)); }

    var svg = s("svg", { viewBox: "0 0 " + W + " " + H, role: "img", "aria-label": "Price history and scenario branches", class: "fc-chart" });
    svg.appendChild(s("rect", { x: xNow, y: mt, width: W - mr - xNow, height: H - mt - mb, class: "proj-bg" }));
    svg.appendChild(s("text", { x: xNow + 6, y: mt + 12, class: "lbl muted" }, "PROJECTED"));
    svg.appendChild(s("text", { x: ml + 4, y: mt + 12, class: "lbl muted" }, "REAL"));

    if (isNum(ch.anchor)) {
      svg.appendChild(s("line", { x1: ml, x2: W - mr, y1: y(ch.anchor), y2: y(ch.anchor), class: "anchor" }));
      svg.appendChild(s("text", { x: W - mr + 6, y: y(ch.anchor) + 4, class: "lbl" }, "anchor $" + ch.anchor));
    }
    var pts = hist.map(function (h) { return x(h.date).toFixed(1) + "," + y(h.price).toFixed(1); }).join(" ");
    svg.appendChild(s("polyline", { points: pts, class: "hist" }));
    hist.forEach(function (h) { if (h.label) svg.appendChild(s("text", { x: x(h.date) + 4, y: y(h.price) + 14, class: "lbl muted" }, h.label + " $" + h.price)); });

    var nx = x(nowYmd), ny = y(hist[hist.length - 1].price);
    svg.appendChild(s("circle", { cx: nx, cy: ny, r: 4, class: "now" }));

    branches.forEach(function (b, i) {
      var mid = (b.low + b.high) / 2;
      var path = "M" + nx + "," + ny;
      if (isNum(b.legLow) && isNum(b.legHigh) && gate) {
        var gx = x(gate), legMid = (b.legLow + b.legHigh) / 2;
        svg.appendChild(s("rect", { x: gx - 5, y: y(b.legHigh), width: 10, height: Math.max(2, y(b.legLow) - y(b.legHigh)), class: "band b" + i }));
        svg.appendChild(s("text", { x: gx - 8, y: y(b.legHigh) - 4, class: "lbl", "text-anchor": "end" }, "leg $" + b.legLow + "–" + b.legHigh));
        path += " L" + gx + "," + y(legMid);
      }
      path += " L" + (xEnd - 6) + "," + y(mid);
      svg.appendChild(s("path", { d: path, class: "branch b" + i }));
      svg.appendChild(s("rect", { x: xEnd - 6, y: y(b.high), width: 12, height: Math.max(2, y(b.low) - y(b.high)), class: "band b" + i }));
      svg.appendChild(s("text", { x: xEnd + 10, y: y(mid) + 4, class: "lbl" }, b.name + " " + (b.priceBand || "") + " · " + (b.chance || "?")));
    });

    var axisY = H - mb + 14, row = 0;
    (ch.dates || []).forEach(function (d) {
      var xx = d.date ? x(d.date) : xEnd;
      svg.appendChild(s("line", { x1: xx, x2: xx, y1: mt, y2: H - mb, class: "tick" }));
      svg.appendChild(s("text", { x: xx, y: axisY + 14 * (row++ % 3), class: "lbl muted", "text-anchor": "middle" }, d.label));
    });
    return svg;
  }

  global.drawFaceCardChart = draw;
})(window);
