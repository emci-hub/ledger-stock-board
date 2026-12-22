/* Share Size Calculator (Stock page; the noise-zone idea). Pure arithmetic on numbers already on the page: last close and the 5-day 68% swing band.
   It teaches one idea: when swings get wider, normal noise reaches a tight level, so you either give it more room or use fewer shares for the same dollar risk.
   Not a recommendation and not an order; it never names a level to act on. Works in the browser (window.NoiseZone) and in Node (require). Everything is set with textContent. */
(function (root) {
  "use strict";

  var BUFFERS = [[1, "1\u00D7 normal swing"], [1.5, "1.5\u00D7 extra room (unusual move)"]];
  var RISKS = [50, 100, 250, 500];
  var RECENT = 10, PRIOR = 60;

  function sd(a) {
    var v = a.filter(function (x) { return x != null && isFinite(x); });
    if (v.length < Math.max(6, a.length - 3)) return null;
    var m = v.reduce(function (s, x) { return s + x; }, 0) / v.length;
    return Math.sqrt(v.reduce(function (s, x) { return s + (x - m) * (x - m); }, 0) / (v.length - 1));
  }
  /* how wide the last 10 daily moves are against the 60 before them (1 = the same as usual). Null without 72 closes. */
  function swingRatio(close) {
    if (!close || close.length < RECENT + PRIOR + 2) return null;
    var r = [];
    for (var i = 1; i < close.length; i++) r.push(close[i] != null && close[i - 1] ? close[i] / close[i - 1] - 1 : null);
    var a = sd(r.slice(r.length - RECENT)), b = sd(r.slice(r.length - RECENT - PRIOR, r.length - RECENT));
    return a != null && b != null && b > 0 ? a / b : null;
  }

  /* price = last close, movePct = the 5-day 68% swing in percent, risk = max dollars, buffer = 1 or 1.5, ratio = swingRatio (or null) */
  function calc(o) {
    var price = Number(o.price), move = Number(o.movePct), risk = Number(o.risk), buffer = Number(o.buffer) || 1;
    if (!(price > 0) || !(move > 0) || !(risk > 0)) return null;
    var room = price * move / 100 * buffer;
    var shares = Math.floor(risk / room);
    var out = { price: price, room: room, down: price - room, up: price + room, shares: shares, cost: shares * price, buffer: buffer, ratio: null };
    if (o.ratio != null && isFinite(o.ratio) && o.ratio > 0) {
      var usualRoom = room / o.ratio, usualShares = Math.floor(risk / usualRoom);
      out.ratio = o.ratio; out.usualShares = usualShares;
      out.change = o.ratio >= 1.1 ? { word: "fewer", pct: Math.round((1 - 1 / o.ratio) * 100) } : o.ratio <= 0.9 ? { word: "more", pct: Math.round((1 / o.ratio - 1) * 100) } : { word: "same", pct: 0 };
    }
    return out;
  }
  function usd(x) { return "$" + (Math.abs(x) >= 100 ? x.toFixed(0) : x.toFixed(2)); }
  function money(x) { return "$" + Math.round(x).toLocaleString("en-US"); }

  function lines(c, risk) {
    if (!c) return null;
    var l = {
      level: "Price a swing away: " + usd(c.down) + " down or " + usd(c.up) + " up (\u00B1" + usd(c.room) + " per share)",
      size: c.shares >= 1 ? c.shares + " share" + (c.shares === 1 ? "" : "s") + " \u2248 " + money(c.cost) + " position, so a move of that size costs about " + money(c.shares * c.room) + " (your limit is " + money(risk) + ")"
                          : "At this much room, " + money(risk) + " of risk buys less than 1 share"
    };
    if (c.ratio != null) {
      var x = c.ratio.toFixed(1) + "\u00D7";
      l.compare = c.change.word === "same"
        ? "Swings lately are about usual (" + x + ", last 10 days against the 60 before), so the share count is about the same as a usual stretch."
        : "Swings lately are " + x + " usual (last 10 days against the 60 before) \u2192 about " + c.change.pct + "% " + c.change.word + " shares for the same " + money(risk) + " risk (" + c.shares + " now, " + c.usualShares + " in a usual stretch).";
    }
    return l;
  }

  var api = { BUFFERS: BUFFERS, RISKS: RISKS, swingRatio: swingRatio, calc: calc, lines: lines };

  /* ---- the card (browser) ---- */
  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }
  /* box = the panel element. ch = the stock's chart {close}. band = EventChart.rangeFor(ch, earnNext) or null. */
  function mount(box, ch, band) {
    box.textContent = "";
    if (!band || !(band.pct > 0) || !(band.last > 0)) { box.hidden = true; return; }
    box.hidden = false;
    var ratio = swingRatio(ch && ch.close), S = { risk: 100, buffer: 1 };
    var wrap = el("div", "nz"), det = el("div", "nz-body");
    det.hidden = true;                                   // collapsed by default so it is not mistaken for timing
    var tog = el("button", "tdy-btn nz-sum", "Share Size Calculator \u25BE"); tog.type = "button";
    tog.setAttribute("aria-expanded", "false");
    tog.addEventListener("click", function () { det.hidden = !det.hidden; tog.setAttribute("aria-expanded", String(!det.hidden)); tog.textContent = "Share Size Calculator " + (det.hidden ? "\u25BE" : "\u25B4"); });
    wrap.appendChild(tog); wrap.appendChild(det);
    det.appendChild(el("p", "nz-explain", "When a stock\u2019s swings get wider, a tight stop gets hit by normal noise \u2014 so you either give it more room, or use smaller size to keep the same dollar risk."));

    var rl = el("div", "nz-row"); rl.appendChild(el("span", "nz-lbl", "Max dollar risk"));
    var pills = el("div", "tdy-pills nz-pills"); rl.appendChild(pills);
    var custom = el("input", "nz-in"); custom.type = "number"; custom.min = "1"; custom.max = "1000000"; custom.step = "any"; custom.inputMode = "decimal"; custom.placeholder = "Custom $"; custom.setAttribute("aria-label", "Custom maximum dollar risk");
    rl.appendChild(custom); det.appendChild(rl);
    var bl = el("div", "nz-row"); bl.appendChild(el("span", "nz-lbl", "Room"));
    var bpills = el("div", "tdy-pills nz-pills"); bl.appendChild(bpills); det.appendChild(bl);

    var out = el("div", "nz-out"); out.setAttribute("aria-live", "polite");
    var o1 = el("p", "nz-line"), o2 = el("p", "nz-line nz-big"), o3 = el("p", "nz-line nz-cmp");
    out.appendChild(o1); out.appendChild(o2); out.appendChild(o3); det.appendChild(out);
    det.appendChild(el("p", "nz-foot", "Math sandbox for learning, not trade advice or an order. Stops do not protect against overnight gaps (like earnings)."));
    box.appendChild(wrap);

    function paint() {
      pills.textContent = "";
      RISKS.forEach(function (r) {
        var b = el("button", "tdy-pill", "$" + r); b.type = "button";
        b.setAttribute("aria-pressed", S.risk === r && !custom.value ? "true" : "false");
        b.addEventListener("click", function () { S.risk = r; custom.value = ""; paint(); });
        pills.appendChild(b);
      });
      bpills.textContent = "";
      BUFFERS.forEach(function (x) {
        var b = el("button", "tdy-pill", x[1]); b.type = "button";
        b.setAttribute("aria-pressed", S.buffer === x[0] ? "true" : "false");
        b.addEventListener("click", function () { S.buffer = x[0]; paint(); });
        bpills.appendChild(b);
      });
      var c = calc({ price: band.last, movePct: band.pct, risk: S.risk, buffer: S.buffer, ratio: ratio }), l = lines(c, S.risk);
      o1.textContent = l ? l.level : "Needs a price and a 5-day swing.";
      o2.textContent = l ? l.size : "";
      o3.textContent = l && l.compare ? l.compare : (ratio == null ? "Not enough price history to compare today\u2019s swings with a usual stretch." : "");
    }
    custom.addEventListener("input", function () {
      var v = Number(custom.value);
      if (v > 0 && isFinite(v)) S.risk = v;
      paint();
    });
    paint();
  }
  api.mount = mount;

  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.NoiseZone = api;
}(typeof window !== "undefined" ? window : globalThis));
