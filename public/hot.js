/* Hot spots: which stocks are worth a look right now. Display only. It says HOW BIG a day to expect, never which way.
   A stock is "hot" when at least 2 of 4 plain, stored signals fire. Works in the browser (window.Hot) and in Node (require). */
(function (root) {
  "use strict";
  var RULES = { swingX: 1.5, volumeX: 1.5, moveX: 2, soonDays: 7, need: 2, lookback: 60 };   // soonDays 7 calendar days is about 5 sessions

  function returns(close) {
    var r = [];
    for (var i = 1; i < close.length; i++) r.push(close[i] != null && close[i - 1] ? close[i] / close[i - 1] - 1 : null);
    return r;
  }
  function sd(a) {
    var v = a.filter(function (x) { return x != null && isFinite(x); });
    if (v.length < 20) return null;
    var m = v.reduce(function (s, x) { return s + x; }, 0) / v.length;
    return Math.sqrt(v.reduce(function (s, x) { return s + (x - m) * (x - m); }, 0) / (v.length - 1));
  }
  /* today's move and how it compares with this stock's own normal day (the 60 sessions before it) */
  function dayMove(ch) {
    if (!ch || !ch.close || ch.close.length < 3) return null;
    var r = returns(ch.close), last = r[r.length - 1];
    if (last == null) return null;
    var s = sd(r.slice(Math.max(0, r.length - 1 - RULES.lookback), r.length - 1));
    return { pct: last * 100, x: s ? Math.abs(last) / s : null, date: ch.dates[ch.dates.length - 1] };
  }
  /* one normal day for this stock: std. dev. of its last 60 daily moves (as a fraction). Null with fewer than 20 usable days. */
  function dailySd(ch) {
    if (!ch || !ch.close || ch.close.length < 22) return null;
    var r = returns(ch.close);
    return sd(r.slice(Math.max(0, r.length - RULES.lookback)));
  }
  /* typical week: std. dev. of the overlapping 5-session moves inside the last 60 sessions (about 56 values, as a fraction).
     It uses real weekly moves, not a daily number scaled up. Null with fewer than 20 usable weekly moves. */
  function weekSd(ch) {
    if (!ch || !ch.close || ch.close.length < 26) return null;
    var c = ch.close.slice(Math.max(0, ch.close.length - 1 - RULES.lookback)), r = [];
    for (var i = 5; i < c.length; i++) r.push(c[i] != null && c[i - 5] ? c[i] / c[i - 5] - 1 : null);
    return sd(r);
  }
  function volumeX(ch) {
    var v = ch && ch.vol;
    if (!v || !v.length) return null;
    var x = v[v.length - 1];
    return x == null || !isFinite(x) ? null : x;
  }
  /* first own dated event at or after today, day precision only. daysBetween(a, b) is passed in so Node can test this. */
  function nextDated(card, today, daysBetween) {
    var best = null;
    (card.events || []).forEach(function (e) {
      if (!e.lands || String(e.lands).length < 10 || e.precision === "window") return;
      var d = daysBetween(today, String(e.lands).slice(0, 10));
      if (d >= 0 && (best == null || d < best.days)) best = { days: d, lands: String(e.lands).slice(0, 10), label: e.label };
    });
    return best;
  }
  /* facts for one stock: signals that fired (text + id), how many, and the raw pieces a tile shows */
  function facts(card, ch, today, daysBetween) {
    var f = [], dm = dayMove(ch), vx = volumeX(ch), nx = nextDated(card, today, daysBetween), b = card.big_move || null;
    var sx = b && b.p_big != null && b.base_rate ? b.p_big / b.base_rate : null;
    if (sx != null && sx >= RULES.swingX && !b.stale) f.push({ id: "swing", text: sx.toFixed(1) + "× usual swing" });
    if (vx != null && vx >= RULES.volumeX) f.push({ id: "volume", text: "Volume " + vx.toFixed(1) + "× normal" });
    if (dm && dm.x != null && dm.x >= RULES.moveX) f.push({ id: "move", text: "Day move " + dm.x.toFixed(1) + "× usual" });
    if (nx && nx.days <= RULES.soonDays) f.push({ id: "date", text: nx.label + (nx.days === 0 ? " today" : " in " + nx.days + (nx.days === 1 ? " day" : " days")) });
    return { signals: f, n: f.length, hot: f.length >= RULES.need, day: dm, next: nx, swingX: sx, volX: vx };
  }
  /* every stock, hottest first: most signals, then the bigger swing ratio, then A-Z. Returns {ticker: facts} plus an ordered list. */
  function rank(cards, charts, today, daysBetween) {
    var by = {}, list = [];
    (cards || []).forEach(function (c) {
      var f = facts(c, charts && charts[c.ticker], today, daysBetween);
      f.ticker = c.ticker; by[c.ticker] = f; list.push(f);
    });
    list.sort(function (a, b) { return b.n - a.n || (b.swingX || 0) - (a.swingX || 0) || (a.ticker < b.ticker ? -1 : 1); });
    return { by: by, list: list, hot: list.filter(function (f) { return f.hot; }) };
  }
  var api = { RULES: RULES, dailySd: dailySd, weekSd: weekSd, dayMove: dayMove, volumeX: volumeX, nextDated: nextDated, facts: facts, rank: rank };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.Hot = api;
}(typeof window !== "undefined" ? window : globalThis));
