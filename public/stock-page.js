/* Stock page: price chart with event markers, upcoming and recent events, speaker context and sourced links for one
   ticker, read from /api/events (the same payload Today uses). No new data path, no model, no AI. Direction stays 50/50.
   /stock with no ticker shows a picker. The Stock Desk card (stock.js) sits below, collapsed. Text via textContent only. */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function pct(x, d) { return x == null ? "n/a" : (x * 100).toFixed(d == null ? 0 : d) + "%"; }
  var A = window.Anchors, AS = window.AiStack;
  var CAT = { RESULTS_OUTLOOK: "Results and outlook", DISTRESS_AND_FUNDING: "Money trouble or funding", ACCOUNTING_LEGAL_RISK: "Accounting or legal risk",
    LEADERSHIP: "Leadership change", OTHER: "Company news", GOOD_RESULTS: "Good results", GOOD_CAPITAL: "Buyback or dividend",
    GOOD_BUSINESS: "Contract, approval or partnership", GOOD_READER_TONE: "Good news" };
  function plainCat(e) {
    var raw = e.pool || e.category;
    if (CAT[raw]) return CAT[raw];
    if (!raw) return "Company filing";
    var t = String(raw).replace(/_/g, " ").toLowerCase();
    return t.charAt(0).toUpperCase() + t.slice(1);
  }

  var parts = location.pathname.split("/").filter(Boolean);
  var ticker = parts.length > 1 ? decodeURIComponent(parts[parts.length - 1]).toUpperCase() : "";
  var narrow = window.matchMedia ? window.matchMedia("(max-width: 760px)").matches : false;
  var doc = null;

  function remember(t) {
    try {
      var list = JSON.parse(localStorage.getItem("ledger:recent") || "[]").filter(function (x) { return x !== t; });
      list.unshift(t);
      localStorage.setItem("ledger:recent", JSON.stringify(list.slice(0, 8)));
    } catch (e) { /* private mode */ }
  }
  function recent() {
    try { return JSON.parse(localStorage.getItem("ledger:recent") || "[]"); } catch (e) { return []; }
  }

  function signedPct(x) { return AS.signed(x); }

  /* one tile: ticker + price, today's move with a 30-day line, next dated item, and the "N× usual" pill. Direction is never predicted:
     green/red is only what the stock already did today. */
  function tile(f, cards, charts, hot) {
    var c = cards.filter(function (x) { return x.ticker === f.ticker; })[0] || {};
    var a = el("a", "sk-tile" + (f.day ? (f.day.pct >= 0 ? " up" : " dn") : "") + (hot ? " hot" : ""));
    a.href = "/stock/" + encodeURIComponent(f.ticker);
    var r1 = el("div", "sk-r1"); r1.appendChild(el("span", "sk-tk", (hot ? "\uD83D\uDD25 " : "") + f.ticker));
    if (c.price) r1.appendChild(el("span", "sk-px", String(c.price.close)));
    a.appendChild(r1);
    var r2 = el("div", "sk-r2");
    r2.appendChild(el("span", "sk-chg", f.day ? AS.signed(f.day.pct) + " " + (f.day.date === A.todayCalgary() ? "today" : "last close") : "no move yet"));
    var ch = charts && charts[f.ticker], sp = ch && ch.close ? A.sparkline(ch.close.slice(-30), 90, 28) : null;
    if (sp) { sp.classList.add("sk-spark"); r2.appendChild(sp); }
    a.appendChild(r2);
    var r3 = el("div", "sk-r3");
    if (hot) {
      f.signals.forEach(function (x) { r3.appendChild(el("span", "sk-why", x.text)); });
      r3.appendChild(el("span", "sk-cnt", f.n + " of 4 signals"));
    } else {
      if (f.next) {
        var k = A.kindOf(f.next.label);
        r3.appendChild(A.tag(k));
        r3.appendChild(el("span", "sk-when", A.short(f.next.lands) + " \u00B7 " + A.inWords(f.next.days)));
      } else r3.appendChild(el("span", "sk-when", "nothing dated"));
      var ri = A.ratioInfo(c.big_move);
      if (ri && ri.word === "Above usual" && c.big_move && !c.big_move.stale) r3.appendChild(el("span", "sk-big", ri.text));
    }
    a.appendChild(r3);
    var wrap = el("div", "sk-tilewrap"), chips = el("div", "as-chips"), bd = AS.badge(f.ticker), tb = AS.temperBadge(AS.temperament(window.Hot.weekSd(ch)));
    wrap.appendChild(a);
    if (bd) chips.appendChild(bd);
    if (tb) chips.appendChild(tb);
    if (chips.firstChild) a.appendChild(chips);
    wrap.appendChild(AS.starButton(f.ticker));
    return wrap;
  }

  var SORTS = [["date", "Next date soonest"], ["move", "Biggest move today"], ["above", "Above usual"], ["az", "A\u2013Z"]];
  function picker(cards) {
    $("pick").hidden = false;
    var charts = doc && doc.charts || {}, today = A.todayCalgary();
    var R = window.Hot.rank(cards, charts, today, A.daysBetween), sort = "date", pstate = { cat: "all" }, query = (window.Shell && window.Shell.searchValue && window.Shell.searchValue()) || "";
    var r = recent().filter(function (t) { return cards.some(function (c) { return c.ticker === t; }); });
    var rb = $("recent"); rb.textContent = "";
    if (r.length) {
      rb.appendChild(el("h2", "sk-h", "Last viewed"));
      var row = el("div", "sk-chips");
      r.forEach(function (t) { var a = el("a", "sk-chip", t); a.href = "/stock/" + encodeURIComponent(t); row.appendChild(a); });
      rb.appendChild(row);
    }
    var sn = $("since"); sn.textContent = "";
    if (window.Changes) {
      var store = null; try { store = window.localStorage; } catch (e) { store = null; }
      var prevSnap = store ? window.Changes.load(store) : null, ch0 = cards.length ? charts[cards[0].ticker] : null, sess = ch0 && ch0.dates ? ch0.dates[ch0.dates.length - 1] : null;
      var C = window.Changes.compute(R, charts, prevSnap, today, sess);
      sn.appendChild(el("h2", "sk-h", "What changed since yesterday"));
      var any = false, line = function (txt) { any = true; sn.appendChild(el("p", "sk-chg-line", txt)); };
      if (C.moved.length) line("Big moves at the last close" + (sess ? " (" + A.short(sess) + ")" : "") + ": " + C.moved.slice(0, 6).map(function (m) { return m.ticker + " " + signedPct(m.pct) + " (" + m.x.toFixed(1) + "\u00D7 usual)"; }).join(" \u00B7 ") + (C.moved.length > 6 ? " and " + (C.moved.length - 6) + " more" : "") + ".");
      if (C.landed.length) line("New dated items in the last session: " + C.landed.slice(0, 6).map(function (x) { return x.ticker + " " + (x.kind === "earnings" ? "earnings" : "filing") + " " + A.short(x.date); }).join(" \u00B7 ") + (C.landed.length > 6 ? " and " + (C.landed.length - 6) + " more" : "") + ".");
      if (C.since) {
        if (C.newlyHot.length) line("Newly hot since your visit on " + A.short(C.since) + ": " + C.newlyHot.map(function (x) { return x.ticker; }).join(", ") + ".");
        if (C.cooled.length) line("No longer hot since " + A.short(C.since) + ": " + C.cooled.map(function (x) { return x.ticker; }).join(", ") + ".");
        if (!C.newlyHot.length && !C.cooled.length) line("The hot list is the same as on your visit on " + A.short(C.since) + ".");
      } else line("Hot-list changes will show here from your next visit on a different day (this browser remembers it, nothing is sent anywhere).");
      if (!C.moved.length && !C.landed.length) line("No big moves and no new dated items at the last close.");
      sn.appendChild(el("p", "sk-rule", "Facts only. Big move = 2\u00D7 or more this stock\u2019s usual day. It never says which way the next day goes."));
      if (store) window.Changes.save(store, window.Changes.snapshot(R, today), prevSnap);
    }
    var hb = $("hot"); hb.textContent = "";
    hb.appendChild(el("h2", "sk-h", "Hot spots \u00B7 why each is on the list"));
    if (R.hot.length) {
      var hg = el("div", "sk-grid"); R.hot.slice(0, 8).forEach(function (f) { hg.appendChild(tile(f, cards, charts, true)); }); hb.appendChild(hg);
    } else hb.appendChild(el("p", "ev-thin", "Nothing hot right now."));
    hb.appendChild(el("p", "sk-rule", "Hot = at least 2 of 4: swing priced above usual, busy volume, a big move for this stock, a dated item within 5 sessions. It says how big a day to expect, never which way. Green and red only show what already happened today."));
    var sb = $("sorts"); sb.textContent = "";
    var box = $("all"); box.textContent = "";
    function draw() {
      sb.textContent = "";
      SORTS.forEach(function (s) {
        var b = el("button", "tdy-pill", s[1]); b.type = "button"; b.setAttribute("aria-pressed", sort === s[0] ? "true" : "false");
        b.addEventListener("click", function () { sort = s[0]; draw(); }); sb.appendChild(b);
      });
      box.textContent = "";
      var list = R.list.filter(function (f) { return (!query || f.ticker.indexOf(query) >= 0) && AS.passesCat(f.ticker, pstate.cat); }).slice();
      var big = function (f) { return f.day ? Math.abs(f.day.pct) : -1; };
      if (sort === "az") list.sort(function (a, b) { return a.ticker < b.ticker ? -1 : 1; });
      else if (sort === "move") list.sort(function (a, b) { return big(b) - big(a); });
      else if (sort === "above") list.sort(function (a, b) { return (b.swingX || 0) - (a.swingX || 0); });
      else list.sort(function (a, b) { return (a.next ? a.next.days : 9999) - (b.next ? b.next.days : 9999) || (a.ticker < b.ticker ? -1 : 1); });
      var groups = sort === "date"
        ? [["Dated in the next 7 days", list.filter(function (f) { return f.next && f.next.days <= 7; })], ["Later", list.filter(function (f) { return !(f.next && f.next.days <= 7); })]]
        : [["All " + list.length + " AI stocks", list]];
      groups.forEach(function (g) {
        if (!g[1].length) return;
        box.appendChild(el("h2", "sk-h", g[0]));
        var gr = el("div", "sk-grid"); g[1].forEach(function (f) { gr.appendChild(tile(f, cards, charts, false)); }); box.appendChild(gr);
      });
      if (!list.length) {
        if (pstate.cat === "stars" && !AS.getStars().length) box.appendChild(AS.starterNote(draw));
        else box.appendChild(el("p", "ev-thin", "No stock matches that search."));
      }
    }
    document.addEventListener("shell:search", function (e) { query = String(e.detail || "").toUpperCase(); draw(); });
    AS.catPills($("cats"), pstate, draw);
    draw();
  }

  /* ---------- the anchor list: one list feeds the chart dots, the strip, and the detail card ---------- */
  function moveOn(ch, date) {
    if (!ch) return null;
    for (var j = 1; j < ch.dates.length; j++) if (ch.dates[j] >= date) {
      var a = ch.close[j - 1], b = ch.close[j];
      return a != null && b != null && ch.dates[j] === date ? (b / a - 1) * 100 : null;
    }
    return null;
  }
  function signed(x) { return AS.signed(x); }
  function nearItem(items, kind, date) {
    var best = null;
    (items || []).forEach(function (i) {
      if (A.kindOf(i.label) !== kind) return;
      var d = Math.abs(A.daysBetween(date, String(i.lands).slice(0, 10)));
      if (d <= 3 && (!best || d < best.d)) best = { d: d, i: i };
    });
    return best && best.i;
  }
  function buildAnchors(t, c, ch) {
    var today = A.todayCalgary(), list = [], items = (doc.structure && doc.structure.calendar && doc.structure.calendar.by_ticker && doc.structure.calendar.by_ticker[t] || {}).items || [];
    var used = [];
    ((ch && ch.anchors) || []).forEach(function (x) {
      var kind = x.kind === "earnings" ? "earnings" : x.kind === "macro" ? "macro" : "other";
      var title = kind === "earnings" ? "Earnings report" : kind === "macro" ? String(x.name || "Macro date").replace(/_/g, " ") : (x.kind === "listing" ? "Listing date" : "Event");
      var cal = nearItem(items, kind, x.date);
      if (cal) used.push(cal);
      list.push({ key: kind + ":" + x.date, kind: kind, date: x.date, upcoming: !!x.upcoming, title: title, src: x, cal: cal });
    });
    items.forEach(function (i) {
      if (used.indexOf(i) >= 0) return;
      var kind = A.kindOf(i.label), d = String(i.lands).slice(0, 10);
      if (list.some(function (a) { return a.kind === kind && Math.abs(A.daysBetween(a.date, d)) <= 3; })) return;
      list.push({ key: "cal:" + d + ":" + i.label, kind: kind, date: d, upcoming: d >= today, title: i.label, cal: i });
    });
    var hl = (doc.today && doc.today.headlines && doc.today.headlines[t]) || [], byDay = {}, firstDate = ch && ch.dates ? ch.dates[0] : "";
    hl.forEach(function (h) { if (h.date >= firstDate) (byDay[h.date] = byDay[h.date] || []).push(h); });
    Object.keys(byDay).sort().slice(-20).forEach(function (d) {                       // one marker per news day, the newest 20 days, this stock's OWN headlines only
      var g = byDay[d];
      list.push({ key: "news:" + d, kind: "news", date: d, upcoming: d > today, title: g[0].title + (g.length > 1 ? " (+" + (g.length - 1) + " more that day)" : ""), news: g });
    });
    ((ch && ch.events) || []).forEach(function (e) {
      var twin = list.filter(function (a) { return a.kind === "earnings" && Math.abs(A.daysBetween(a.date, e.day0)) <= 2; })[0];
      if (twin && /RESULTS|EARN/.test(String(e.category || e.pool || ""))) { twin.ev = e; return; }   // "Earnings report" + "Earnings beat" are one card
      list.push({ key: "f:" + e.day0 + ":" + e.category, kind: "filing", date: e.day0, upcoming: false, title: plainCat(e), ev: e, size: 5 + (e.grade == null ? 1 : e.grade) * 0.8 });
    });
    ((c && c.speakers) || []).forEach(function (s) {
      list.push({ key: "s:" + s.date + ":" + s.speaker, kind: "speaker", date: s.date, upcoming: s.date >= today, title: s.speaker, spk: s });
    });
    if (ch && ch.dates && ch.dates.length) {
      var last = ch.dates[ch.dates.length - 1], horizon = new Date(new Date(last + "T12:00:00Z").getTime() + 62 * 86400000).toISOString().slice(0, 10);
      A.thirdFridays(today > last ? today : last, horizon).slice(0, 2).forEach(function (d) {
        if (list.some(function (a) { return a.kind === "opex" && a.date === d; })) return;
        list.push({ key: "opex:" + d, kind: "opex", date: d, upcoming: d >= today, title: "OPEX · options expiry day", rule: true });
      });
    }
    list.forEach(function (a) { a.upcoming = a.date >= today; });
    list.sort(function (a, b) { return a.date < b.date ? -1 : a.date > b.date ? 1 : (a.key < b.key ? -1 : 1); });
    return list;
  }

  function avgEarningsMove(ch) {
    var m = [];
    ((ch && ch.anchors) || []).forEach(function (x) { if (x.kind === "earnings" && !x.upcoming) { var v = moveOn(ch, x.date); if (v != null) m.push(Math.abs(v)); } });
    return m.length ? { avg: m.reduce(function (a, b) { return a + b; }, 0) / m.length, n: m.length } : null;
  }

  /* one plain line per anchor, used in "What is driving it" and in the detail card */
  function plainLines(a, ch) {
    var out = [], mv = a.upcoming ? null : moveOn(ch, a.date);
    if (a.kind === "earnings") {
      if (!a.upcoming) {
        var sp = a.src && a.src.surprise_pct;
        if (!sp && a.ev && a.ev.x != null) out.push("Reaction " + Math.abs(a.ev.x).toFixed(1) + "× a normal day.");
        out.push("Reported" + (sp == null ? "." : " · " + Math.abs(sp) + "% " + (sp >= 0 ? "above" : "below") + " forecast."));
        if (mv != null) out.push("Stock " + signed(mv) + " that day.");
      } else {
        var am = avgEarningsMove(ch);
        if (am) out.push("Last " + am.n + (am.n === 1 ? " report" : " reports") + ": average move " + am.avg.toFixed(1) + "%.");
      }
    } else if (a.kind === "macro") {
      if (mv != null) out.push("Stock " + signed(mv) + " that day · hits the whole market.");
      else if (a.upcoming) out.push("Hits the whole market.");
    } else if (a.kind === "filing" && a.ev) {
      out.push(A.newsName(a.ev.tier) + (mv != null ? ". Stock " + signed(mv) + " that day" : "") + (a.ev.x != null ? " (" + Math.abs(a.ev.x).toFixed(1) + "× usual)." : "."));
      var cx = a.ev.context || {};
      if (cx.volume_x != null) out.push("Trading was " + cx.volume_x + "x busier than normal.");
    } else if (a.kind === "speaker" && a.spk) {
      out.push(a.spk.kind.replace(/_/g, " ") + ". Market-moving: " + A.powerName(a.spk.power) + " (our judgement, not measured). " + (a.spk.track === "too few cases" ? "Too few past cases to say how the stock reacts." : ""));
    } else if (a.kind === "opex") {
      out.push("Options expiry day · third Friday · calendar rule.");
    }
    if (a.cal) {
      if (a.cal.state) out.push(A.stateName(a.cal.state) + ".");
      out.push(A.doorsText(a.cal));
      if (a.cal.implied_pct != null) out.push("Options imply about ±" + a.cal.implied_pct.toFixed(1) + "%.");
    }
    return out;
  }

  var selected = null;
  function select(a, ch, scroll) {
    selected = a.key;
    Array.prototype.forEach.call(document.querySelectorAll("#strip .an-chip, #nextup .ec-next"), function (b) { b.setAttribute("aria-pressed", b.dataset.key === a.key ? "true" : "false"); });
    var onChart = window.EventChart.highlight($("chart"), a.key);
    var box = $("chart-detail"); box.textContent = "";
    var top = A.el("div", "an-top");
    top.appendChild(A.el("span", "an-pill " + (a.upcoming ? "warn" : "none"), (a.upcoming ? "Upcoming" : "Past") + " · " + A.full(a.date) + (a.upcoming ? " (" + A.inWords(A.daysAway(a.date)) + ")" : "")));
    top.appendChild(A.tag(a.kind));
    top.appendChild(A.el("b", "an-title", a.title));
    box.appendChild(top);
    var rt = window.Receipts && window.Receipts.topicForEvent(a.title);
    if (rt) { var rb2 = A.el("button", "an-pill rc-evbtn", "Past " + window.Receipts.callLabel(rt).toLowerCase() + " receipts"); rb2.type = "button"; window.Receipts.attach(rb2, { ticker: ticker, topic: rt }); box.appendChild(rb2); }
    plainLines(a, ch).forEach(function (l) { if (l) box.appendChild(A.el("p", null, l)); });
    if (a.news) a.news.slice(0, 6).forEach(function (h) {
      var p = A.el("p", "an-newsrow"), ln = h.url && /^https:\/\//.test(h.url) ? A.el("a", null, h.title) : A.el("span", null, h.title);
      if (ln.tagName === "A") { ln.href = h.url; ln.target = "_blank"; ln.rel = "noopener noreferrer"; }
      p.appendChild(ln); p.appendChild(A.el("small", null, " " + (h.source || "") + " \u00B7 " + h.published + " MT")); box.appendChild(p);
    });
    if (a.cal) { var bars = A.doorsBars(a.cal); if (bars) box.appendChild(bars); }
    var src = a.news ? "Source: Finnhub company news (free), only headlines that name " + ticker + ". A headline after the 4 PM New York close sits on the next session." : a.cal ? "Source: " + a.cal.source + (a.cal.manual ? " (typed from desk notes)" : "") : a.spk ? "Source: " + a.spk.source : a.ev ? "Source: SEC filing, read and labelled" : a.rule ? "Source: calendar rule" : "Source: stored price and calendar data";
    box.appendChild(A.el("p", "an-src", src));
    if (!onChart) box.appendChild(A.el("p", "an-src", "This date is off the end of the chart, so it shows here only."));
  }

  function buildStrip(list, ch) {
    var strip = $("strip"); strip.textContent = "";
    var past = list.filter(function (a) { return !a.upcoming; }), up = list.filter(function (a) { return a.upcoming; });
    var shown = past.slice(-5), hidden = past.slice(0, Math.max(0, past.length - 5));
    var nodes = [];
    function put(a) { var b = A.chip(a, function (x) { select(x, ch); }); nodes.push(b); return b; }
    if (hidden.length) {
      var more = A.el("button", "an-more", "Older (" + hidden.length + ")");
      more.type = "button";
      more.addEventListener("click", function () {
        hidden.slice().reverse().forEach(function (a) { strip.insertBefore(A.chip(a, function (x) { select(x, ch); }), more.nextSibling); });
        more.remove();
      });
      strip.appendChild(more);
    }
    shown.forEach(function (a) { strip.appendChild(put(a)); });
    if (!list.length) strip.appendChild(A.el("p", "ev-thin", "No dated events stored for this stock yet."));
  }

  function whyList(list, ch, c) {
    var box = $("why"); box.textContent = "";
    var up = list.filter(function (a) { return a.upcoming; }).slice(0, 3);
    var recentPast = list.filter(function (a) { return !a.upcoming && (a.kind === "filing" || a.kind === "earnings"); }).slice(-2).reverse();
    var items = up.concat(recentPast);
    if (!items.length) { box.appendChild(A.el("p", "ev-thin", "No dated reason stored for this stock. A big move would be a surprise.")); return; }
    var ul = A.el("ul", "an-why");
    items.forEach(function (a) {
      var li = A.el("li", A.KINDS[a.kind].cls);
      li.appendChild(A.el("i", "an-dot"));
      var d = A.el("div");
      d.appendChild(A.el("b", null, a.title + " · " + A.short(a.date) + " (" + A.inWords(A.daysAway(a.date)) + ")"));
      var lines = plainLines(a, ch);
      d.appendChild(A.el("span", null, (lines[0] || "") + (lines[1] && a.kind !== "earnings" ? " " + lines[1] : "")));
      li.appendChild(d);
      ul.appendChild(li);
    });
    box.appendChild(ul);
  }

  function doorsPanel(list) {
    var next = list.filter(function (a) { return a.upcoming && a.cal && A.doorsBars(a.cal); })[0];
    var p = $("doorspanel");
    if (!next) { p.hidden = true; return; }
    p.hidden = false;
    $("doors-h").textContent = "Both doors: " + next.title + ", " + A.short(next.date);
    var box = $("doors"); box.textContent = "";
    box.appendChild(A.doorsBars(next.cal));
  }

  function context(c) {
    var sp = $("speakers"); sp.textContent = "";
    var lk = $("links"); lk.textContent = "";
    if (c && c.links && c.links.length) {
      var pn = A.el("div", "an-panel");
      pn.appendChild(A.el("h2", "an-h", "Related companies (sourced facts, no percentages)"));
      var ul2 = A.el("ul", "sk-list");
      c.links.forEach(function (l) {
        var li = A.el("li");
        var a = A.el("a", null, l.relation.replace(/_/g, " ") + ": " + (l.direction === "from" ? "to " : "from ") + l.other);
        a.href = l.source; a.rel = "noopener noreferrer"; a.target = "_blank";
        li.appendChild(a);
        li.appendChild(A.el("span", "sk-src", " [" + l.status + ", retrieved " + l.retrieved + "]"));
        ul2.appendChild(li);
      });
      pn.appendChild(ul2);
      lk.appendChild(pn);
    }
  }

  function evidence(c) {
    var T = doc.today || {};
    var body = $("sheet-body"); body.textContent = "";
    $("sheet-title").textContent = "Why we say this: " + c.ticker;
    var keys = ["big_move", "direction"];
    if (c.speakers && c.speakers.length) keys.push("witness");
    if (c.links && c.links.length) keys.push("links");
    var dl = el("dl");
    keys.forEach(function (k) {
      var e = T.evidence && T.evidence[k];
      if (!e) return;
      var row = el("div", "tdy-ev");
      row.appendChild(el("dt", null, e.claim));
      row.appendChild(el("dd", null, "Test: " + e.test));
      row.appendChild(el("dd", null, "Result: " + e.result));
      row.appendChild(el("dd", null, "Verdict: " + e.verdict));
      row.appendChild(el("dd", null, "Written down in: " + e.doc));
      dl.appendChild(row);
    });
    body.appendChild(dl);
    var dlg = $("sheet");
    if (dlg.showModal) dlg.showModal(); else dlg.setAttribute("open", "");
  }


  /* ---------- NEXT UP countdowns, pinned first ---------- */
  function nextUp(list, ch) {
    var box = $("nextup"); box.textContent = "";
    var up = list.filter(function (a) { return a.upcoming; }).slice(0, 6);
    if (!up.length) { box.appendChild(A.el("p", "ev-thin", "Nothing dated ahead in our data.")); return; }
    up.forEach(function (a) {
      var b = A.el("button", "ec-next " + A.KINDS[a.kind].cls);
      b.type = "button"; b.dataset.key = a.key; b.setAttribute("aria-pressed", "false");
      b.appendChild(A.el("small", null, A.KINDS[a.kind].label));
      b.appendChild(A.el("b", null, A.inWords(A.daysAway(a.date)).replace(/^in /, "")));
      b.appendChild(A.el("em", null, A.short(a.date) + (a.cal && a.cal.implied_pct != null ? " · ±" + a.cal.implied_pct.toFixed(1) + "%" : "")));
      b.addEventListener("click", function () { select(a, ch); });
      box.appendChild(b);
    });
  }
  /* 52-week range bar (from the closes in this chart; only when the chart holds a full year) */
  function rangeBar(ch, c) {
    var box = $("ev-range"); box.textContent = "";
    if (!ch || !ch.close || ch.close.length < 200) return;
    var win = ch.close.slice(-252).filter(function (x) { return x != null; }), lo = Math.min.apply(0, win), hi = Math.max.apply(0, win), last = ch.close[ch.close.length - 1];
    if (!(hi > lo)) return;
    box.appendChild(A.el("span", null, "$" + lo.toFixed(0)));
    var rb = A.el("div", "ec-rb"), mk = A.el("i"); mk.style.left = ((last - lo) / (hi - lo) * 100) + "%"; rb.appendChild(mk); box.appendChild(rb);
    box.appendChild(A.el("span", null, "$" + hi.toFixed(0)));
    box.appendChild(A.el("span", "ec-rl", "52-week"));
  }
  /* last four earnings moves: close before the report to close after it */
  function earnStrip(list, ch) {
    var box = $("earnstrip"); box.textContent = ""; box.hidden = true;
    var em = list.filter(function (a) { return a.kind === "earnings" && !a.upcoming; }).slice(-4), cells = [];
    em.forEach(function (a) {
      var i = -1; for (var j = 0; j < ch.dates.length; j++) if (ch.dates[j] >= a.date) { i = j; break; }
      if (i < 1 || i + 1 >= ch.close.length || ch.close[i - 1] == null || ch.close[i + 1] == null) return;
      cells.push({ d: a.date, m: (ch.close[i + 1] / ch.close[i - 1] - 1) * 100 });
    });
    if (!cells.length) return;
    box.hidden = false;
    box.appendChild(A.el("h2", "an-h", cells.length === 1 ? "Last earnings move" : "Last " + cells.length + " earnings moves"));
    var row = A.el("div", "ec-eq");
    cells.forEach(function (x) { var d = A.el("div", x.m >= 0 ? "up" : "dn", signed(x.m)); d.appendChild(A.el("small", null, A.short(x.d))); row.appendChild(d); });
    box.appendChild(row);
    box.appendChild(A.el("p", "an-note", "Close the day before the report to the close the day after."));
  }
  /* Did past swing bands hold? Learned on the first 70% of history, scored on the last 30% */
  function coneCard(cone, b) {
    var box = $("conecheck"); box.textContent = ""; box.hidden = false;
    box.appendChild(A.el("h2", "an-h", "Band scoreboard"));
    if (!cone || !cone.enough) { box.appendChild(A.el("p", "ev-thin", "Too few past cases to score" + (cone ? " (" + cone.n + " of 30 windows)." : "."))); return; }
    var row = A.el("div", "ec-score");
    var big = A.el("span", "ec-scorenum"); A.countUp(big, cone.calCoverage * 100, function (v) { return Math.round(v) + "%"; }); row.appendChild(big);
    var side = A.el("div", "ec-scoreside");
    side.appendChild(A.el("b", null, "held · target " + Math.round(cone.target * 100) + "%"));
    side.appendChild(A.el("small", null, "last " + cone.nTest + " five-session moves landed inside the band"));
    row.appendChild(side);
    box.appendChild(row);
    var bar = A.el("div", "tdy-meter"); bar.setAttribute("role", "img"); bar.setAttribute("aria-label", "Band held " + Math.round(cone.calCoverage * 100) + " percent, target " + Math.round(cone.target * 100));
    var f = A.el("span", "tdy-fill"); f.style.width = Math.round(cone.calCoverage * 100) + "%"; bar.appendChild(f);
    var u = A.el("span", "tdy-base"); u.style.left = Math.round(cone.target * 100) + "%"; bar.appendChild(u); box.appendChild(bar);
    var how = A.el("details", "sk-fold sk-mini"); how.appendChild(A.el("summary", null, "How this is scored"));
    how.appendChild(A.el("p", "an-note", "Plain volatility band held " + Math.round(cone.rawCoverage * 100) + "%, so it is widened ×" + cone.k.toFixed(2) + ". Widening is learned on older windows and scored on the newer ones. Windows overlap: about " + cone.indep + " independent ones in " + cone.n + ". A rough check, not proof."));
    if (cone.bigShare != null && b && b.base_rate != null) how.appendChild(A.el("p", "an-note", "Raw moves past the big-move line: " + Math.round(cone.bigShare * 100) + "% of windows (usual " + Math.round(b.base_rate * 100) + "%; raw, not market-relative)."));
    box.appendChild(how);
  }

  /* a ticker we do not follow (QQQ, a typo): say so plainly, offer the stocks we do cover, never show empty panels */
  function unknownCard(t, cards) {
    document.title = "Ledger \u2014 " + t;
    $("ev").hidden = true;
    var box = $("state-msg"); box.textContent = "";
    var card = el("div", "unk-card"); card.setAttribute("role", "status");
    card.appendChild(el("h2", null, "We don\u2019t follow " + t));
    card.appendChild(el("p", null, "This page only covers the " + cards.length + " AI stocks on the board. " + t + " may be a typo, an ETF or index we only use as a yardstick, or a stock we don\u2019t track, so there is no price, chart or option data to show. Nothing is made up."));
    var near = cards.map(function (x) { return x.ticker; }).filter(function (x) { return x.indexOf(t.slice(0, 1)) === 0; }).slice(0, 6);
    if (near.length) {
      var p = el("p", "unk-near", "Did you mean: ");
      near.forEach(function (x) { var a = el("a", null, x); a.href = "/stock/" + encodeURIComponent(x); p.appendChild(a); p.appendChild(document.createTextNode(" ")); });
      card.appendChild(p);
    }
    var back = el("a", "tdy-btn unk-back", "Back to Today"); back.href = "/today"; card.appendChild(back);
    box.appendChild(card);
  }

  function stockView(t) {
    var cards = (doc.today && doc.today.cards) || [];
    var c = cards.filter(function (x) { return x.ticker === t; })[0] || null;
    if (!c && !(doc.charts && doc.charts[t])) { unknownCard(t, cards); return; }
    var ch = doc.charts && doc.charts[t];
    document.title = "Ledger — " + t;
    remember(t);
    $("ev").hidden = false;
    $("ev-title").textContent = t;
    var idb = $("ev-id"); idb.textContent = "";
    var ln = AS.line(t);
    if (ln) {
      idb.appendChild(el("p", "as-line", ln));
      var idrow = el("div", "as-chips"), idbd = AS.badge(t, true), idtb = AS.temperBadge(AS.temperament(window.Hot.weekSd(ch)), true);
      if (idbd) idrow.appendChild(idbd);
      if (idtb) idrow.appendChild(idtb);
      idrow.appendChild(AS.starButton(t));
      idb.appendChild(idrow);
    }
    $("ev-px").textContent = c && c.price ? "Close of " + c.price.date + " · Calgary time" : "no price file";
    var pr = $("ev-price"); pr.textContent = "";
    if (c && c.price) {
      pr.appendChild(document.createTextNode("$" + c.price.close));
      if (ch && ch.close && ch.close.length > 1) {
        var n = ch.close.length, a0 = ch.close[n - 2], b0 = ch.close[n - 1];
        if (a0 != null && b0 != null) { var chg = (b0 / a0 - 1) * 100; pr.appendChild(A.el("span", "sk-chg " + (chg >= 0 ? "up" : "dn"), AS.signed(chg))); }
      }
    }
    var big = $("ev-big"); big.textContent = "";
    var b = c && c.big_move;
    if (b && b.p_big != null) {
      var ri = A.ratioInfo(b);
      var row = A.el("div", "sk-verdict");
      var lhs = A.el("div");
      var bnum = A.el("span", "sk-bignum"); A.countUp(bnum, b.p_big * 100, function (v) { return Math.round(v) + "%"; }); lhs.appendChild(bnum);
      lhs.appendChild(A.el("span", "sk-biglbl", " swing chance · 5 sessions · usual " + pct(b.base_rate)));
      row.appendChild(lhs);
      if (ri) row.appendChild(A.el("span", "an-pill " + ri.cls, ri.text));
      if (window.Receipts && window.Receipts.topicForBig(b)) window.Receipts.attach(row, { ticker: ticker, topic: window.Receipts.topicForBig(b) });
      big.appendChild(row);
      var m = A.el("div", "tdy-meter");
      m.setAttribute("role", "img");
      m.setAttribute("aria-label", "Chance of a big move " + pct(b.p_big) + "; usual " + pct(b.base_rate));
      var f = A.el("span", "tdy-fill"); f.style.width = Math.max(0, Math.min(100, b.p_big * 100)) + "%"; m.appendChild(f);
      if (b.base_rate != null) { var bs = A.el("span", "tdy-base"); bs.style.left = Math.max(0, Math.min(100, b.base_rate * 100)) + "%"; m.appendChild(bs); }
      big.appendChild(m);
      var foot = A.el("div", "sk-verdict");
      foot.appendChild(A.el("span", "an-pill dir", "Direction: 50/50"));
      var fs = A.freshStamp(b); if (fs) foot.appendChild(A.el("span", "an-pill " + fs.cls, fs.text));
      big.appendChild(foot);
      var info = A.el("details", "sk-fold sk-mini"); info.appendChild(A.el("summary", null, "About this guess"));
      info.appendChild(A.el("p", "an-note", "A swing = a bigger move than usual, up or down. Made " + b.made_at + " on the " + b.feature_date + " close" + (b.before_bell ? ", before the bell." : ", after the bell (not scored).")));
      big.appendChild(info);
    } else {
      big.appendChild(A.el("p", "tdy-line ev-thin", "No big-move guess stored for this stock yet."));
      big.appendChild(A.el("span", "an-pill dir", "Direction: " + (c ? c.direction : "50/50")));
    }
    var list = ch && ch.dates ? buildAnchors(t, c, ch) : buildAnchors(t, c, null);
    var chartBox = $("chart"); chartBox.textContent = "";
    var drew = false;
    if (ch && ch.close && window.EventChart) {
      var T0 = doc.today || {}, bn = {};
      if (T0.bench && T0.bench.smh) bn.SMH = T0.bench.smh;
      if (T0.bench && T0.bench.spy) bn.SPY = T0.bench.spy;
      var imp = list.filter(function (x) { return x.upcoming && x.cal && x.cal.implied_pct != null && x.cal.implied_to; })[0];
      drew = window.EventChart.mount(chartBox, ch, { ticker: t, narrow: narrow, anchors: list, onAnchor: function (a) { select(a, ch); }, thr: b && b.thr != null ? b.thr : null, fear: T0.vix_history || null, vxn: T0.vxn_history || null, iv: c && c.iv ? c.iv : null, implied: imp ? { pct: imp.cal.implied_pct, to: imp.cal.implied_to } : null, bench: bn, insiders: (T0.insiders && T0.insiders[t]) || null });
    }
    if (!drew) chartBox.appendChild(A.el("p", "ev-thin", "No price chart is stored for " + t + "."));
    buildStrip(list, ch);
    nextUp(list, ch);
    rangeBar(ch, c);
    var tm = doc.today && doc.today.timing;
    if (window.EventTiming) window.EventTiming.mount($("evtiming"), tm && tm.per && tm.per[t], tm && tm.all, tm);
    if (window.IvCoupon) window.IvCoupon.mountContractRef($("contractref"), c && c.options_gauges, { ticker: t, close: c && c.price });
    if (window.OptionsGauges) window.OptionsGauges.mount($("optgauges"), c && c.options_gauges);
    if (window.Receipts) {
      window.Receipts.wire($("contractref"), t); window.Receipts.wire($("optgauges"), t);
      window.Receipts.mount($("past-results"), t, "big");
      if (window.location.hash === "#past-results") $("past-results").scrollIntoView();
    }
    if (window.NoiseZone && window.EventChart && ch && ch.close) {
      var enx = list.filter(function (x) { return x.kind === "earnings" && x.upcoming; }).map(function (x) { return x.date; }).sort()[0] || null;
      window.NoiseZone.mount($("noisezone"), ch, window.EventChart.rangeFor(ch, enx));
    }
    earnStrip(list, ch);
    coneCard(chartBox.__cone, b);
    $("legend-btn").addEventListener("click", function () { var lg = $("legend"); lg.hidden = !lg.hidden; $("legend-btn").setAttribute("aria-expanded", String(!lg.hidden)); });
    $("legend").textContent = "Line = close. Shapes = dated events (hollow = ahead). Band = 5-session swing from recent volatility, widened to match how often past bands held. Dashed lines = the guess's own big-move size. Launches and keynotes are context pins. Direction is 50/50.";
    var first = list.filter(function (a) { return a.upcoming && a.kind !== "opex"; })[0] || list.filter(function (a) { return a.upcoming; })[0] || list[list.length - 1];
    if (first) select(first, ch);
    else $("chart-detail").appendChild(A.el("p", "ev-thin", "Nothing dated to show."));
    whyList(list, ch, c);
    doorsPanel(list);
    context(c);
    if (c) {
      $("ev-evidence").addEventListener("click", function () { evidence(c); });
      $("sheet-close").addEventListener("click", function () { $("sheet").close(); });
    } else {
      $("ev-evidence").hidden = true;
    }
  }

  window.Snapshot.fetch()
    .then(function (r) { if (r.status === 404) return null; if (!r.ok) throw new Error("status " + r.status); return r.json(); })
    .then(function (d) {
      doc = d;
      var cards = d && d.today && d.today.cards ? d.today.cards : [];
      if (!d || !cards.length) {
        $("state-msg").textContent = ticker ? "" : "The board has not been pushed yet.";
        if (!ticker) return;
        // still show the page: the Stock Desk card below may exist even without a board
        $("ev").hidden = false; $("ev-title").textContent = ticker; $("chart").appendChild(A.el("p", "ev-thin", "No board is stored yet, so no chart or events."));
        $("ev-evidence").hidden = true;
        return;
      }
      $("state-msg").textContent = "";
      if (window.Shell) window.Shell.setTickers(cards.map(function (c) { return c.ticker; }));
      if (ticker) stockView(ticker); else picker(cards);
    })
    .catch(function () { $("state-msg").textContent = "Could not load the board."; });
}());
