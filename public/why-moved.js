/* "Why it moved" and the plain guardrails for Today. Display only; every number comes from the stored closes in the snapshot,
   every headline from the snapshot's own list. No model, no AI, no new data path.
   Wording rule: we say "same day as" or "no company news in our data", never "because". Direction is never stated.
   Works in the browser (window.WhyMoved) and in Node (require). The caller passes the helpers it already has:
   deps = { AS: AiStack, Hot: Hot, kindOf: Anchors.kindOf, daysBetween: (a, b) => whole days from date a to date b }. */
(function (root) {
  "use strict";

  var RULES = {
    newsBefore: 3,     // a headline counts as "near the move" from 3 calendar days before the move date ...
    newsAfter: 1,      // ... to 1 day after it (a late close can lag the date by a day)
    groupMin: 4,       // a group median needs at least this many other names with a move
    flatGroup: 0.5,    // a group median under 0.5% in size counts as "flat"
    smallMove: 0.5,    // a stock move under 0.5% is a quiet day
    weekDays: 7,       // the Week Ahead strip looks 0 to 7 calendar days out
    earnWithin: 7,     // earnings-week note: earnings 0 to 7 calendar days away
    wildX: 1.5,        // last 10 sessions moved at least 1.5x as much as the 60 before them
    wildRecent: 10,
    wildPrior: 60,
    leadGap: 0.3       // pack summary: groups within 0.3 points of each other "moved together"
  };

  function median(a) {
    var v = a.filter(function (x) { return x != null && isFinite(x); }).sort(function (x, y) { return x - y; });
    if (!v.length) return null;
    var m = v.length >> 1;
    return v.length % 2 ? v[m] : (v[m - 1] + v[m]) / 2;
  }

  function create(deps) {
    var AS = deps.AS, Hot = deps.Hot;

    /* median day move (percent) of a group's other members at the last close */
    function groupMove(ticker, charts) {
      var cat = AS.catOf(ticker);
      if (!cat) return null;
      var mv = [];
      AS.members(cat.id).forEach(function (t) {
        if (t === ticker) return;
        var dm = Hot.dayMove(charts && charts[t]);
        if (dm) mv.push(dm.pct);
      });
      if (mv.length < RULES.groupMin) return null;
      return { cat: cat, median: median(mv), n: mv.length };
    }

    /* The one plain line under a card's move. Returns { kind: "news" | "event" | "group" | "own" | "quiet" | "none", text }. */
    function why(card, ch, ctx) {
      var dm = Hot.dayMove(ch);
      if (!dm) return { kind: "none", text: "No price move available yet." };
      var t = card.ticker, mvTxt = AS.signed(dm.pct);
      var h = ctx.headlines && ctx.headlines[t] && ctx.headlines[t][0];
      if (h && h.date && h.title) {
        var d = deps.daysBetween(String(h.date).slice(0, 10), dm.date);   // days from headline to move date
        if (d != null && d >= -RULES.newsAfter && d <= RULES.newsBefore) {
          return { kind: "news", date: String(h.date).slice(0, 10), text: h.title + (h.source ? " (" + h.source + ")" : "") };
        }
      }
      var ev = (card.events || []).filter(function (e) {
        if (e.kind === "linked" || !e.lands || String(e.lands).length < 10) return false;
        var d2 = deps.daysBetween(String(e.lands).slice(0, 10), dm.date);
        return d2 != null && d2 >= -1 && d2 <= 1;
      })[0];
      if (ev) return { kind: "event", date: String(ev.lands).slice(0, 10), text: ev.label };
      if (Math.abs(dm.pct) < RULES.smallMove) return { kind: "quiet", text: "No company news in our data, and a small move (" + mvTxt + ")." };
      var g = groupMove(t, ctx.charts);
      if (!g) return { kind: "own", text: "No company news in our data." };
      var same = g.median * dm.pct > 0 && Math.abs(g.median) >= RULES.flatGroup;
      if (same) return { kind: "group", text: "No company news in our data. Moving with " + g.cat.name + " (group median " + AS.signed(g.median) + ", this stock " + mvTxt + ")." };
      if (Math.abs(g.median) < RULES.flatGroup) return { kind: "own", text: "No company news in our data, and its group is flat (median " + AS.signed(g.median) + "): a move of its own." };
      return { kind: "own", text: "No company news in our data, and it went the other way from " + g.cat.name + " (group median " + AS.signed(g.median) + ")." };
    }

    /* Earnings within a week: a plain fact about option prices, nothing about direction. */
    function earningsNote(card, today) {
      var best = null;
      (card.events || []).forEach(function (e) {
        if (e.kind === "linked" || !e.lands || String(e.lands).length < 10 || e.precision === "window") return;
        if (deps.kindOf(e.label) !== "earnings") return;
        var d = deps.daysBetween(today, String(e.lands).slice(0, 10));
        if (d != null && d >= 0 && d <= RULES.earnWithin && (best == null || d < best)) best = d;
      });
      if (best == null) return null;
      return { days: best, head: best === 0 ? "Earnings today." : best === 1 ? "Earnings tomorrow." : "Earnings in " + best + " days." };
    }

    /* "Unusually wild swings lately": the last 10 daily moves against the 60 before them, same stock. */
    function wildNote(ch) {
      if (!ch || !ch.close || ch.close.length < RULES.wildRecent + RULES.wildPrior + 2) return null;
      var c = ch.close, r = [];
      for (var i = 1; i < c.length; i++) r.push(c[i] != null && c[i - 1] ? c[i] / c[i - 1] - 1 : null);
      var recent = sd(r.slice(r.length - RULES.wildRecent)), prior = sd(r.slice(r.length - RULES.wildRecent - RULES.wildPrior, r.length - RULES.wildRecent));
      if (recent == null || prior == null || prior === 0) return null;
      var x = recent / prior;
      return x >= RULES.wildX ? { x: x, text: "Unusually wild swings lately: its last " + RULES.wildRecent + " days moved about " + x.toFixed(1) + "\u00D7 as much as the " + RULES.wildPrior + " before. That says how big, not which way." } : null;
    }
    function sd(a) {
      var v = a.filter(function (x) { return x != null && isFinite(x); });
      if (v.length < Math.max(6, a.length - 3)) return null;
      var m = v.reduce(function (s, x) { return s + x; }, 0) / v.length;
      return Math.sqrt(v.reduce(function (s, x) { return s + (x - m) * (x - m); }, 0) / (v.length - 1));
    }

    /* One line for the top of Today: "31 of 39 up at the last close (Dec 18). Chips led (+2.1%), Power lagged (\u22120.4%)." */
    function pack(cards, charts, dateWord) {
      var rows = {}, have = [];
      (cards || []).forEach(function (c) {
        var dm = Hot.dayMove(charts && charts[c.ticker]);
        if (dm) { rows[c.ticker] = dm; have.push(c.ticker); }
      });
      if (!have.length) return null;
      var up = have.filter(function (t) { return rows[t].pct > 0; }).length;
      var date = rows[have[0]].date;
      var groups = [];
      AS.CATS.forEach(function (cat) {
        var mv = have.filter(function (t) { var k = AS.catOf(t); return k && k.id === cat.id; }).map(function (t) { return rows[t].pct; });
        if (mv.length >= 2) groups.push({ cat: cat, med: median(mv) });
      });
      groups.sort(function (a, b) { return b.med - a.med; });
      var text = up + " of " + have.length + " up at the last close" + (dateWord ? " (" + dateWord(date) + ")" : "") + ".";
      if (groups.length >= 2) {
        var top = groups[0], low = groups[groups.length - 1];
        text += top.med - low.med < RULES.leadGap
          ? " The five groups moved together."
          : " " + top.cat.short + " led (" + AS.signed(top.med) + "), " + low.cat.short + " lagged (" + AS.signed(low.med) + ").";
      }
      return { text: text, up: up, n: have.length, date: date };
    }

    /* "Your starred stocks this week": every dated, non-linked event 0 to 7 days away for the starred names, soonest first,
       plus the starred names with nothing dated (they still show today's move). */
    function weekAhead(cards, starred, today, charts) {
      var by = {};
      (cards || []).forEach(function (c) { by[c.ticker] = c; });
      var items = [], quiet = [];
      (starred || []).forEach(function (t) {
        var c = by[t];
        if (!c) return;
        var mine = [];
        (c.events || []).forEach(function (e) {
          if (e.kind === "linked" || !e.lands || String(e.lands).length < 10 || e.precision === "window") return;
          var d = deps.daysBetween(today, String(e.lands).slice(0, 10));
          if (d != null && d >= 0 && d <= RULES.weekDays) mine.push({ ticker: t, date: String(e.lands).slice(0, 10), label: e.label, days: d, kind: deps.kindOf(e.label) });
        });
        if (mine.length) items = items.concat(mine); else {
          var dm = Hot.dayMove(charts && charts[t]);
          quiet.push({ ticker: t, pct: dm ? dm.pct : null });
        }
      });
      items.sort(function (a, b) { return a.days - b.days || (a.ticker < b.ticker ? -1 : 1); });
      return { items: items, quiet: quiet, n: (starred || []).filter(function (t) { return by[t]; }).length };
    }

    return { why: why, groupMove: groupMove, earningsNote: earningsNote, wildNote: wildNote, pack: pack, weekAhead: weekAhead };
  }

  var api = { RULES: RULES, median: median, create: create };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.WhyMoved = api;
}(typeof window !== "undefined" ? window : globalThis));
