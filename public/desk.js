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
    return el("div", { cls: "why" }, c.chips.length
      ? c.chips.map(function (x) { return el("span", { cls: "rc", title: x.driver, text: x.text }); })
      : [el("span", { cls: "muted", text: "no driver lit" })]);
  }

  function levelOne(c) {
    var kids = [
      el("div", { cls: "top" }, [
        el("span", {}, [el("span", { cls: "rk", text: "#" + c.rank + " " }), el("span", { cls: "tick", text: c.ticker })]),
        el("span", {}, [el("span", { cls: "st " + c.state, text: c.state }), c.found ? null : el("span", { cls: "st", text: c.playType === "unknown" ? "play: unknown" : c.playType })]),
      ]),
      el("div", { cls: "line muted", text: [c.company, c.story].filter(Boolean).join(" — ") || "" }),
      chips(c),
      el("div", { cls: "line", text: gateText(c.nextGate) }),
    ];
    if (c.found) {
      kids.push(el("div", { cls: "line", text: "Signal: " + (c.signal || "unknown") + " · no verdict yet" }));
    } else {
      var priceLine = el("div", { cls: "line", text: zoneText(c) });
      if (c.price && c.price.delayed) priceLine.appendChild(el("span", { cls: "badge", text: "Delayed" }));
      if (c.price && c.price.stale) priceLine.appendChild(el("span", { cls: "badge stale", text: "Stale" }));
      kids.push(priceLine);
      kids.push(el("div", { cls: "line", text: "Top pro: " + (c.topPro ? c.topPro.text + (c.topPro.chance ? " — " + c.topPro.chance : "") + (c.topPro.basis ? " (" + c.topPro.basis + ")" : "") : "unknown") }));
      kids.push(el("div", { cls: "line", text: "Top con: " + (c.topCon ? c.topCon.chance + " · if it hits: " + c.topCon.dip + " — " + c.topCon.text : "unknown") }));
      if (c.gradeExpired) kids.push(el("div", { cls: "held", text: "Grade expired at its gate — re-grade due" }));
    }
    if (c.status) kids.push(el("div", { cls: "line muted", text: c.status }));
    if (c.held) kids.push(el("div", { cls: "held", text: "Position held (" + c.state + " is protected)" + (c.heldSince ? " since " + when(c.heldSince) : "") }));
    if (c.sample) kids.push(el("div", { cls: "held", text: "SAMPLE — locked test fixture" }));
    return el("a", { cls: "l1" + (c.sample ? " sample" : ""), href: c.link }, kids);
  }

  function row(c) {
    var bits = [c.found ? "FOUND · no verdict" : c.playType, c.nextGate ? c.nextGate.name + " " + shortDate(c.nextGate.date) : "no gate", c.found ? null : c.zone ? c.zone.position + " " + c.zone.name : "zone unknown", c.status].filter(Boolean);
    return el("a", { cls: "row", href: c.link }, [
      el("span", { cls: "muted", text: "#" + c.rank }),
      el("strong", { text: c.ticker }),
      el("span", { text: bits.join(" · ") }),
    ]);
  }

  function render(b) {
    root.textContent = "";
    root.appendChild(el("section", {}, [
      el("h1", { text: "Stock Desk board" }),
      el("div", { cls: "stamp", text: "Board as of " + when(b.asOf) }),
      el("div", { cls: "stamp", text: b.lastResort ? "Re-ranked " + when(b.lastResort.at) + " — " + b.lastResort.reason : "Not ranked yet" }),
    ]));
    if (!b.hot.length) {
      root.appendChild(el("p", { cls: "muted", text: "No stocks on the board yet. A stock joins when its assessment record lands." }));
    } else {
      root.appendChild(el("section", {}, [el("h2", { text: "Hot row (top " + b.hotRowMax + ")" }), el("div", { cls: "hot" }, b.hot.map(levelOne))]));
      if (b.digest.length) root.appendChild(el("section", {}, [el("h2", { text: "Digest — " + b.digest.length + " more" }), el("div", { cls: "rows" }, b.digest.map(row))]));
      b.sections.forEach(function (s) {
        root.appendChild(el("section", {}, [el("h2", { text: s.state }), el("div", { cls: "rows" }, s.cards.length ? s.cards.map(row) : [el("div", { cls: "empty", text: "none" })])]));
      });
    }
    if (b.skipped && b.skipped.length) {
      root.appendChild(el("p", { cls: "held", text: "Not ranked (record incomplete): " + b.skipped.map(function (s) { return s.ticker; }).join(", ") }));
    }
    var w = b.windowsDays;
    root.appendChild(el("div", { cls: "legend" }, [
      el("div", { text: "How the board ranks: " + b.sortRule }),
      el("div", { text: "Drivers (the only reasons a card moves): " + b.drivers.join(" · ") + "." }),
      el("div", { text: "A chip lights when: state changed in the last " + w.stateChange + " days · next gate within " + w.gate + " days · material news in the last " + w.materialNews + " days · price is inside a zone." }),
      el("div", { text: "Advice only. The desk never places trades." }),
    ]));
  }

  fetch("/api/desk-board", { headers: { Accept: "application/json" } })
    .then(function (r) { return r.json(); })
    .then(function (j) {
      if (!j.ok) throw new Error(j.error || "Board unavailable");
      render(j.board);
    })
    .catch(function (e) { root.textContent = ""; root.appendChild(el("p", { cls: "flag", text: "Board unavailable: " + e.message })); });
})();
