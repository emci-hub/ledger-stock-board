/**
 * Stock Desk board renderer (Phase 4). Prints what /api/desk-board returns:
 * Hot row (Level 1 cards), then every stock under its state, then the legend.
 * It never ranks, grades or computes anything; text goes in with textContent only.
 */
(function () {
  "use strict";
  var root = document.getElementById("board");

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
  function when(iso) { return iso ? new Date(iso).toLocaleString("en-US", { timeZone: "America/New_York", dateStyle: "medium", timeStyle: "short" }) + " ET" : "unknown"; }
  function shortDate(ymd) { return ymd ? new Date(ymd + "T12:00:00Z").toLocaleDateString("en-US", { timeZone: "UTC", month: "short", day: "numeric" }) : "undated"; }
  function money(x) { return x === null || x === undefined ? "unknown" : "$" + x; }

  function gateText(g) {
    if (!g) return "Next gate: none dated";
    var d = g.days === 0 ? "today" : g.days === 1 ? "1 day" : g.days + " days";
    return "Next gate: " + shortDate(g.date) + " — " + g.name + " (" + d + ")" + (g.confirmed ? " · confirmed" : " · unconfirmed");
  }
  function zoneText(c) {
    if (!c.price || c.price.value === null || c.price.value === undefined) return "Price: unknown";
    var stamp = c.price.closeDate ? "close " + shortDate(c.price.closeDate) + (c.price.sourceLabel ? " · " + c.price.sourceLabel : "") : "as of " + when(c.price.asOf);
    var z = c.zone ? " — " + c.zone.position + " " + c.zone.name + " (" + money(c.zone.low) + "–" + money(c.zone.high) + ")" : " — no zone on the record";
    return money(c.price.value) + z + " · " + stamp;
  }
  function chips(c) {
    return el("div", { cls: "ui-row-wrap" }, c.chips.length
      ? c.chips.map(function (x) { return el("span", { cls: "ui-pill is-info", title: x.driver, text: "⚡ " + x.text }); })
      : [el("span", { cls: "ui-pill", text: "no driver lit" })]);
  }

  var STATE_PILL = { FOUND: "is-purple", ASSESSING: "is-warn", WATCHING: "is-ok", RESOLVED: "" };
  function statePill(state) { return el("span", { cls: "ui-pill " + (STATE_PILL[state] || ""), text: state }); }

  function line(label, text) {
    return el("div", { cls: "d-line" }, [el("span", { cls: "d-label", text: label }), el("span", { text: text })]);
  }

  function levelOne(c) {
    var kids = [
      el("div", { cls: "ui-card-head" }, [
        el("div", { cls: "ui-ticker" }, [el("span", { cls: "ui-rank", text: "#" + c.rank }), el("span", { text: c.ticker })]),
        el("div", { cls: "ui-row-wrap" }, [statePill(c.state), c.found ? null : el("span", { cls: "ui-pill", text: c.playType === "unknown" ? "play: unknown" : c.playType })]),
      ]),
      el("div", { cls: "ui-meta", text: [c.company, c.story].filter(Boolean).join(" — ") || "" }),
      chips(c),
      el("hr", { cls: "ui-divider" }),
      line("Next gate", gateText(c.nextGate).replace(/^Next gate: /, "")),
    ];
    if (c.found) {
      kids.push(line("Signal", (c.signal || "unknown") + " · no verdict yet"));
    } else {
      var priceLine = line("Price", zoneText(c));
      if (c.price && c.price.delayed) priceLine.lastChild.appendChild(el("span", { cls: "ui-pill is-warn d-tag", text: "Delayed" }));
      if (c.price && c.price.stale) priceLine.lastChild.appendChild(el("span", { cls: "ui-pill is-bad d-tag", text: "Stale" }));
      kids.push(priceLine);
      kids.push(line("👍 Top pro", c.topPro ? c.topPro.text + (c.topPro.chance ? " — " + c.topPro.chance : "") + (c.topPro.basis ? " (" + c.topPro.basis + ")" : "") : "unknown"));
      kids.push(line("👎 Top con", c.topCon ? c.topCon.chance + " · if it hits: " + c.topCon.dip + " — " + c.topCon.text : "unknown"));
      if (c.gradeExpired) kids.push(el("div", { cls: "ui-banner is-warn", text: "Grade expired at its gate — re-grade due" }));
    }
    if (c.status) kids.push(el("div", { cls: "ui-meta", text: c.status }));
    if (c.held) kids.push(el("div", { cls: "d-held", text: "🔒 Position held (" + c.state + " is protected)" + (c.heldSince ? " since " + when(c.heldSince) : "") }));
    if (c.sample) kids.push(el("div", { cls: "d-held", text: "🧪 SAMPLE — locked test fixture" }));
    return el("a", { cls: "ui-card" + (c.rank === 1 ? " is-hot" : "") + (c.sample ? " is-sample" : ""), href: c.link }, kids);
  }

  function row(c) {
    var bits = [c.found ? "FOUND · no verdict" : c.playType, c.nextGate ? c.nextGate.name + " " + shortDate(c.nextGate.date) : "no gate", c.found ? null : c.zone ? c.zone.position + " " + c.zone.name : "zone unknown", c.status].filter(Boolean);
    return el("a", { cls: "ui-rows-row", href: c.link }, [
      el("span", { cls: "ui-rank", "data-label": "Rank", text: "#" + c.rank }),
      el("strong", { "data-label": "Ticker", text: c.ticker }),
      el("span", { cls: "is-wide", "data-label": "Status", text: bits.join(" · ") }),
    ]);
  }

  function rows(list) {
    return el("div", { cls: "ui-rows d-rows" }, list.length ? list.map(row) : [el("div", { cls: "ui-rows-empty", text: "none" })]);
  }

  function section(title, count, body) {
    return el("section", { cls: "ui-section" }, [
      el("div", { cls: "ui-section-head" }, [el("h2", {}, [title + " ", count === null ? null : el("span", { cls: "ui-count", text: String(count) })])]),
      body,
    ]);
  }

  var STATE_ICON = { FOUND: "🔎", ASSESSING: "🧪", WATCHING: "👀", RESOLVED: "✅" };

  function render(b) {
    root.textContent = "";
    root.appendChild(el("header", { cls: "ui-hero" }, [
      el("span", { cls: "ui-kicker", text: "Stock Desk · advice only" }),
      el("h1", { cls: "ui-title", text: "Stock Desk board" }),
      el("div", { cls: "ui-row-wrap" }, [
        el("span", { cls: "ui-pill is-info", text: "🕒 Board as of " + when(b.asOf) }),
        el("span", { cls: "ui-pill", text: b.lastResort ? "Re-ranked " + when(b.lastResort.at) : "Not ranked yet" }),
      ]),
      b.lastResort ? el("p", { cls: "ui-sub", text: b.lastResort.reason }) : null,
    ]));
    root.appendChild(el("div", { id: "arena-teaser" }));
    arenaTeaser();
    if (!b.hot.length) {
      root.appendChild(el("div", { cls: "ui-empty" }, [el("b", { text: "No stocks on the board yet." }), "A stock joins when its assessment record lands."]));
    } else {
      root.appendChild(section("🔥 Hot row", "top " + b.hotRowMax, el("div", { cls: "ui-grid" }, b.hot.map(levelOne))));
      if (b.digest.length) root.appendChild(section("📋 Digest", b.digest.length + " more", rows(b.digest)));
      root.appendChild(el("div", { cls: "d-states" }, b.sections.map(function (s) {
        return section((STATE_ICON[s.state] || "") + " " + s.state, s.cards.length, rows(s.cards));
      })));
    }
    if (b.skipped && b.skipped.length) {
      root.appendChild(el("div", { cls: "ui-banner is-warn", text: "Not ranked (record incomplete): " + b.skipped.map(function (s) { return s.ticker; }).join(", ") }));
    }
    var w = b.windowsDays;
    root.appendChild(el("section", { cls: "ui-section" }, [el("details", { cls: "ui-details" }, [
      el("summary", { text: "How the board ranks" }),
      el("div", { cls: "ui-details-body ui-small" }, [
        el("div", { text: b.sortRule }),
        el("div", { text: "Drivers (the only reasons a card moves): " + b.drivers.join(" · ") + "." }),
        el("div", { text: "A chip lights when: state changed in the last " + w.stateChange + " days · next gate within " + w.gate + " days · material news in the last " + w.materialNews + " days · price is inside a zone." }),
        el("div", { text: "Advice only. The desk never places trades." }),
      ]),
    ])]));
  }

  /* Owner-only teaser for the Crowd Signal risk tier arena (/signals). Shows the scoreboard's leading tier and
     YOLO as pushed; it ranks nothing new. Family logins never see it (the /signals APIs are owner-only too). */
  var TIER_ICON = { Low: "🛡", Medium: "⚖️", High: "🎲", YOLO: "🚀" };
  function signedPct(v) { return typeof v === "number" && isFinite(v) ? (v > 0 ? "+" : "") + v.toFixed(1) + "%" : "unavailable"; }
  function arenaTeaser() {
    var slot = document.getElementById("arena-teaser");
    if (!slot || !window.fetch) return;
    fetch("/api/session", { headers: { Accept: "application/json" } })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (s) {
        if (!s || s.role !== "owner") return null;
        return fetch("/api/signals/summary", { headers: { Accept: "application/json" } }).then(function (r) { return r.ok ? r.json() : {}; });
      })
      .then(function (sum) {
        if (!sum) return;
        var sb = sum.scoreboard || {};
        var sp = (sb.specialists || []).filter(function (x) { return (x.risk_tiers || []).length; })[0];
        var hint = [];
        if (sp) {
          var rows = sp.risk_tiers.filter(function (r) { return typeof r.expectancy_pct === "number"; });
          var lead = rows.filter(function (r) { return r.tier !== "YOLO"; }).sort(function (a, b) { return b.expectancy_pct - a.expectancy_pct; })[0];
          var yolo = rows.filter(function (r) { return r.tier === "YOLO"; })[0];
          if (lead) hint.push(el("span", { cls: "ui-pill is-ok", text: "🧠 " + (TIER_ICON[lead.tier] || "") + " " + lead.tier + " leads " + signedPct(lead.expectancy_pct) + "/bet" }));
          if (yolo) hint.push(el("span", { cls: "ui-pill is-bad", text: "🎯🚀 YOLO " + signedPct(yolo.expectancy_pct) + "/bet" }));
          hint.push(el("span", { cls: "ui-pill", text: "📚 test years · ⏱ " + (sp.name === "expiry_7_14" ? "7–14 days" : sp.name === "expiry_30_45" ? "30–45 days" : sp.name) }));
          if (sb.sample) hint.push(el("span", { cls: "ui-pill is-warn", text: "🧪 SAMPLE" }));
        } else {
          hint.push(el("span", { cls: "ui-pill", text: "No tier bets yet" }));
        }
        slot.appendChild(el("a", { cls: "ui-card d-arena", href: "/signals#h-arena" }, [
          el("div", { cls: "ui-card-head" }, [
            el("div", { cls: "d-arena-title", text: "🏟 Risk tier arena" }),
            el("span", { cls: "ui-pill is-info", text: "Owner · open on Signals →" }),
          ]),
          el("div", { cls: "ui-meta", text: "Brain vs darts: do the 🛡 ⚖️ 🎲 tiers beat 🚀 YOLO, which bets every signal blind? Paper only." }),
          el("div", { cls: "ui-row-wrap" }, hint),
        ]));
      })
      .catch(function () { /* teaser is optional */ });
  }

  fetch("/api/desk-board", { headers: { Accept: "application/json" } })
    .then(function (r) { return r.json(); })
    .then(function (j) {
      if (!j.ok) throw new Error(j.error || "Board unavailable");
      render(j.board);
    })
    .catch(function (e) { root.textContent = ""; root.appendChild(el("div", { cls: "ui-banner is-bad", text: "Board unavailable: " + e.message })); });
})();
