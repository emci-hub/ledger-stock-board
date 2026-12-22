/* Options gauges, Stock page. Reads card.options_gauges (stored option chains and prices, $0). Plain words, descriptive only:
   no buy or sell advice, Direction stays 50/50. Works in the browser (window.OptionsGauges) and in Node (require). Everything is set with textContent. */
(function (root) {
  "use strict";

  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }
  function pm(v) { return "\u00B1" + v.toFixed(1) + "%"; }

  /* the plain sentences, pure so they can be tested without a page */
  function lines(g) {
    if (!g || g.error) return null;
    var L = { rank: null, rankNote: null, pct: null, bands: null, priced: null, events: [], eventNote: null, gap: null, gapWide: false, tfsa: [] };
    var r = g.iv_rank;
    if (r && r.available && r.rank != null) {
      L.rank = { words: r.words, text: "IV Rank " + r.rank.toFixed(0) + " (this year\u2019s range " + (r.low * 100).toFixed(0) + "%\u2013" + (r.high * 100).toFixed(0) + "% implied swings, now " + (r.iv * 100).toFixed(0) + "%)", n: r.n_days };
      L.pct = r.percentile != null ? "IV Percentile " + r.percentile.toFixed(0) + ": options were cheaper than today on " + r.percentile.toFixed(0) + "% of the past days. A different measure from Rank, so the two can disagree." : null;
      L.bands = r.bands + " \u00B7 " + r.n_days + " days of stored prices";
    } else if (r) {
      L.rankNote = r.note || "Not enough stored option prices yet for a past-year read.";
    }
    var m = g.moves;
    if (m && m.available) {
      if (m.implied_1d_pct != null) L.priced = "Options price an ordinary day at about " + pm(m.implied_1d_pct) + " (reading from " + m.implied_asof + ").";
      [["earnings", "Past earnings days"], ["cpi", "Past CPI days"], ["fomc", "Past FOMC days"]].forEach(function (k) {
        var s = m[k[0]];
        if (!s) return;
        if (s.too_few) L.events.push({ label: k[1], text: "too few cases (n = " + s.n + ")", small: false });
        else L.events.push({ label: k[1], text: "typically " + pm(s.typical_pct) + " \u00B7 n = " + s.n, small: !!s.small });
      });
      L.eventNote = "Typical = middle size of the close-to-close move since 2024. The priced move is the everyday yardstick; it has no extra bump for the event itself, so this is context, not a forecast.";
    }
    var sp = g.spread;
    if (sp && sp.available) {
      L.gapWide = !!sp.wide;
      L.gap = sp.wide ? sp.warning : "Buy/sell gap is about " + sp.spread_pct.toFixed(0) + "% of the option\u2019s price, which is not wide.";
    }
    (g.tfsa || []).forEach(function (t) { L.tfsa.push(t.structure + ": " + t.tag); });
    return L;
  }

  function mount(box, g) {
    box.textContent = "";
    var L = lines(g);
    if (!L) { box.hidden = true; return; }
    box.hidden = false;
    box.appendChild(el("h2", "an-h", "Options gauges"));
    var chips = el("div", "as-chips"); chips.appendChild(el("span", "an-pill dir", "Direction: 50/50")); chips.appendChild(el("span", "an-pill", "History, not advice")); box.appendChild(chips);

    box.appendChild(el("h3", "et-h", "Options price vs past year"));
    if (L.rank) {
      var p = el("div"); p.appendChild(el("span", "et-big og-" + L.rank.words.toLowerCase(), L.rank.words + " ")); p.appendChild(el("span", "et-note", L.rank.text)); box.appendChild(p);
      if (L.pct) box.appendChild(el("p", "et-note", L.pct));
      box.appendChild(el("p", "et-note", L.bands));
    } else box.appendChild(el("p", "et-note", L.rankNote || "Not enough stored option prices yet."));

    box.appendChild(el("h3", "et-h", "Priced move vs past event moves"));
    if (L.priced) box.appendChild(el("p", "et-note", L.priced));
    else box.appendChild(el("p", "et-note", "No option prices stored for this stock yet, so there is no priced move to compare."));
    L.events.forEach(function (e) {
      var row = el("p", "et-note", e.label + ": " + e.text); if (e.small) row.appendChild(el("span", "et-small", " SMALL SAMPLE")); box.appendChild(row);
    });
    if (L.eventNote) box.appendChild(el("p", "et-note", L.eventNote));

    box.appendChild(el("h3", "et-h", "Buy/sell gap"));
    box.appendChild(el("p", L.gapWide ? "et-note og-warn" : "et-note", L.gap || "No option prices stored for this stock yet."));

    box.appendChild(el("h3", "et-h", "Which option plays fit a TFSA"));
    var ul = el("ul", "og-list"); L.tfsa.forEach(function (t) { ul.appendChild(el("li", null, t)); }); box.appendChild(ul);
    box.appendChild(el("p", "et-note", "Plain labels for learning. Check your own broker\u2019s rules before trading anything."));
  }

  var api = { lines: lines, mount: mount };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.OptionsGauges = api;
}(typeof window !== "undefined" ? window : globalThis));
