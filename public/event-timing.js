/* Event Timing (2024 to now), Stock page. Reads doc.today.timing (stock moves only), computed from stored closes and earnings dates.
   Plain history, never a forecast: no options prices (they wait for the 2027 chains), no direction (50/50), no buy or sell day. Every figure carries its n.
   Works in the browser (window.EventTiming) and in Node (require). Everything is set with textContent. */
(function (root) {
  "use strict";

  var OFFSETS = ["14", "10", "5", "1"];
  function x1(v) { return v.toFixed(1) + "\u00D7"; }
  function sign(v) { return (v >= 0 ? "+" : "\u2212") + Math.abs(v).toFixed(1) + "%"; }
  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }
  function nTxt(s) { return "Based on " + s.n + " past times"; }
  function small(s) { return s && s.small ? " (small sample)" : ""; }

  /* the plain sentences, pure so they can be tested without a page */
  function lines(card, pool, nNames) {
    if (!card) return null;
    var L = { runup: [], runupSum: null, anchor: null, last4: [], after: null, afterBig: null, tie: null, pool: null };
    var have = [], lo = 9, hi = 0, nmax = 0;
    OFFSETS.forEach(function (k) {
      var s = card.runup && card.runup[k];
      if (s && !s.too_few) { L.runup.push({ k: k, x: s.x, n: s.n }); lo = Math.min(lo, s.x); hi = Math.max(hi, s.x); nmax = Math.max(nmax, s.n); have.push(s); }
    });
    if (have.length) {
      var avg = have.reduce(function (a, s) { return a + s.x; }, 0) / have.length;
      var word = avg < 0.9 ? "Usually a calm run-up" : avg > 1.15 ? "Usually a choppy run-up" : "A run-up about like a normal week";
      L.runupSum = word + ": swings ran " + lo.toFixed(1) + "\u2013" + hi.toFixed(1) + "\u00D7 a normal day. Based on " + nmax + " past reports" + (have[0].small ? " (small sample)" : "");
    }
    var a = card.anchor;
    if (a && !a.too_few && a.x != null) {
      var pct = card.normal_day_pct != null ? " (\u2248 \u00B1" + (a.x * card.normal_day_pct).toFixed(1) + "% vs \u00B1" + card.normal_day_pct.toFixed(1) + "%)" : "";
      L.anchor = { big: x1(a.x), text: "a normal day" + pct + " \u00B7 " + nTxt(a), small: !!a.small };
      L.tie = card.normal_day_pct != null ? "The Share Size Calculator sizes shares for a normal swing (about \u00B1" + card.normal_day_pct.toFixed(1) + "% a day here). A typical earnings day moves about " + x1(a.x) + " that, so the same share count puts about " + x1(a.x) + " the dollars at stake overnight, and a stop does not protect against a gap." : null;
    } else if (a) {
      L.anchor = { big: null, text: "Too few past times (" + a.n + ") to show a typical earnings-day move.", small: false };
    }
    ((a && a.last4) || []).forEach(function (m) { L.last4.push({ date: m.date, move: m.move_pct, x: m.x }); });
    function week(s, label) {
      if (!s) return null;
      if (s.too_few) return label + ": too few past times to judge (only " + s.n + ")";
      var w = s.x < 0.9 ? "cooled down" : s.x > 1.15 ? "stayed choppy" : "about usual";
      return label + ": " + w + " (" + x1(s.x) + " a normal day, " + Math.round(s.share_above_1 * s.n) + " of " + s.n + " stayed above normal; " + nTxt(s) + ")" + small(s);
    }
    L.after = week(card.after_earnings, "After earnings");
    L.afterBig = week(card.after_big, "After a big-news day");
    if (pool && pool.anchor && !pool.anchor.too_few) {
      var pw = pool.after_earnings && !pool.after_earnings.too_few ? "; the week after runs " + x1(pool.after_earnings.x) + " a normal day" : "";
      L.pool = "All " + (nNames || 39) + " stocks together: earnings day " + x1(pool.anchor.x) + " a normal day (" + nTxt(pool.anchor) + ")" + pw + ".";
    }
    return L;
  }

  function mount(box, card, pool, meta) {
    box.textContent = "";
    var L = lines(card, pool, meta && meta.n_names);
    if (!L) { box.hidden = true; return; }
    box.hidden = false;
    box.appendChild(el("h2", "an-h", "Event Timing (2024\u2013present)"));
    box.appendChild(el("p", "et-sub", "Stock moves (2024\u2013present) \u2014 options pricing waits for 2027 chains"));
    var chips = el("div", "as-chips"); chips.appendChild(el("span", "an-pill dir", "Direction: 50/50")); chips.appendChild(el("span", "an-pill", "History, not a forecast")); box.appendChild(chips);

    box.appendChild(el("h3", "et-h", "1. Run-up into earnings"));
    box.appendChild(el("p", "et-note", "Typical daily swing in the sessions before the report, against a normal day (1\u00D7 = normal)."));
    L.runup.forEach(function (r) {
      var row = el("div", "et-row"); row.appendChild(el("span", null, "\u2212" + r.k));
      var bar = el("span", "et-bar"), f = el("i"); f.style.width = Math.min(100, r.x * 50) + "%"; bar.appendChild(f); var m = el("b"); m.style.left = "50%"; bar.appendChild(m);
      row.appendChild(bar); row.appendChild(el("span", null, x1(r.x))); box.appendChild(row);
    });
    box.appendChild(el("p", "et-note", L.runupSum || "Too few cases to show a run-up."));

    box.appendChild(el("h3", "et-h", "2. On earnings day"));
    if (L.anchor) {
      var p = el("div");
      if (L.anchor.big) p.appendChild(el("span", "et-big", L.anchor.big + " "));
      p.appendChild(el("span", "et-note", L.anchor.text));
      if (L.anchor.small) p.appendChild(el("span", "et-small", "(small sample)"));
      box.appendChild(p);
    }
    if (L.last4.length) {
      var q = el("div", "et-q");
      L.last4.forEach(function (m) { var d = el("div", m.move >= 0 ? "up" : "dn", sign(m.move)); d.appendChild(el("small", null, m.date.slice(5) + " \u00B7 " + x1(m.x))); q.appendChild(d); });
      box.appendChild(q);
      box.appendChild(el("p", "et-note", "Last " + L.last4.length + " earnings moves, close to close. Past moves, not a call on direction."));
    }

    box.appendChild(el("h3", "et-h", "3. The week after (next 5 sessions)"));
    if (L.after) box.appendChild(el("p", "et-note", L.after));
    if (L.afterBig) box.appendChild(el("p", "et-note", L.afterBig));
    if (L.pool) box.appendChild(el("p", "et-note", L.pool));
    if (L.tie) box.appendChild(el("p", "et-tie", L.tie));
    box.appendChild(el("p", "et-note", "A normal day = this stock\u2019s average daily move outside earnings weeks. A big-news day = a move of at least 2\u00D7 its recent normal swing, outside earnings weeks. From stored daily closes, " + ((meta && meta.from) || "2024-01-01") + " to now. No buy or sell day is suggested."));
  }

  var api = { lines: lines, mount: mount };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.EventTiming = api;
}(typeof window !== "undefined" ? window : globalThis));
