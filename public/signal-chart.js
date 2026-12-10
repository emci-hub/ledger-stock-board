/**
 * Pick chart for /signals (docs/plans/signals-chart/PLAN.md), modelled on the face-card chart
 * (public/stock-chart.js): real daily closes on the left, then the zones the contract math gives at
 * expiry (doubles / profit / small loss / loses it all), and three dotted paths good / messy / bad whose
 * width is the counted chance. A path points at a zone, never at a price target. Draws only what the
 * server's `view` block carries; a missing piece is left out. Re-drawn at the box's pixel width so text
 * stays readable on a phone.
 */
(function (global) {
  "use strict";
  var NS = "http://www.w3.org/2000/svg";
  function s(tag, a, t) { var n = document.createElementNS(NS, tag); for (var k in a) n.setAttribute(k, a[k]); if (t != null) n.textContent = t; return n; }
  function isNum(x) { return typeof x === "number" && isFinite(x); }
  function day(d) { return Date.parse(d + "T12:00:00Z"); }
  function money(v) { return "$" + v.toFixed(2); }
  function fmtDay(d) { var t = new Date(d + "T12:00:00Z"); return isNaN(t.getTime()) ? d : t.toLocaleDateString("en-US", { timeZone: "UTC", month: "short", day: "numeric" }); }

  function draw(v, W) {
    if (!v || !v.now || !isNum(v.now.close)) return null;
    var Z = v.zones, sc = v.scenarios, cone = v.cone, now = v.now.date, c = v.now.close;
    var hist = (v.closes || []).filter(function (h) { return h.date <= now; });
    if (!hist.length || hist[hist.length - 1].date < now) hist.push({ date: now, close: c });
    var exp = Z && Z.expiry && Z.expiry > now ? Z.expiry : null;
    var phone = W < 520, H = phone ? 300 : 330, ml = phone ? 8 : 12, mr = phone ? 44 : 90, mt = 22, mb = 40;
    var hasHist = hist.length > 1;
    var xNow = ml + (W - ml - mr) * (hasHist ? (phone ? 0.42 : 0.5) : 0.12), xEnd = W - mr;
    var vals = hist.map(function (h) { return h.close; });
    if (Z) vals.push(Z.strike, Z.breakeven, Z.doubles);
    if (cone) vals.push(cone.low, cone.high);
    var lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals), pad = (hi - lo) * 0.1 || 1;
    lo -= pad; hi += pad;
    function y(p) { return mt + (H - mt - mb) * (1 - (p - lo) / (hi - lo)); }
    function x(d) {
      var t0 = day(hist[0].date);
      if (d <= now) return hasHist ? ml + (xNow - ml) * ((day(d) - t0) / Math.max(1, day(now) - t0)) : xNow;
      return exp ? xNow + (xEnd - xNow) * ((day(d) - day(now)) / Math.max(1, day(exp) - day(now))) : xEnd;
    }
    var svg = s("svg", { viewBox: "0 0 " + W + " " + H, width: W, height: H, class: "sc-chart", role: "img", "aria-label": "Real closes, then the price zones by expiry and how past cases ended" });
    var top = mt, bot = H - mb, pw = xEnd - xNow;
    svg.appendChild(s("rect", { x: xNow, y: top, width: pw, height: bot - top, class: "proj" }));
    if (Z) {
      var call = Z.side === "call";
      var zs = call ? [[hi, Z.doubles, "z-win2"], [Z.doubles, Z.breakeven, "z-win"], [Z.breakeven, Z.strike, "z-meh"], [Z.strike, lo, "z-lose"]]
                    : [[lo, Z.doubles, "z-win2"], [Z.doubles, Z.breakeven, "z-win"], [Z.breakeven, Z.strike, "z-meh"], [Z.strike, hi, "z-lose"]];
      zs.forEach(function (z) { var a = y(z[0]), b = y(z[1]); svg.appendChild(s("rect", { x: xNow, y: Math.min(a, b), width: pw, height: Math.abs(b - a), class: z[2] })); });
    }
    if (cone) svg.appendChild(s("path", { d: "M" + xNow + "," + y(c) + " L" + xEnd + "," + y(cone.high) + " L" + xEnd + "," + y(cone.low) + " Z", class: "cone" }));
    if (Z) [[Z.doubles, "x2", "doubles " + money(Z.doubles)], [Z.breakeven, "be", "breakeven " + money(Z.breakeven)], [Z.strike, "k", "strike " + money(Z.strike)]].forEach(function (l) {
      svg.appendChild(s("line", { x1: phone || !hasHist ? xNow : ml, x2: xEnd, y1: y(l[0]), y2: y(l[0]), class: "lvl " + l[1] }));
      svg.appendChild(s("text", { x: (phone || !hasHist ? xNow : ml) + 4, y: y(l[0]) - 4 }, l[2]));
    });
    svg.appendChild(s("text", { x: ml + 2, y: top - 8, class: "muted" }, "REAL"));
    svg.appendChild(s("text", { x: xNow + 4, y: top - 8, class: "muted" }, "BY EXPIRY"));
    if (hasHist) svg.appendChild(s("polyline", { points: hist.map(function (h) { return x(h.date).toFixed(1) + "," + y(h.close).toFixed(1); }).join(" "), class: "hist" }));
    if (sc && Z) {
      var span = cone ? (cone.high - cone.low) / 2 : Math.abs(Z.doubles - c);
      var ends = {
        good: call ? Math.max(Z.doubles, c + span * 0.9) : Math.min(Z.doubles, c - span * 0.9),
        messy: (Z.doubles + Z.strike) / 2,
        bad: call ? Math.min(Z.strike, c - span * 0.6) : Math.max(Z.strike, c + span * 0.6),
      };
      sc.forEach(function (b) {
        var ey = y(Math.max(lo, Math.min(hi, ends[b.key])));
        svg.appendChild(s("path", { d: "M" + xNow + "," + y(c) + " Q" + (xNow + pw * 0.55) + "," + y(c) + " " + (xEnd - 4) + "," + ey, class: "path " + b.key, "stroke-width": (1 + b.chance / 12).toFixed(1) }));
        svg.appendChild(s("circle", { cx: xEnd - 4, cy: ey, r: 4, class: b.key }));
        svg.appendChild(s("text", { x: xEnd + 6, y: ey + 4, class: "big " + b.key }, Math.round(b.chance) + "%" + (phone ? "" : " " + b.key)));
      });
    }
    svg.appendChild(s("circle", { cx: xNow, cy: y(c), r: 5, class: "now" }));
    svg.appendChild(s("text", { x: hasHist ? xNow - 6 : xNow + 8, y: y(c) + 20, "text-anchor": hasHist ? "end" : "start", class: "big" }, "now " + money(c)));
    var ticks = [[now, "today", "middle"]];
    if (hasHist) ticks.unshift([hist[0].date, fmtDay(hist[0].date), "start"]);
    if (exp) ticks.push([exp, "expires " + fmtDay(exp), "end"]);
    ticks.forEach(function (d) {
      var xx = x(d[0]);
      svg.appendChild(s("line", { x1: xx, x2: xx, y1: top, y2: bot, class: "tick" }));
      svg.appendChild(s("text", { x: xx, y: bot + 16, "text-anchor": d[2], class: "muted" }, d[1]));
    });
    return svg;
  }

  global.drawSignalChart = draw;
})(window);
