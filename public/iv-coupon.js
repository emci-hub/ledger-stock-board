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

  /* ---- Contract Reference ----
     Dollars first: total cost (ask x 100), most you can lose, break-even stock price in dollars, then percent. Pure functions so they are tested without a page. */
  function money(v) { return v == null ? "n/a" : "$" + Math.round(Math.abs(v)).toLocaleString("en-US"); }
  function signedMoney(v) { return v == null ? "n/a" : Math.abs(v) < 0.5 ? "$0" : (v < 0 ? "\u2212" : "+") + money(v); }
  function px(v) { return v == null ? "n/a" : "$" + v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }); }
  function pxShort(v) { return v == null ? "n/a" : "$" + (v >= 100 ? Math.round(v).toLocaleString("en-US") : v.toFixed(2)); }
  function monthDay(iso) {
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || "")); if (!m) return String(iso || "");
    return ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][+m[2] - 1] + " " + (+m[3]);
  }
  /* what one contract is worth if held to expiry with the stock at S (intrinsic value only, no time value) */
  function worthAt(type, strike, S) { return Math.round((type === "C" ? Math.max(0, S - strike) : Math.max(0, strike - S)) * 10000) / 100; }

  function legFacts(leg, type, cr, ticker) {
    if (!leg) return null;
    var cost = leg.ask == null ? null : Math.round(leg.ask * 100 * 100) / 100;
    var be = leg.ask == null ? null : (type === "C" ? leg.strike + leg.ask : leg.strike - leg.ask);
    var rows = [];
    if (cost != null && be != null) {
      var rg = cr && cr.range, pts = [];
      if (rg) pts.push([rg.lo, "low end of the range"]);
      pts.push([leg.strike, "target price"], [be, "break-even"]);
      if (rg) pts.push([rg.hi, "high end of the range"]);
      pts.sort(function (x, y) { return x[0] - y[0]; });
      pts.forEach(function (p) { var w = worthAt(type, leg.strike, p[0]); rows.push({ price: p[0], why: p[1], worth: w, pl: Math.round((w - cost) * 100) / 100 }); });
    }
    var t = ticker || "the stock", on = cr && cr.expiry ? monthDay(cr.expiry) : "expiry";
    return {
      cost: cost, askShare: leg.ask, mid: leg.mid, strike: leg.strike, beDollar: be, bePct: leg.breakeven_pct, rows: rows,
      maxLoss: cost, maxLossText: cost == null ? null : money(cost) + " \u2014 worth $0 if " + t + " ends at or " + (type === "C" ? "below " : "above ") + pxShort(leg.strike) + " on " + on,
      gap: leg.spread_pct == null ? "Trading fee gap: n/a" : "Trading fee gap: " + leg.spread_pct.toFixed(0) + "%",
      open: leg.open_interest == null ? "Open contracts: n/a" : "Open contracts: " + leg.open_interest.toLocaleString("en-US"),
      pricedPct: leg.priced_pct, wide: leg.flags.indexOf("wide_gap") >= 0, thin: leg.flags.indexOf("thin_open_interest") >= 0, noOi: leg.flags.indexOf("no_open_interest") >= 0,
      noQuote: leg.flags.indexOf("no_quote") >= 0 || leg.flags.indexOf("missing_iv") >= 0
    };
  }

  /* the one-line expected range, in dollars first */
  function rangeLine(cr) {
    var r = cr && cr.range; if (!r) return null;
    return "Expected price range to " + monthDay(cr.expiry) + ": " + pxShort(r.lo) + " to " + pxShort(r.hi) + " (\u00B1" + r.pct.toFixed(1) + "%). The stock ends inside it " + r.odds_word + " times.";
  }
  /* both prices, so the math never looks wrong */
  function priceLine(cr, close) {
    var s = "Reference price " + px(cr.spot) + " (option chain read mid-day " + monthDay(cr.asof) + ")";
    if (close && close.close != null) s += " \u00B7 Last close " + px(close.close) + " (" + monthDay(close.date) + ")";
    else s += " \u00B7 Last close: unknown";
    return s;
  }
  function earningsWarning(cr, ticker) {
    var e = cr && cr.earnings; if (!e) return null;
    if (!e.known) return { cls: "warn", text: "Earnings date unknown for " + (ticker || "this stock") + ", so we can\u2019t say if this contract covers an earnings day." };
    if (e.expires_before) return { cls: "warn", text: "Expires before estimated earnings (" + monthDay(e.date) + ") \u2014 no earnings-day cover." };
    return { cls: "", text: "Covers the estimated earnings date (" + monthDay(e.date) + "). Option prices often fall right after earnings even if the stock moves (IV crush)." };
  }
  var COACH = "Time works against a bought option: it loses value every day. Direction is 50/50, so both a Call and a Put are shown. Learning only, never advice.";

  function headline(cr) {
    if (!cr || !cr.available) return (cr && cr.note) || "No contract to show yet.";
    var when = cr.rule === "after_anchor" ? "a monthly expiry " + cr.days_after_anchor + " days after the " + cr.anchor + " date" : "the monthly expiry about " + cr.dte + " days out";
    return "Expires " + cr.expiry + " (" + when + "). Prices as of " + cr.asof + ", a mid-day reading.";
  }

  function legCard(kind, leg, cr, ticker) {
    var F = legFacts(leg, kind === "call" ? "C" : "P", cr, ticker), c = el("div", "ivc-leg ivc-" + kind);
    c.appendChild(el("h4", null, kind === "call" ? "CALL \u00B7 pays if it rises" : "PUT \u00B7 pays if it falls"));
    if (root.Receipts && root.Receipts.mark) root.Receipts.mark(c, "options", { type: kind === "call" ? "C" : "P" });   // tap a contract to see the live paper log for it
    if (!F) { c.appendChild(el("p", "ivc-note", "No usable contract at this strike.")); return c; }
    function kv(k, v, sub) { c.appendChild(el("div", "ivc-k", k)); c.appendChild(el("div", "ivc-v", v)); if (sub) c.appendChild(el("div", "ivc-s", sub)); }
    kv("Total cost (1 contract)", money(F.cost), F.askShare == null ? null : "(" + px(F.askShare) + " \u00D7 100 shares" + (F.mid != null ? " \u00B7 mid ~" + px(F.mid) : "") + ")");
    kv("Most you can lose", F.maxLoss == null ? "n/a" : money(F.maxLoss), F.maxLoss == null ? null : F.maxLossText.replace(/^\$[\d,]+ \u2014 /, ""));
    kv("Break-even stock price", px(F.beDollar), F.bePct == null ? null : sgn(F.bePct) + " from " + px(cr.spot) + " reference price");
    kv("Target price (strike)", pxShort(F.strike));
    if (F.rows.length) {
      var t = el("table", "ivc-tbl"), cap = el("caption", null, "If held to expiry (" + monthDay(cr.expiry) + ")"); t.appendChild(cap);
      var h = el("tr"); ["Stock at", "Contract worth", "Your profit / loss"].forEach(function (x) { h.appendChild(el("th", null, x)); }); t.appendChild(h);
      F.rows.forEach(function (r) {
        var tr = el("tr"); var th = el("td", null, px(r.price)); th.title = r.why; tr.appendChild(th);
        tr.appendChild(el("td", null, money(r.worth))); tr.appendChild(el("td", r.pl >= 0 ? "ivc-gain" : "ivc-loss", signedMoney(r.pl))); t.appendChild(tr);
      });
      c.appendChild(t);
    }
    var chips = el("div", "ivc-chips");
    chips.appendChild(el("span", "ivc-chip" + (F.wide ? " warn" : ""), F.gap + (F.wide ? " \u2014 wide" : "")));
    chips.appendChild(el("span", "ivc-chip" + (F.thin || F.noOi ? " warn" : ""), F.open + (F.thin ? " \u2014 thin" : "")));
    c.appendChild(chips);
    return c;
  }

  function mountContractRef(box, g, opts) {
    box.textContent = "";
    opts = opts || {};
    var cr = g && g.contract_ref;
    if (!cr) { box.hidden = true; return; }
    box.hidden = false;
    box.appendChild(el("h2", "an-h", "Contract reference"));
    var chips = el("div", "as-chips"); chips.appendChild(el("span", "an-pill dir", "Direction: 50/50")); chips.appendChild(el("span", "an-pill", "Both sides, always")); box.appendChild(chips);
    if (!cr.available) { box.appendChild(el("p", "et-note", headline(cr))); return; }
    box.appendChild(el("p", "ivc-coach", COACH));
    box.appendChild(el("p", "et-note", headline(cr)));
    var ew = earningsWarning(cr, opts.ticker); if (ew) box.appendChild(el("p", "ivc-earn" + (ew.cls ? " " + ew.cls : ""), ew.text));
    box.appendChild(el("p", "ivc-price", priceLine(cr, opts.close)));
    var rl = rangeLine(cr); if (rl) box.appendChild(el("p", "ivc-range", rl));
    var which = "near", seg = el("div", "ivc-seg"), grid = el("div", "ivc-two");
    function draw() {
      grid.textContent = "";
      grid.appendChild(legCard("call", cr.call && cr.call[which], cr, opts.ticker)); grid.appendChild(legCard("put", cr.put && cr.put[which], cr, opts.ticker));
      Array.prototype.forEach.call(seg.children, function (b) { b.setAttribute("aria-pressed", String(b.dataset.w === which)); });
    }
    [["near", "Near today\u2019s price"], ["further", "A bit further out"]].forEach(function (o) {
      var b = el("button", null, o[1]); b.type = "button"; b.dataset.w = o[0];
      b.addEventListener("click", function () { which = o[0]; draw(); }); seg.appendChild(b);
    });
    box.appendChild(seg); box.appendChild(grid); draw();
    box.appendChild(el("p", "ivc-limit", "Use a limit order near the Mid price. No market orders."));
    var det = el("details", "ivc-details"); det.appendChild(el("summary", null, "Details"));
    det.appendChild(el("p", "et-note", "Break-even is the stock price at expiry where you just get your money back. The expected range is what the options market prices in (one standard deviation, the stock ends inside it about 2 in 3 times); the contract only pays if the stock goes beyond break-even. Call and Put each have their own priced move: Call \u00B1" + (cr.call && cr.call.near && cr.call.near.priced_pct != null ? cr.call.near.priced_pct.toFixed(1) : "n/a") + "%, Put \u00B1" + (cr.put && cr.put.near && cr.put.near.priced_pct != null ? cr.put.near.priced_pct.toFixed(1) : "n/a") + "% (near the price), and the shared range above is their average. The table shows value at expiry only, ignoring time value before then. For learning, not advice."));
    box.appendChild(det);
    var tf = el("div", "ivc-chips");
    (g.tfsa || []).forEach(function (t) { tf.appendChild(el("span", "ivc-chip" + (/Not allowed/.test(t.tag) ? " warn" : ""), t.structure + ": " + t.tag)); });
    if (tf.firstChild) box.appendChild(tf);
  }

  var api = { read: read, markerPct: markerPct, legFacts: legFacts, rangeLine: rangeLine, priceLine: priceLine, earningsWarning: earningsWarning, worthAt: worthAt, headline: headline, pill: pill, bar: bar, todayBlock: todayBlock, mountContractRef: mountContractRef };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.IvCoupon = api;
})(typeof window !== "undefined" ? window : globalThis);
