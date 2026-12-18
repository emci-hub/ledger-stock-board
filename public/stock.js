/**
 * Face card renderer (Stock Desk chunk 1c). Prints what /api/card returns, in the
 * spec §10 order. It never computes a grade or an odd; text is set with
 * textContent only (record text is never treated as HTML).
 */
(function () {
  "use strict";
  var root = document.getElementById("card");

  function el(tag, attrs, kids) {
    var n = document.createElement(tag);
    if (attrs) for (var k in attrs) {
      if (k === "text") n.textContent = attrs[k];
      else if (k === "cls") n.className = attrs[k];
      else n.setAttribute(k, attrs[k]);
    }
    (kids || []).forEach(function (c) { if (c) n.appendChild(typeof c === "string" ? document.createTextNode(c) : c); });
    return n;
  }
  /* plain-English ⓘ next to a section title (public/glossary.js); the canonical title text is unchanged */
  var GLOSS = { "Modifiers": "modifiers", "Chart": "scenarios", "Reversion": "reversion", "Play boxes": "playBoxes" };
  function glossTip(key) {
    var G = window.GLOSSARY;
    if (!G || !G.tipFor || !G.tipFor(key)) return null;
    var wrap = document.createElement("span");
    wrap.innerHTML = G.tipFor(key); // built by the glossary from its own fixed words, never from record text
    return wrap.firstChild;
  }
  function section(title, kids, cls) {
    var h = title ? el("h2", null, [title, GLOSS[title] ? glossTip(GLOSS[title]) : null]) : null;
    return el("section", { cls: cls || "" }, [h].concat(kids));
  }
  function val(x, fmt) { return x === null || x === undefined ? "unknown" : fmt ? fmt(x) : String(x); }
  function pct(x) { return val(x, function (v) { return (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v) + "%"; }); }
  function money(x) { return val(x, function (v) { return "$" + v; }); }
  function tag(basis) {
    if (!basis) return null;
    var cls = /UNVERIFIED/.test(basis) ? "UNV" : basis;
    return el("span", { cls: "tag " + cls, text: basis });
  }
  function when(iso) { return iso ? new Date(iso).toLocaleString("en-US", { timeZone: "America/New_York", dateStyle: "medium", timeStyle: "short" }) + " ET" : "unknown"; }
  function shortDate(ymd) {
    if (!ymd) return "undated";
    return new Date(ymd + "T12:00:00Z").toLocaleDateString("en-US", { timeZone: "UTC", month: "short", day: "numeric" });
  }
  function flags(list) { return (list || []).map(function (f) { return el("div", { cls: "flag", text: f }); }); }

  function header(c) {
    var h = c.header;
    var gate = h.nextGate
      ? "Next gate: " + shortDate(h.nextGate.date) + " — " + h.nextGate.name + " (" + h.nextGate.daysLeft + " days)" + (h.nextGate.confirmed ? "" : " · unconfirmed")
      : "Next gate: none dated";
    var left = el("div", null, [
      el("h1", { text: "#" + val(h.boardRank) + " · " + h.ticker + " — " + val(h.company) }),
      el("p", { cls: "story", text: val(h.story) }),
      el("div", null, [el("span", { cls: "chip", text: h.state }), h.tier ? el("span", { cls: "chip", text: "Tier " + h.tier }) : null]),
      el("p", { cls: "gate" }, [gate, glossTip("nextGate")]),
    ]);
    if (c.found) return section(null, [el("div", { cls: "fc-head" }, [left])]);
    var t = c.total;
    var right = el("div", { cls: "rank" }, [
      el("div", { cls: "muted", text: "TOTAL RANK" }),
      el("div", { cls: "letter", text: t.letter }),
      el("div", { cls: "parts" }, ["Case " + val(t.casePct) + " · Price " + pct(t.pricePct) + " vs pre-story", glossTip("caseScore")]),
      t.notch ? el("div", { cls: "flag", text: (t.notch.delta > 0 ? "+1: " : "−1: ") + t.notch.reason.replace(/^[+−-]1:\s*/, "") }) : null,
    ].concat(flags(t.flags)));
    return section(null, [el("div", { cls: "fc-head" }, [left, right])]);
  }

  function modifiers(c) {
    var items = c.modifiers.map(function (m) {
      var li = el("li", null, [el("strong", { text: m.sign + " " + m.name }), m.event ? " — event " : null, tag(m.event && m.event.basis), m.event ? " " + m.event.text : null]);
      if (m.effect) li.appendChild(el("div", null, ["effect ", tag(m.effect.basis), " if it holds → " + m.effect.ifHolds + (m.effect.chance ? "; holds " + m.effect.chance : "")]));
      return li;
    });
    return section("Modifiers", [items.length ? el("ul", null, items) : el("p", { cls: "muted", text: "none recorded" })]);
  }

  function chart(c) {
    var ch = c.chart;
    var svg = window.drawFaceCardChart ? window.drawFaceCardChart(c) : null;
    var src = c.history && c.history.source
      ? "History: " + c.history.sourceLabel + ", " + c.history.closes.length + " daily closes."
      : "History: recorded points only (no pushed closes yet).";
    return section("Chart", [
      svg || el("p", { cls: "muted", text: "Not enough numbers to draw yet." }),
      el("p", { cls: "muted", text: src + " Scenario chances are the record's stated odds (judgment)." }),
      el("ul", null, ch.branches.map(function (b) {
        return el("li", { text: b.name + ": " + b.priceBand + " · " + b.chance + (b.leg ? " (leg " + b.leg + " on the climb)" : "") });
      })),
    ]);
  }

  function reversion(c) {
    if (!c.reversion) return null;
    return section("Reversion", [el("p", { text: "Snapback gap " + pct(c.reversion.snapbackGapPct) + " to the anchor" + (c.reversion.fullPath ? " · full reversion " + c.reversion.fullPath : "") })]);
  }

  function prosCons(c) {
    return section("Pros / cons", [
      el("h2", { text: "Pros" }),
      el("ul", null, c.pros.map(function (p) { return el("li", null, [p.text + (p.chance ? " — " + p.chance : ""), tag(p.basis)]); })),
      el("h2", { text: "Cons" }),
      el("ul", null, c.cons.map(function (x) { return el("li", { text: x.text + " — chance " + x.chance + " · if it hits: " + (x.thesisWord ? x.thesisWord + ", " : "") + "price " + x.dip }); })),
    ]);
  }

  function timing(c) {
    if (!c.timing) return section("Timing", [el("p", { cls: "muted", text: "unknown" })]);
    return section("Timing", [
      el("p", { text: "Shares: " + val(c.timing.shares) }),
      el("p", { text: "Options: weighted before its gate or not at all — " + val(c.timing.options) }),
    ]);
  }

  function box(title, grade, rows, here, extra) {
    var table = el("table", null, ["GREAT", "GOOD", "NO-GO"].map(function (r) {
      return el("tr", { cls: here === r ? "here" : "" }, [el("td", { text: r }), el("td", { text: rows && rows[r] ? rows[r] : "unknown" })]);
    }));
    return el("div", { cls: "box" }, [el("h3", null, [el("span", { text: title }), el("span", { text: grade.letter })]), table].concat(flags(grade.flags)).concat(extra || []));
  }

  /** Live quote facts for a box (Phase 6 dial). Every figure carries its quote date and source. */
  function liveQuote(q, extraLines) {
    if (!q) return [];
    var k = q.contract;
    var lines = [
      "Contract: " + (k.type === "C" ? "call" : "put") + " $" + k.strike + " exp " + k.expiry + " · quote " + q.quoteDate + " close (" + q.source + ")",
      "Bid/ask " + money(q.bid) + " / " + money(q.ask) + " · mid " + money(q.mid) + (q.spreadPctOfPremium === null ? "" : " · spread " + q.spreadPctOfPremium + "% of premium"),
      "Premium " + val(q.premiumPctOfPrice) + "% of price · breakeven " + money(q.breakeven === null ? null : Math.round(q.breakeven * 100) / 100),
      "Volume " + val(q.volume) + " · " + q.openInterestLabel + " " + val(q.openInterest),
    ].concat(extraLines || []);
    return lines.map(function (t) { return el("div", { cls: "muted", text: t }); });
  }
  function ivLine(iv) {
    if (!iv) return [];
    var t = iv.percentile === null
      ? "IV percentile: unknown — " + iv.reason
      : "IV percentile " + Math.round(iv.percentile) + " (" + iv.seriesName + " " + (Math.round(iv.iv30 * 1000) / 10) + "%, " + iv.observations + " prior days, as of " + iv.date + ")";
    return [el("div", { cls: "muted", text: t, title: iv.definition + " " + iv.percentileDefinition })];
  }

  function boxes(c) {
    var b = c.boxes;
    var lt = b.longTerm.bands || {};
    var ltRows = {
      "GREAT": lt.GREAT ? "$" + lt.GREAT.low + "–" + lt.GREAT.high : null,
      "GOOD": lt.GOOD ? "$" + lt.GOOD.low + "–" + lt.GOOD.high : null,
      "NO-GO": lt["NO-GO"] ? "$" + lt["NO-GO"].low + "+" : null,
    };
    var o = b.over1yr.rows || {};
    var be = o.breakeven || {};
    var rent = o.rentPerYear || {};
    var olRows = {
      "GREAT": "breakeven ≤ " + money(be.greatMax) + " · rent ≤ ~" + money(rent.greatMax) + "/yr",
      "GOOD": "breakeven ≤ " + money(be.goodMax) + " · rent ~" + money(rent.greatMax) + "–" + money(rent.noGoAbove) + "/yr",
      "NO-GO": "breakeven above · rent > ~" + money(rent.noGoAbove) + "/yr",
    };
    return section("Play boxes", [el("div", { cls: "boxes" }, [
      box("LONG-TERM STOCK", b.longTerm, ltRows, b.longTerm.band, [el("div", { cls: "muted", text: "now " + money(b.longTerm.price) })]),
      box("OPTIONS < 1 YR", b.under1yr, b.under1yr.rows, null, [el("div", { cls: "muted", text: "IV gate: " + b.under1yr.ivGate + (b.under1yr.ivGateNote ? " — " + b.under1yr.ivGateNote : "") })].concat(ivLine(b.under1yr.ivSeries)).concat(liveQuote(b.under1yr.live))),
      box("OPTIONS > 1 YR", b.over1yr, olRows, null, liveQuote(b.over1yr.live, b.over1yr.live ? ["Rent " + money(b.over1yr.live.rentPerYear) + "/yr over " + b.over1yr.live.yearsToExpiry + " yrs"] : [])),
    ])]);
  }

  function footer(c) {
    var f = c.footer;
    var kids = [
      "Card " + f.cardVersion + " · as of " + (f.closeDate ? f.closeDate + " close (" + f.source + ")" : when(f.asOf)),
      f.delayedBadge ? el("span", { cls: "badge", text: f.delayedBadge }) : null,
      c.price && c.price.stale ? el("span", { cls: "badge stale", text: "Stale" }) : null,
      f.expiry ? " · grade " + f.expiry : null,
      c.author ? " · assessed by " + c.author + " at " + when(c.assessedAt) : null,
      c.recordMeta ? " · record v" + c.recordMeta.version + (c.recordMeta.fromDraftId ? ", approved from draft #" + c.recordMeta.fromDraftId + " at " + when(c.recordMeta.approvedAt) : "") : null,
    ];
    return el("p", { cls: "muted" }, kids);
  }

  function render(c) {
    root.textContent = "";
    if (c.sample) root.appendChild(section(null, [el("p", { text: c.sampleNote })], "sample"));
    root.appendChild(header(c));
    if (c.found) {
      if (c.signal) root.appendChild(section("Signal", [el("p", { text: c.signal.headline + " — " + c.signal.date + ", source quality: " + c.signal.sourceQuality })]));
      root.appendChild(el("p", { cls: "muted", text: "FOUND: signal logged, nothing graded yet." }));
      root.appendChild(footer(c));
      return;
    }
    [modifiers(c), chart(c), reversion(c), prosCons(c), timing(c), boxes(c), footer(c)].forEach(function (n) { if (n) root.appendChild(n); });
  }

  var ticker = decodeURIComponent(location.pathname.split("/").filter(Boolean).pop() || "");
  if (!ticker || ticker.toLowerCase() === "stock") return;   // /stock with no ticker is the picker (stock-page.js)
  var wrap = document.getElementById("deskwrap");
  if (wrap) wrap.hidden = false;
  document.title = "Ledger — " + ticker;
  fetch("/api/card/" + encodeURIComponent(ticker), { credentials: "same-origin" })
    .then(function (r) { return r.json().then(function (j) { return { status: r.status, body: j }; }); })
    .then(function (res) {
      if (res.body && res.body.ok) return render(res.body.card);
      root.textContent = "";
      root.appendChild(el("p", { text: (res.body && res.body.error) || "Could not load the card." }));
      var sm = document.querySelector("#deskwrap > summary");
      if (sm) sm.textContent = "Stock Desk card (none for this stock yet)";
    })
    .catch(function () { root.textContent = "Could not load the card."; });
})();
