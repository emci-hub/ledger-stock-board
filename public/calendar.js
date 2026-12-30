/* Key dates board: reads doc.structure.calendar from /api/events. Same colours, tags and wording as the stock page (anchors.js).
   Display only: it never picks a door and never states a trade. Text is set with textContent only. */
(function () {
  "use strict";
  var A = window.Anchors;
  function $(id) { return document.getElementById(id); }
  var el = A.el;
  var STATE_CLS = { wait: "wait", good: "good", bad: "bad" };
  var priceByTicker = {}; // ticker -> last close, from the Today snapshot cards (for dollar ranges)
  var ivByTicker = {};      // ticker -> options_gauges, from the Today snapshot cards
  var kindFilter = "all";
  var query = "";

  function dateBlock(i) {
    var p = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(i.lands));
    var w = el("div", "cal-date");
    w.appendChild(el("b", null, p ? String(+p[3]) : "?"));
    w.appendChild(el("span", null, A.short(i.lands).split(" ")[0]));
    return w;
  }

  /* tight card: [date block] [ticker + title] [options +/- pill + type badge]. Source, doors and state open on tap. */
  function row(i, showTicker) {
    var kind = A.kindOf(i.label);
    var r = el("div", "cal-row " + A.KINDS[kind].cls);
    r.tabIndex = 0; r.setAttribute("role", "button"); r.setAttribute("aria-expanded", "false");
    r.appendChild(dateBlock(i));
    var what = el("div", "cal-what");
    var head = el("div", "cal-head");
    if (showTicker) { var ta = el("a", "cal-tka", i.ticker); ta.href = "/stock/" + encodeURIComponent(i.ticker); ta.addEventListener("click", function (e) { e.stopPropagation(); }); head.appendChild(ta); }
    head.appendChild(el("span", "lbl", i.label));
    what.appendChild(head);
    if (i.also && i.also.length) what.appendChild(el("p", "cal-also", "Also moves: " + i.also.join(", ")));
    what.appendChild(el("p", "cal-when", (i.date_end ? "period to " + A.short(i.date_end) : A.inWords(i.days_away)) + (i.approx ? " (approx)" : "") + " · " + A.KINDS[kind].sub));
    r.appendChild(what);
    var side = el("div", "cal-side");
    if (i.implied_pct != null) {
      var dr = A.dollarRange(priceByTicker[i.ticker], i.implied_pct);
      var pm = el("span", "cal-pm", dr ? dr.text : "±" + i.implied_pct.toFixed(1) + "%");
      if (dr) pm.appendChild(el("small", null, "±" + i.implied_pct.toFixed(1) + "% from the last close"));
      if (i.implied_to) pm.appendChild(el("small", null, "priced to " + A.short(i.implied_to)));
      side.appendChild(pm);
    }
    var ivg = ivByTicker[i.ticker];
    if (ivg && window.IvCoupon) {
      var rd = window.IvCoupon.read(ivg); var ip = window.IvCoupon.pill(rd); ip.className += " ivc-cal"; ip.title = rd.sub; if (rd.rank != null) ip.textContent = rd.words + " \u00B7 " + Math.round(rd.rank);
      if (window.Receipts && rd.rank != null) window.Receipts.attach(ip, { ticker: i.ticker, topic: "iv", rank: rd.rank });
      side.appendChild(ip);
    }
    side.appendChild(A.tag(kind));
    var rtopic = window.Receipts && window.Receipts.topicForEvent(i.label);
    if (rtopic) { var rcb = el("button", "cal-chip rc-calbtn", "Past " + window.Receipts.callLabel(rtopic)); rcb.type = "button"; window.Receipts.attach(rcb, { ticker: i.ticker, topic: rtopic }); side.appendChild(rcb); }
    r.appendChild(side);
    var more = el("div", "cal-more"); more.hidden = true;
    var built = false;
    function toggle() {
      if (!built) {
        built = true;
        var meta = el("div", "cal-meta");
        meta.appendChild(el("span", "cal-chip " + (STATE_CLS[i.state] || ""), A.stateName(i.state)));
        if (i.manual) meta.appendChild(el("span", "cal-chip manual", "manual"));
        more.appendChild(meta);
        more.appendChild(el("p", "cal-when", i.when_text || ""));
        var bars = A.doorsBars(i);
        if (bars) more.appendChild(bars); else more.appendChild(el("p", "cal-doors", A.doorsText(i)));
        more.appendChild(el("p", "cal-src", "Source: " + i.source));
      }
      more.hidden = !more.hidden; r.setAttribute("aria-expanded", String(!more.hidden));
    }
    r.addEventListener("click", toggle);
    r.addEventListener("keydown", function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggle(); } });
    var wrap = el("div", "cal-card"); wrap.dataset.day = String(i.lands).slice(0, 10); wrap.dataset.tk = i.ticker; wrap.dataset.lbl = i.label; wrap.appendChild(r); wrap.appendChild(more);
    return wrap;
  }

  /* "At a glance": one cell per day for the next 2 weeks. Heat = how many dated items land that day (a count, not a forecast). Tap a day to jump to it. */
  var DOW = ["S", "M", "T", "W", "T", "F", "S"];
  function heatStrip(items) {
    var span = Math.min(14, maxDays === 99999 ? 14 : maxDays), today = A.todayCalgary(), wrap = el("div", "cal-heat"), byDay = {};
    wrap.appendChild(el("p", "cal-heatcap", "Next " + (span >= 14 ? "2 weeks" : span + " days") + " at a glance · dated items per day"));
    wrap.setAttribute("role", "group"); wrap.setAttribute("aria-label", "Dated items per day, next " + span + " days");
    items.forEach(function (i) { var d = String(i.lands).slice(0, 10); (byDay[d] = byDay[d] || []).push(i); });
    var any = false;
    for (var n = 0; n <= span; n++) {
      var d = new Date(new Date(today + "T12:00:00Z").getTime() + n * 86400000), iso = d.toISOString().slice(0, 10), list = byDay[iso] || [];
      if (list.length) any = true;
      var cell = el("button", "cal-hc h" + Math.min(3, list.length)); cell.type = "button";
      var mx = list.reduce(function (m, i) { return i.implied_pct != null && i.implied_pct > m ? i.implied_pct : m; }, 0);
      cell.setAttribute("aria-label", A.short(iso) + ": " + list.length + " dated " + (list.length === 1 ? "item" : "items") + (mx ? ", largest options-implied move ±" + mx.toFixed(1) + "%" : ""));
      cell.appendChild(el("small", null, DOW[d.getUTCDay()]));
      cell.appendChild(el("b", null, String(d.getUTCDate())));
      cell.appendChild(el("i", null, list.length ? String(list.length) : ""));
      cell.addEventListener("click", function (day) { return function () { var t = document.querySelector('.cal-card[data-day="' + day + '"]'); if (t) t.scrollIntoView({ block: "center" }); }; }(iso));
      wrap.appendChild(cell);
    }
    return any ? wrap : null;
  }

  /* the snapshot's "days away" was fixed when it was built; recompute from the dates every time the page opens (Calgary today) */
  function live(cal) {
    var today = A.todayCalgary();
    function fix(i) {
      var d = A.daysBetween(today, String(i.lands).slice(0, 10));
      if (i.date_end && d <= 0 && A.daysBetween(today, String(i.date_end).slice(0, 10)) >= 0) d = 0;
      i.days_away = d;
    }
    var seen = [];
    function once(i) { if (seen.indexOf(i) < 0) { seen.push(i); fix(i); } }
    (cal.all || []).forEach(once);
    Object.keys(cal.by_ticker || {}).forEach(function (t) {
      var b = cal.by_ticker[t];
      (b.items || []).forEach(once);
      if (b.next) once(b.next);
    });
  }


  /* ---------- bigger views: month grid + stocks-by-days map. Same shapes and colours as everywhere; facts only, no direction. ---------- */
  var ctx = { rank: null, doc: null, layers: { swing: true, volume: true, insiders: true, stack: true } };
  function isoPlus(base, n) { return new Date(new Date(base + "T12:00:00Z").getTime() + n * 86400000).toISOString().slice(0, 10); }
  function shape(kind) { var k = A.KINDS[kind] || A.KINDS.other, sp = el("span", "an-sh " + k.cls); sp.setAttribute("aria-hidden", "true"); return sp; }
  function jump(day, tk, lbl) {
    var q = '.cal-card[data-day="' + day + '"]' + (tk ? '[data-tk="' + tk + '"]' : ""), n = document.querySelector(q) || document.querySelector('.cal-card[data-day="' + day + '"]');
    if (n) { n.scrollIntoView({ block: "center" }); var r = n.querySelector(".cal-row"); if (r && r.getAttribute("aria-expanded") !== "true") r.click(); }
  }

  function monthGrid(items) {
    var today = A.todayCalgary(), y = +today.slice(0, 4), m = +today.slice(5, 7) - 1, wrap = el("div", "cal-months");
    var by = {};
    items.forEach(function (i) { var d = String(i.lands).slice(0, 10); (by[d] = by[d] || []).push(i); });
    Object.keys(by).forEach(function (d) { by[d].sort(function (a, b) { return (a.news ? 1 : 0) - (b.news ? 1 : 0); }); });   // dated items first, news dots after
    var months = [[y, m]];
    var nm = m === 11 ? [y + 1, 0] : [y, m + 1], key = nm[0] + "-" + String(nm[1] + 1).padStart(2, "0");
    if (Object.keys(by).some(function (d) { return d.slice(0, 7) === key; }) && +today.slice(8) >= 12) months.push(nm);
    months.forEach(function (ym) {
      var first = new Date(Date.UTC(ym[0], ym[1], 1, 12)), last = new Date(Date.UTC(ym[0], ym[1] + 1, 0, 12)).getUTCDate(), sec = el("section", "cal-month");
      sec.appendChild(el("h2", "an-h", new Intl.DateTimeFormat("en-CA", { month: "long", year: "numeric", timeZone: "UTC" }).format(first)));
      var g = el("div", "cal-mgrid"); g.setAttribute("role", "grid");
      DOW.forEach(function (d) { g.appendChild(el("div", "cal-mh", d)); });
      for (var b = 0; b < first.getUTCDay(); b++) g.appendChild(el("div", "cal-mc blank"));
      for (var d = 1; d <= last; d++) {
        var iso = ym[0] + "-" + String(ym[1] + 1).padStart(2, "0") + "-" + String(d).padStart(2, "0"), list = by[iso] || [], past = iso < today;
        var c = el("button", "cal-mc h" + Math.min(3, list.length) + (past ? " past" : "") + (iso === today ? " now" : "")); c.type = "button";
        c.setAttribute("aria-label", A.short(iso) + ": " + (list.length ? list.map(function (i) { return i.ticker + " " + i.label; }).join("; ") : "nothing dated"));
        c.appendChild(el("b", null, String(d)));
        list.slice(0, 3).forEach(function (i) { var l = el("span", "cal-mi"); l.appendChild(shape(A.kindOf(i.label))); l.appendChild(document.createTextNode(i.ticker)); c.appendChild(l); });
        if (list.length > 3) c.appendChild(el("span", "cal-mi more", "+" + (list.length - 3)));
        if (list.length) c.addEventListener("click", function (day, tk) { return function () { jump(day, list.length === 1 ? tk : null); }; }(iso, list[0].ticker));
        g.appendChild(c);
      }
      sec.appendChild(g); wrap.appendChild(sec);
    });
    var lg = el("p", "cal-legend");
    ["earnings", "macro", "opex", "speaker", "filing", "policy", "news"].forEach(function (k) { var s = el("span", "cal-lg"); s.appendChild(shape(k)); s.appendChild(document.createTextNode(" " + A.KINDS[k].label)); lg.appendChild(s); });
    lg.appendChild(document.createTextNode(" · deeper blue = more dated items that day"));
    wrap.appendChild(lg);
    return wrap;
  }

  /* stocks down the side (hot spots first), days across: 7 sessions back to 21 days ahead. Past columns show busy volume and insider sales; future columns show dated items. */
  function heatMap(items, tickers) {
    var today = A.todayCalgary(), BACK = 7, AHEAD = 21, doc = ctx.doc, charts = (doc && doc.charts) || {}, ins = (doc && doc.today && doc.today.insiders) || {};
    var days = []; for (var n = -BACK; n <= AHEAD; n++) days.push(isoPlus(today, n));
    var by = {}; items.forEach(function (i) { var d = String(i.lands).slice(0, 10); ((by[i.ticker] = by[i.ticker] || {})[d] = (by[i.ticker][d] || [])).push(i); });
    var rows = tickers.filter(function (t) { return by[t] || (ctx.rank && ctx.rank.by[t] && ctx.rank.by[t].hot); });
    var hotN = function (t) { return ctx.rank && ctx.rank.by[t] ? ctx.rank.by[t].n : 0; };
    var firstD = function (t) { return by[t] ? Object.keys(by[t]).sort()[0] : "9999"; };
    rows.sort(function (a, b) { return hotN(b) - hotN(a) || (firstD(a) === firstD(b) ? 0 : firstD(a) < firstD(b) ? -1 : 1) || (a < b ? -1 : 1); });
    var box = el("section", "cal-hm-wrap");
    box.appendChild(el("h2", "an-h", "Who has what: last week and next 3 weeks (hot spots first)"));
    var tg = el("div", "cal-tog");
    [["swing", "Priced swing shading"], ["volume", "Busy volume"], ["insiders", "Insider sales"], ["stack", "Stacked dates"]].forEach(function (l) {
      var lab = el("label"), cb = el("input"); cb.type = "checkbox"; cb.checked = ctx.layers[l[0]];
      cb.addEventListener("change", function () { ctx.layers[l[0]] = cb.checked; ctx.redraw(); });
      lab.appendChild(cb); lab.appendChild(document.createTextNode(" " + l[1])); tg.appendChild(lab);
    });
    box.appendChild(tg);
    if (!rows.length) { box.appendChild(el("p", "ev-thin", "Nothing dated for these stocks in this window.")); return box; }
    var sc = el("div", "cal-hm-scroll"), g = el("div", "cal-hm"); g.style.gridTemplateColumns = "64px repeat(" + days.length + ", minmax(34px, 1fr))";
    g.appendChild(el("span"));
    days.forEach(function (d) { var h = el("small", d === today ? "now" : (d < today ? "past" : ""), String(+d.slice(8))); h.title = A.short(d); g.appendChild(h); });
    rows.forEach(function (t) {
      var f = ctx.rank && ctx.rank.by[t], ch = charts[t], a = el("a", "cal-hr", (f && f.hot ? "\uD83D\uDD25 " : "") + t); a.href = "/stock/" + encodeURIComponent(t); g.appendChild(a);
      var stack = Object.keys(by[t] || {}).sort();
      days.forEach(function (d, di) {
        var list = (by[t] || {})[d] || [], c;
        if (d < today) {
          var idx = ch && ch.dates ? ch.dates.indexOf(d) : -1, busy = ctx.layers.volume && idx >= 0 && ch.vol && ch.vol[idx] != null && ch.vol[idx] >= window.Hot.RULES.volumeX;
          var sold = ctx.layers.insiders && (ins[t] || []).some(function (r) { return r.date === d && (r.kind === "sale" || r.kind === "plan_sale"); });
          c = el("i", "cal-hc2 past" + (busy || sold ? " mark" : ""));
          if (busy) { var v = el("span", "vol", "\u25CF"); v.title = "Busy volume " + ch.vol[idx].toFixed(1) + "x normal"; c.appendChild(v); }
          if (sold) { var sl = el("span", "ins", "\u25BD"); sl.title = "Insider sale (Form 4)"; c.appendChild(sl); }
          c.setAttribute("aria-label", t + " " + A.short(d) + (busy ? ", busy volume" : "") + (sold ? ", insider sale" : ""));
          g.appendChild(c); return;
        }
        if (!list.length) { g.appendChild(el("i", "cal-hc2 z")); return; }
        var k = A.kindOf(list[0].label), pm = list.reduce(function (m, i) { return i.implied_pct != null && i.implied_pct > m ? i.implied_pct : m; }, 0);
        c = el("button", "cal-hc2 " + A.KINDS[k].cls); c.type = "button";
        if (ctx.layers.swing && pm) c.style.background = "color-mix(in srgb, var(--kc) " + Math.round(Math.min(60, 12 + pm * 4)) + "%, #0b111e)";
        if (ctx.layers.stack) { var near = stack.filter(function (x) { return Math.abs(A.daysBetween(x, d)) < 7; }); if (near.length >= 2) c.classList.add("stacked"); }
        c.appendChild(shape(k));
        if (pm) c.appendChild(el("em", null, "\u00B1" + pm.toFixed(1)));
        if (list.length > 1) c.appendChild(el("em", "n", "+" + (list.length - 1)));
        c.setAttribute("aria-label", t + " " + A.short(d) + ": " + list.map(function (i) { return i.label + (i.implied_pct != null ? ", priced swing plus or minus " + i.implied_pct.toFixed(1) + " percent" + (i.implied_to ? " to " + A.short(i.implied_to) : "") : ""); }).join("; "));
        c.addEventListener("click", function () { jump(d, t); });
        g.appendChild(c);
      });
    });
    sc.appendChild(g); box.appendChild(sc);
    var lg = el("p", "cal-legend");
    lg.appendChild(document.createTextNode("Shape = date type. \u00B1% = swing priced by options to the next expiry, not the date's own move. \u25CF busy volume, \u25BD insider sale (planned or not, Form 4), outline = 2+ dates within a week. Empty = nothing dated."));
    box.appendChild(lg);
    return box;
  }

  var AS = window.AiStack, cstate = { cat: "all" };
  var RANGES = [["1W", 7], ["2W", 14], ["30D", 30], ["All", 99999]];
  var maxDays = 99999;
  function bucket(i) {
    var d = i.days_away;
    if (d <= 7) return "This week";
    if (d <= 14) return "Next week";
    if (d <= 30) return "Rest of 30 days";
    return "Later";
  }

  /* one short line on the closed "Filters" row, so a phone shows the choice without four stacked rows */
  var KIND_NAMES = { all: "All dates", earnings: "Earnings", macro: "Macro", opex: "OPEX", speaker: "Speakers", filing: "Filings", policy: "Policy" };
  function filterSummary(onlyWatch) {
    var r = RANGES.filter(function (x) { return x[1] === maxDays; })[0];
    var c = cstate.cat === "all" ? "All stacks" : cstate.cat === "stars" ? "Starred" : (AS.cat(cstate.cat) || {}).name;
    var t = $("fsum");
    if (t) t.textContent = [r ? r[0] : "All", c, KIND_NAMES[kindFilter] || "All dates"].concat(onlyWatch ? ["My stocks"] : []).join(" \u00B7 ");
  }

  function render(cal) {
    var onlyWatch = $("only-watch").checked; ctx.redraw = function () { render(cal); };
    var view = document.querySelector("input[name=view]:checked").value;
    /* "My stocks only" = the stocks starred in this browser; with none starred it falls back to the old default list from the board */
    var stars = AS.getStars(), watch = {};
    (stars.length ? stars : (cal.watch || [])).forEach(function (t) { watch[t] = true; });
    $("watch-lbl").textContent = stars.length ? "\u2605 My " + stars.length + " starred only" : "My " + (cal.watch || []).length + " only (default list; star stocks to choose your own)";
    var box = $("cal"), warn = $("warn");
    box.textContent = ""; warn.textContent = "";
    filterSummary(onlyWatch);
    var tickers = Object.keys(cal.by_ticker || {}).filter(function (t) { return (!onlyWatch || watch[t]) && AS.passesCat(t, cstate.cat) && (!query || t.indexOf(query) >= 0); });
    tickers.forEach(function (t) {
      (cal.by_ticker[t].clusters || []).forEach(function (c) { warn.appendChild(el("div", "cal-warn", t + ": several dates close together (" + c.labels.join("; ") + "). Expect a bigger-than-usual stretch, direction unknown.")); });
    });
    var keep = function (i) { return (kindFilter === "all" || A.kindOf(i.label) === kindFilter) && i.days_away >= 0 && i.days_away <= maxDays; };
    if (!tickers.length) {
      if (cstate.cat === "stars" && !AS.getStars().length) box.appendChild(AS.starterNote(function () { render(cal); }));
      else box.appendChild(el("p", "ev-thin", "Nothing dated for this list yet."));
      return;
    }
    var big = $("big"); big.textContent = "";
    var wide = A.collapseRepeats(cal.all || []).filter(function (i) { return tickers.indexOf(i.ticker) >= 0 && i.days_away >= 0 && (kindFilter === "all" || A.kindOf(i.label) === kindFilter); });
    var hl = (ctx.doc && ctx.doc.today && ctx.doc.today.headlines) || {}, nitems = [], t0 = A.todayCalgary();
    tickers.forEach(function (t) { var seen = {}; (hl[t] || []).forEach(function (h) { var da = A.daysBetween(t0, h.date); if (da >= -14 && da <= 3 && !seen[h.date]) { seen[h.date] = 1; nitems.push({ ticker: t, lands: h.date, label: "News: " + h.title, days_away: da, news: true }); } }); });
    big.appendChild(monthGrid(wide.concat(nitems))); big.appendChild(heatMap(wide, tickers));
    if (view === "all") {
      var all = A.collapseRepeats(cal.all || []).filter(function (i) { return tickers.indexOf(i.ticker) >= 0 && keep(i); });
      if (!all.length) { box.appendChild(el("p", "ev-thin", "Nothing dated in this window.")); return; }
      var last = "", hs = heatStrip(all);
      if (hs) box.appendChild(hs);
      all.forEach(function (i) {
        var b = bucket(i);
        if (b !== last) { box.appendChild(el("h2", "cal-day", b)); last = b; }
        box.appendChild(row(i, true));
      });
    } else {
      tickers.sort(function (a, b) { return cal.by_ticker[a].next.lands < cal.by_ticker[b].next.lands ? -1 : 1; }).forEach(function (t) {
        var items = cal.by_ticker[t].items.filter(keep);
        if (!items.length) return;
        var n = cal.by_ticker[t].next;
        var h = el("h2", "cal-stock");
        var a = el("a", "cal-tka", t); a.href = "/stock/" + encodeURIComponent(t);
        h.appendChild(a);
        var tbd = AS.badge(t); if (tbd) { h.appendChild(document.createTextNode(" ")); h.appendChild(tbd); }
        h.appendChild(AS.starButton(t));
        h.appendChild(document.createTextNode(" \u00B7 next is " + n.label + ", " + (n.days_away === 0 ? "today" : A.inWords(n.days_away))));
        box.appendChild(h);
        items.forEach(function (i) { box.appendChild(row(i, false)); });
      });
    }
  }

  function pills(go) {
    var box = $("kinds"); box.textContent = "";
    [["all", "All"], ["earnings", "Earnings"], ["macro", "Macro"], ["opex", "OPEX"], ["speaker", "Speakers"], ["filing", "Filings"], ["policy", "Policy"]].forEach(function (f) {
      var b = el("button", "tdy-pill", f[1]);
      b.type = "button";
      b.setAttribute("aria-pressed", kindFilter === f[0] ? "true" : "false");
      b.addEventListener("click", function () { kindFilter = f[0]; pills(go); go(); });
      box.appendChild(b);
    });
  }

  function rangePills(go) {
    var box = $("ranges"); box.textContent = "";
    RANGES.forEach(function (f) {
      var b = el("button", "tdy-pill", f[0]);
      b.type = "button";
      b.setAttribute("aria-pressed", maxDays === f[1] ? "true" : "false");
      b.addEventListener("click", function () { maxDays = f[1]; rangePills(go); go(); });
      box.appendChild(b);
    });
  }

  window.Snapshot.fetch()
    .then(function (r) { return r.status === 404 ? null : r.json(); })
    .then(function (doc) {
      var cal = doc && doc.structure && doc.structure.calendar;
      if (!doc) { $("state-msg").textContent = "No snapshot yet: the first one has not been pushed."; return; }
      if (!cal || cal.error) { $("state-msg").textContent = cal && cal.error ? "The calendar could not be built: " + cal.error : "No key-dates board in the latest snapshot yet."; return; }
      $("state-msg").textContent = "";
      $("asof").textContent = "Updated " + A.mt(/[zZ]|[+-]\d\d:?\d\d$/.test(String(doc.structure.made_at || "")) ? doc.structure.made_at : String(doc.structure.made_at || "") + "Z");
      $("ctl").hidden = false;
      live(cal);
      ctx.doc = doc;
      var cards = doc.today && doc.today.cards || [];
      cards.forEach(function (c) { if (c.options_gauges) ivByTicker[c.ticker] = c.options_gauges; if (c.price && c.price.close > 0) priceByTicker[c.ticker] = c.price.close; });
      var etfs = doc.today && doc.today.iv_etfs || {};
      Object.keys(etfs).forEach(function (k) { ivByTicker[k] = { iv_rank: etfs[k] }; });
      ctx.rank = window.Hot.rank(cards, doc.charts || {}, A.todayCalgary(), A.daysBetween);
      if (window.matchMedia && window.matchMedia("(max-width: 640px)").matches) $("filters").open = false;
      var go = function () { render(cal); };
      AS.catPills($("cats"), cstate, go);
      document.addEventListener("stars:change", go);
      pills(go);
      rangePills(go);
      if (window.Shell) window.Shell.setTickers(Object.keys(cal.by_ticker || {}));
      document.addEventListener("shell:search", function (e) { query = e.detail || ""; go(); });
      if (window.Shell && window.Shell.searchValue()) query = window.Shell.searchValue();
      $("only-watch").addEventListener("change", go);
      Array.prototype.forEach.call(document.querySelectorAll("input[name=view]"), function (x) { x.addEventListener("change", go); });
      var n = $("notes");
      var lg = el("div", "cal-legend"); lg.setAttribute("aria-label", "Options price legend");
      lg.appendChild(el("b", null, "Options price: "));
      [["cheap", "Cheap", "under 30"], ["fair", "Fair", "30 to 50"], ["expensive", "Expensive", "over 50"]].forEach(function (x) {
        var s2 = el("span", "cal-legend-i"); s2.appendChild(el("span", "ivc-pill ivc-" + x[0], x[1])); s2.appendChild(document.createTextNode(" " + x[2])); lg.appendChild(s2);
      });
      lg.appendChild(el("small", null, " Number = 6m IV Rank, 0 to 100: how pricey options are against the past 6 months."));
      n.appendChild(lg);
      n.appendChild(el("p", "cal-coach", "Earnings dates move one company. Macro dates (inflation, Fed, option expiry) can move every stock at once, so they show once with an \u201Calso moves\u201D list."));
      (cal.rules || []).forEach(function (t) { n.appendChild(el("p", "ev-thin", t)); });
      go();
    })
    .catch(function () { $("state-msg").textContent = "Could not load the calendar."; });
})();
