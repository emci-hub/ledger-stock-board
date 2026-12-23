/* IV first: the "options coupon" read for Today, Calendar and Stock, plus the side-by-side Contract Reference.
   Reads card.options_gauges (iv_rank, contract_ref, tfsa) from the Today snapshot. Plain words, descriptive only: no Up or Down lean, no buy or sell advice,
   Direction stays 50/50. Works in the browser (window.IvCoupon) and in Node (require). Every value is set with textContent. */
(function (root) {
  "use strict";

  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }
  function usd(v) { return v == null ? "n/a" : "$" + (v >= 100 ? v.toFixed(0) : v.toFixed(2)); }
  function sgn(v, d) { return v == null ? "n/a" : (v >= 0 ? "+" : "\u2212") + Math.abs(v).toFixed(d == null ? 1 : d) + "%"; }

  /* ---- the coupon read: one pure function so it is tested without a page ---- */
  function read(g) {
    var r = g && g.iv_rank;
    if (!r || g.error) return { kind: "none", cls: "none", pill: "No IV yet", sub: "Not enough stored option prices yet." };
    if (r.available && r.rank != null) {
      var warm = r.flag === "warming";
      return { kind: warm ? "warming" : "rank", cls: String(r.words).toLowerCase(), pill: r.words + " coupon", rank: r.rank, n: r.n_days, window: r.window_days, words: r.words,
               sub: "6m IV Rank " + Math.round(r.rank) + (warm ? " \u00B7 warming up: " + r.n_days + " of " + r.window_days + " days" : " \u00B7 past 6 months"), warming: warm, joined: r.joined || null };
    }
    var s = r.swings;
    if (s && s.available) return { kind: "swings", cls: "swings " + String(s.words).toLowerCase(), pill: s.words + "?", words: s.words, n: r.n_days,
                                   sub: "Options vs real swings (" + r.n_days + " of 60 days so far). " + s.text, fallback: true };
    return { kind: "none", cls: "none", pill: "No IV yet", sub: r.note || "Not enough stored option prices yet." };
  }

  /* where the marker sits on the Cheap / Fair / Expensive bar (0 to 100) */
  function markerPct(rd) { return rd && rd.rank != null ? Math.max(0, Math.min(100, rd.rank)) : null; }

  function pill(rd) { return el("span", "ivc-pill ivc-" + rd.cls, rd.pill); }

  function bar(rd, cheapBelow, expensiveAbove) {
    var m = markerPct(rd);
    if (m == null) return null;
    var b = el("div", "ivc-bar"); b.setAttribute("role", "img");
    b.setAttribute("aria-label", "6m IV Rank " + Math.round(rd.rank) + " on a scale where under " + cheapBelow + " is Cheap and over " + expensiveAbove + " is Expensive");
    b.style.setProperty("--cheap", cheapBelow + "%"); b.style.setProperty("--exp", expensiveAbove + "%");
    var i = el("i"); i.style.left = m + "%"; b.appendChild(i);
    return b;
  }

  /* Today card block: pill, bar, one plain line. The next-date chip is added by the page (it already knows the card's next event). */
  function todayBlock(g) {
    var rd = read(g), w = el("div", "ivc-block");
    var top = el("div", "ivc-top"); top.appendChild(el("span", "ivc-lbl", "Options price")); top.appendChild(pill(rd)); w.appendChild(top);
    var b = bar(rd, 30, 50); if (b) w.appendChild(b);
    w.appendChild(el("p", "ivc-sub", rd.sub));
    if (root.Receipts && root.Receipts.mark) root.Receipts.mark(top, "iv", { rank: rd.rank });          // tap the options-price read to see past results for this IV bucket
    return w;
  }

  /* ---- Contract Reference ---- */
  function legLines(leg) {
    if (!leg) return null;
    var gap = leg.spread_pct == null ? "gap n/a" : "gap " + leg.spread_pct.toFixed(0) + "%";
    var oi = leg.open_interest == null ? "open interest n/a" : "open interest " + leg.open_interest.toLocaleString("en-US");
    return {
      strike: usd(leg.strike),
      pay: usd(leg.ask) + (leg.mid != null ? " (mid " + usd(leg.mid) + ")" : ""),
      be: leg.breakeven_pct == null ? "n/a" : sgn(leg.breakeven_pct),
      priced: leg.priced_pct == null ? "n/a" : "\u00B1" + leg.priced_pct.toFixed(1) + "%",
      gap: gap, oi: oi, wide: leg.flags.indexOf("wide_gap") >= 0, thin: leg.flags.indexOf("thin_open_interest") >= 0, noOi: leg.flags.indexOf("no_open_interest") >= 0,
      noQuote: leg.flags.indexOf("no_quote") >= 0 || leg.flags.indexOf("missing_iv") >= 0
    };
  }

  function headline(cr) {
    if (!cr || !cr.available) return (cr && cr.note) || "No contract to show yet.";
    var when = cr.rule === "after_anchor" ? "a monthly expiry " + cr.days_after_anchor + " days after the " + cr.anchor + " date" : "the monthly expiry about " + cr.dte + " days out";
    return "Expires " + cr.expiry + " (" + when + "). Prices as of " + cr.asof + ", a mid-day reading.";
  }

  function legCard(kind, leg) {
    var L = legLines(leg), c = el("div", "ivc-leg ivc-" + kind);
    c.appendChild(el("h4", null, kind === "call" ? "CALL \u00B7 pays if it rises" : "PUT \u00B7 pays if it falls"));
    if (root.Receipts && root.Receipts.mark) root.Receipts.mark(c, "options", { type: kind === "call" ? "C" : "P" });   // tap a contract to see the live paper log for it
    if (!L) { c.appendChild(el("p", "ivc-note", "No usable contract at this strike.")); return c; }
    [["Strike", L.strike], ["You pay (ask)", L.pay], ["Break-even", L.be + " from today"], ["Market prices", L.priced + " by expiry"]].forEach(function (p) {
      c.appendChild(el("div", "ivc-k", p[0])); c.appendChild(el("div", "ivc-v", p[1]));
    });
    var chips = el("div", "ivc-chips");
    chips.appendChild(el("span", "ivc-chip" + (L.wide ? " warn" : ""), L.gap + (L.wide ? " \u2014 wide" : "")));
    chips.appendChild(el("span", "ivc-chip" + (L.thin || L.noOi ? " warn" : ""), L.oi + (L.thin ? " \u2014 thin" : "")));
    c.appendChild(chips);
    return c;
  }

  function mountContractRef(box, g) {
    box.textContent = "";
    var cr = g && g.contract_ref;
    if (!cr) { box.hidden = true; return; }
    box.hidden = false;
    box.appendChild(el("h2", "an-h", "Contract reference"));
    var chips = el("div", "as-chips"); chips.appendChild(el("span", "an-pill dir", "Direction: 50/50")); chips.appendChild(el("span", "an-pill", "Both sides, always")); box.appendChild(chips);
    box.appendChild(el("p", "et-note", headline(cr)));
    if (!cr.available) return;
    var which = "near", seg = el("div", "ivc-seg"), grid = el("div", "ivc-two");
    function draw() {
      grid.textContent = "";
      grid.appendChild(legCard("call", cr.call && cr.call[which])); grid.appendChild(legCard("put", cr.put && cr.put[which]));
      Array.prototype.forEach.call(seg.children, function (b) { b.setAttribute("aria-pressed", String(b.dataset.w === which)); });
    }
    [["near", "Near today\u2019s price"], ["further", "A bit further out"]].forEach(function (o) {
      var b = el("button", null, o[1]); b.type = "button"; b.dataset.w = o[0];
      b.addEventListener("click", function () { which = o[0]; draw(); }); seg.appendChild(b);
    });
    box.appendChild(seg); box.appendChild(grid); draw();
    box.appendChild(el("p", "ivc-limit", "Use a limit order near the Mid price. No market orders."));
    box.appendChild(el("p", "et-note", "Break-even is the move from today\u2019s price the stock must make by expiry just to get your money back. \u201CMarket prices\u201D is the move the options are pricing in (one standard deviation to expiry). The contract only pays if the stock beats it. For learning, not advice."));
    var tf = el("div", "ivc-chips");
    (g.tfsa || []).forEach(function (t) { tf.appendChild(el("span", "ivc-chip" + (/Not allowed/.test(t.tag) ? " warn" : ""), t.structure + ": " + t.tag)); });
    if (tf.firstChild) box.appendChild(tf);
  }

  var api = { read: read, markerPct: markerPct, legLines: legLines, headline: headline, pill: pill, bar: bar, todayBlock: todayBlock, mountContractRef: mountContractRef };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.IvCoupon = api;
})(typeof window !== "undefined" ? window : globalThis);
