/* "What changed since yesterday": facts only, no direction. Browser (window.Changes) and Node (require).
   Two kinds of line. (1) From the stored snapshot itself: stocks whose last close moved 2x or more their usual day, and dated items (filings, earnings) that landed in the last session.
   (2) From this browser's memory of the last time you looked on a different day: stocks that became hot or stopped being hot. The memory stays in this browser (localStorage), nothing is sent anywhere. */
(function (root) {
  "use strict";
  var KEY = "ledger:since";
  function lastDate(ch) { return ch && ch.dates && ch.dates.length ? ch.dates[ch.dates.length - 1] : null; }
  function prevDate(ch) { return ch && ch.dates && ch.dates.length > 1 ? ch.dates[ch.dates.length - 2] : null; }
  /* rank = Hot.rank(...) result; charts = doc.charts; prev = {day, hot: {TICKER: [signal ids]}} or null; day = today's ISO date (Calgary). */
  function compute(rank, charts, prev, day, sessionDate) {
    var out = { moved: [], landed: [], newlyHot: [], cooled: [], since: null, sessionDate: sessionDate || null };
    (rank.list || []).forEach(function (f) {
      if (f.day && f.day.x != null && f.day.x >= 2) out.moved.push({ ticker: f.ticker, pct: f.day.pct, x: f.day.x, date: f.day.date });
      var ch = charts && charts[f.ticker], pd = prevDate(ch);
      ((ch && ch.anchors) || []).forEach(function (a) {
        if (a.date && pd && a.date > pd && a.date <= lastDate(ch) && (a.kind === "filing" || a.kind === "earnings")) out.landed.push({ ticker: f.ticker, kind: a.kind, date: a.date, title: a.title || a.label || (a.kind === "earnings" ? "Earnings" : "Filing") });
      });
    });
    out.moved.sort(function (a, b) { return b.x - a.x; });
    if (prev && prev.day && prev.day !== day && prev.hot) {
      out.since = prev.day;
      (rank.list || []).forEach(function (f) {
        var was = prev.hot[f.ticker] && prev.hot[f.ticker].length >= 2;
        if (f.hot && !was) out.newlyHot.push({ ticker: f.ticker, signals: f.signals.map(function (s) { return s.text; }) });
        if (!f.hot && was) out.cooled.push({ ticker: f.ticker });
      });
    }
    return out;
  }
  function snapshot(rank, day) { var h = {}; (rank.list || []).forEach(function (f) { h[f.ticker] = f.signals.map(function (s) { return s.id; }); }); return { day: day, hot: h }; }
  /* the memory only rolls forward on a new day, so reloading the page the same day keeps comparing against the earlier day */
  function load(store) { try { return JSON.parse(store.getItem(KEY) || "null"); } catch (e) { return null; } }
  function save(store, snap, prev) { try { if (!prev || prev.day !== snap.day) store.setItem(KEY, JSON.stringify(snap)); } catch (e) { /* private mode: no memory, the snapshot lines still show */ } }
  var api = { KEY: KEY, compute: compute, snapshot: snapshot, load: load, save: save };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.Changes = api;
}(typeof window !== "undefined" ? window : globalThis));
