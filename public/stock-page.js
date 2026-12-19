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
  var A = window.Anchors;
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

  function chip(t, cards) {
    var a = el("a", "sk-chip", t);
    a.href = "/stock/" + encodeURIComponent(t);
    var c = (cards || []).filter(function (x) { return x.ticker === t; })[0];
    if (c && c.price) a.appendChild(el("span", null, String(c.price.close)));
    return a;
  }

  function picker(cards) {
    $("pick").hidden = false;
    var r = recent().filter(function (t) { return cards.some(function (c) { return c.ticker === t; }); });
    var rb = $("recent"); rb.textContent = "";
    if (r.length) {
      rb.appendChild(el("h2", "sk-h", "Last viewed"));
      var row = el("div", "sk-chips");
      r.forEach(function (t) { row.appendChild(chip(t, cards)); });
      rb.appendChild(row);
    }
    var box = $("all"); box.textContent = "";
    box.appendChild(el("h2", "sk-h", "All " + cards.length + " AI stocks"));
    var grid = el("div", "sk-chips");
    cards.map(function (c) { return c.ticker; }).sort().forEach(function (t) { grid.appendChild(chip(t, cards)); });
    box.appendChild(grid);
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
  function signed(x) { return (x >= 0 ? "+" : "") + x.toFixed(1) + "%"; }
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
        list.push({ key: "opex:" + d, kind: "opex", date: d, upcoming: d >= today, title: "Options expiry (monthly)", rule: true });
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
        out.push("Company reported." + (sp == null ? "" : " Result was " + Math.abs(sp) + "% " + (sp >= 0 ? "above" : "below") + " what was expected."));
        if (mv != null) out.push("The stock moved " + signed(mv) + " that day.");
      } else {
        var am = avgEarningsMove(ch);
        if (am) out.push("The last " + am.n + " reports in this chart moved the stock " + am.avg.toFixed(1) + "% on average.");
      }
    } else if (a.kind === "macro") {
      if (mv != null) out.push("The stock moved " + signed(mv) + " that day. Macro dates hit the whole market, not just this stock.");
      else if (a.upcoming) out.push("Hits the whole market, not just this stock.");
    } else if (a.kind === "filing" && a.ev) {
      out.push(A.newsName(a.ev.tier) + (mv != null ? ". Stock " + signed(mv) + " that day" : "") + (a.ev.x != null ? " (" + Math.abs(a.ev.x).toFixed(1) + "× usual)." : "."));
      var cx = a.ev.context || {};
      if (cx.volume_x != null) out.push("Trading was " + cx.volume_x + "x busier than normal.");
    } else if (a.kind === "speaker" && a.spk) {
      out.push(a.spk.kind.replace(/_/g, " ") + ". Market-moving: " + A.powerName(a.spk.power) + " (our judgement, not measured). " + (a.spk.track === "too few cases" ? "Too few past cases to say how the stock reacts." : ""));
    } else if (a.kind === "opex") {
      out.push("Monthly options expiry (third Friday). A calendar rule, not from a data feed. Lots of options settle this day, so trading can be busier.");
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
    plainLines(a, ch).forEach(function (l) { if (l) box.appendChild(A.el("p", null, l)); });
    if (a.cal) { var bars = A.doorsBars(a.cal); if (bars) box.appendChild(bars); }
    var src = a.cal ? "Source: " + a.cal.source + (a.cal.manual ? " (typed from desk notes)" : "") : a.spk ? "Source: " + a.spk.source : a.ev ? "Source: SEC filing, read and labelled" : a.rule ? "Source: calendar rule" : "Source: stored price and calendar data";
    box.appendChild(A.el("p", "an-src", src));
    if (!onChart) box.appendChild(A.el("p", "an-src", "This date is off the edge of the chart, so it shows here only."));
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
    box.appendChild(A.el("h2", "an-h", "Last " + cells.length + " earnings moves"));
    var row = A.el("div", "ec-eq");
    cells.forEach(function (x) { var d = A.el("div", x.m >= 0 ? "up" : "dn", (x.m >= 0 ? "▲ " : "▼ ") + signed(x.m)); d.appendChild(A.el("small", null, A.short(x.d))); row.appendChild(d); });
    box.appendChild(row);
    box.appendChild(A.el("p", "an-note", "Close the day before the report to the close the day after."));
  }
  /* Did past swing bands hold? Learned on the first 70% of history, scored on the last 30% */
  function coneCard(cone, b) {
    var box = $("conecheck"); box.textContent = ""; box.hidden = false;
    box.appendChild(A.el("h2", "an-h", "How well has the swing band held?"));
    if (!cone || !cone.enough) { box.appendChild(A.el("p", "ev-thin", "Too few past cases to grade this band" + (cone ? " (" + cone.n + " windows, need 30)." : "."))); return; }
    var p1 = A.el("p", "an-line");
    p1.appendChild(A.el("b", null, Math.round(cone.calCoverage * 100) + "%"));
    p1.appendChild(document.createTextNode(" of the last " + cone.nTest + " five-session moves ended inside the band (target " + Math.round(cone.target * 100) + "%). A plain volatility band held " + Math.round(cone.rawCoverage * 100) + "%, so the band is widened ×" + cone.k.toFixed(2) + "."));
    box.appendChild(p1);
    var bar = A.el("div", "tdy-meter"); bar.setAttribute("role", "img"); bar.setAttribute("aria-label", "Band held " + Math.round(cone.calCoverage * 100) + " percent, target " + Math.round(cone.target * 100));
    var f = A.el("span", "tdy-fill"); f.style.width = Math.round(cone.calCoverage * 100) + "%"; bar.appendChild(f);
    var u = A.el("span", "tdy-base"); u.style.left = Math.round(cone.target * 100) + "%"; bar.appendChild(u); box.appendChild(bar);
    if (cone.bigShare != null && b && b.base_rate != null) box.appendChild(A.el("p", "an-line", "Raw moves past the big-move line: " + Math.round(cone.bigShare * 100) + "% of those windows (we call " + Math.round(b.base_rate * 100) + "% usual; this uses raw moves, not market-relative)."));
    box.appendChild(A.el("p", "an-note", "Windows overlap: about " + cone.indep + " independent ones in " + cone.n + ". Widening is learned on older windows and scored on newer ones, so it is not marked on its own homework. A rough check, not proof."));
  }

  function stockView(t) {
    var cards = (doc.today && doc.today.cards) || [];
    var c = cards.filter(function (x) { return x.ticker === t; })[0] || null;
    var ch = doc.charts && doc.charts[t];
    document.title = "Ledger — " + t;
    remember(t);
    $("ev").hidden = false;
    $("ev-title").textContent = t;
    $("ev-px").textContent = c && c.price ? "Close of " + c.price.date + " · Calgary time" : "no price file";
    var pr = $("ev-price"); pr.textContent = "";
    if (c && c.price) {
      pr.appendChild(document.createTextNode("$" + c.price.close));
      if (ch && ch.close && ch.close.length > 1) {
        var n = ch.close.length, a0 = ch.close[n - 2], b0 = ch.close[n - 1];
        if (a0 != null && b0 != null) { var chg = (b0 / a0 - 1) * 100; pr.appendChild(A.el("span", "sk-chg " + (chg >= 0 ? "up" : "dn"), (chg >= 0 ? "▲ " : "▼ ") + Math.abs(chg).toFixed(1) + "%")); }
      }
    }
    var big = $("ev-big"); big.textContent = "";
    var b = c && c.big_move;
    if (b && b.p_big != null) {
      var ri = A.ratioInfo(b);
      var row = A.el("div", "sk-verdict");
      var lhs = A.el("div");
      var bnum = A.el("span", "sk-bignum"); A.countUp(bnum, b.p_big * 100, function (v) { return Math.round(v) + "%"; }); lhs.appendChild(bnum);
      lhs.appendChild(A.el("span", "sk-biglbl", " big-move chance, next 5 sessions (usual " + pct(b.base_rate) + ")"));
      row.appendChild(lhs);
      if (ri) row.appendChild(A.el("span", "an-pill " + ri.cls, ri.text));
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
      info.appendChild(A.el("p", "an-note", "A big move = a bigger swing than usual, up or down. Made " + b.made_at + " from the close of " + b.feature_date + (b.before_bell ? " (before the bell)." : " (after the bell, so it is not scored).")));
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
      drew = window.EventChart.mount(chartBox, ch, { ticker: t, narrow: narrow, anchors: list, onAnchor: function (a) { select(a, ch); }, thr: b && b.thr != null ? b.thr : null, fear: T0.vix_history || null, bench: bn, insiders: (T0.insiders && T0.insiders[t]) || null });
    }
    if (!drew) chartBox.appendChild(A.el("p", "ev-thin", "No price chart is stored for " + t + "."));
    buildStrip(list, ch);
    nextUp(list, ch);
    rangeBar(ch, c);
    earnStrip(list, ch);
    coneCard(chartBox.__cone, b);
    $("legend-btn").addEventListener("click", function () { var lg = $("legend"); lg.hidden = !lg.hidden; $("legend-btn").setAttribute("aria-expanded", String(!lg.hidden)); });
    $("legend").textContent = "Line = closing price. Dots = dated events (hollow = still ahead). Shaded band = a normal 5-session swing from the stock's own recent volatility, adjusted by how often past bands held; dashed lines = this guess's own big-move size. Product launches and keynotes are context pins, not predictors. Direction is 50/50.";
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

  fetch("/api/events", { headers: { Accept: "application/json" }, credentials: "same-origin" })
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
