/* Today board. Reads /api/events (doc.today). Every value is set with textContent (nothing from the data is parsed as HTML).
   Only what the tests earned is shown as a number; anything missing is said to be missing.
   Card = price, big-move meter, Direction, next event. Everything else opens on the stock page or the detail pane. */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function pct(x, d) { return x == null ? "n/a" : (x * 100).toFixed(d == null ? 1 : d) + "%"; }
  function sgn(x, d) { return x == null ? "n/a" : (x >= 0 ? "+" : "") + (x * 100).toFixed(d == null ? 2 : d) + "%"; }

  /* Weekdays between a date and today in Calgary; more than one behind = STALE. Holidays are unknown here, so it errs toward showing the badge. */
  function weekdaysBehind(iso) {
    var today = new Intl.DateTimeFormat("en-CA", { timeZone: "America/Edmonton" }).format(new Date());
    var d = new Date(iso + "T12:00:00Z"), end = new Date(today + "T12:00:00Z"), n = 0;
    if (isNaN(d) || isNaN(end)) return null;
    while (d < end) { d = new Date(d.getTime() + 86400000); var w = d.getUTCDay(); if (w !== 0 && w !== 6) n += 1; }
    return n;
  }

  var T = null, DOC = null;
  var wide = window.matchMedia ? window.matchMedia("(min-width: 1100px)") : { matches: false };
  var state = { filter: "all", query: "", selected: null, cat: "all" };
  var AS = window.AiStack;
  var WM = null;   // WhyMoved, built once the helpers are loaded
  function wm() {
    return WM || (WM = window.WhyMoved.create({ AS: AS, Hot: window.Hot, kindOf: window.Anchors.kindOf, daysBetween: window.Anchors.daysBetween }));
  }

  var FILTERS = [
    ["all", "All"],
    ["big", "Above usual"],
    ["event", "Event soon"],
    ["quiet", "Quiet"]
  ];

  function bigOf(c) { return c.big_move && c.big_move.p_big != null ? c.big_move.p_big : null; }
  function aboveUsual(c) { var b = c.big_move; return !!(b && b.p_big != null && b.base_rate != null && b.p_big > b.base_rate); }
  /* This stock's OWN dated, upcoming events only. A pillar's headline linked onto this name (kind "linked") is news, not a date. */
  function nextEvent(c) {
    var today = window.Anchors.todayCalgary();
    var ev = (c.events || []).filter(function (e) { return e.kind !== "linked" && String(e.lands) >= today; })
      .sort(function (a, b) { return String(a.lands) < String(b.lands) ? -1 : 1; });
    return ev.length ? ev[0] : null;
  }
  function newsOf(c) {
    var all = (c.news || []).concat((c.events || []).filter(function (e) { return e.kind === "linked"; }));
    return all.length ? all[0] : null;
  }
  /* this stock's OWN newest headline (names the company), from the snapshot's headline list */
  function ownNews(c) { var h = DOC && DOC.today && DOC.today.headlines && DOC.today.headlines[c.ticker]; return h && h.length ? h[0] : null; }
  function daysAway(iso) {
    if (!/^\d{4}-\d{2}-\d{2}/.test(String(iso))) return null;
    var today = new Intl.DateTimeFormat("en-CA", { timeZone: "America/Edmonton" }).format(new Date());
    var n = Math.round((new Date(String(iso).slice(0, 10) + "T12:00:00Z") - new Date(today + "T12:00:00Z")) / 86400000);
    return isNaN(n) ? null : n;
  }
  function passes(c) {
    if (state.query && c.ticker.indexOf(state.query) < 0) return false;
    if (!AS.passesCat(c.ticker, state.cat)) return false;
    if (state.filter === "big") return aboveUsual(c);
    if (state.filter === "event") return !!nextEvent(c);
    if (state.filter === "quiet") { var b = c.big_move; return !!(b && b.p_big != null && b.base_rate != null && b.p_big <= b.base_rate); }
    return true;
  }

  /* ---------- market today: one line always, the full tape on tap. Facts only, no mood score. ---------- */
  function weather(w) {
    var box = $("weather");
    box.textContent = "";
    if (!w || !w.available) { box.appendChild(el("p", "ev-thin", "Market numbers are not available: " + ((w && w.note) || "no data") + ".")); return; }
    var gp = w.gaps_at_open || {}, oc = w.open_to_close || {};
    function cls(x) { return x == null ? "" : x >= 0 ? " up" : " dn"; }
    var det = el("details");
    var sum = el("summary", "wx-sum");
    sum.appendChild(el("span", "wx-k", "Market today"));
    sum.appendChild(el("span", "wx-chip" + cls(gp.SPY), "S&P 500 " + sgn(gp.SPY)));
    sum.appendChild(el("span", "wx-chip wx-opt" + cls(gp.QQQ), "Nasdaq " + sgn(gp.QQQ)));
    sum.appendChild(el("span", "wx-chip wx-opt" + cls(gp.SMH), "Chips " + sgn(gp.SMH)));
    sum.appendChild(el("span", "wx-chip wx-opt", pct(w.breadth_above20_prior_close, 0) + " of AI stocks trending up"));
    sum.appendChild(el("span", "wx-more", "Details"));
    det.appendChild(sum);
    var body = el("div", "wx-body");
    body.appendChild(el("p", "wx-note", "Market weather for the session of " + w.session + ". This is context, not a forecast."));
    var g = el("div", "wx-grid");
    function tile(label, value, sub) {
      var t = el("div", "wx-tile");
      t.appendChild(el("span", null, label));
      t.appendChild(el("b", null, value));
      if (sub) t.appendChild(el("span", null, sub));
      g.appendChild(t);
    }
    tile("S&P 500 at the open (SPY)", sgn(gp.SPY), "open to close " + sgn(oc.SPY));
    tile("Nasdaq-100 at the open (QQQ)", sgn(gp.QQQ), "open to close " + sgn(oc.QQQ));
    tile("Chip stocks at the open (SMH)", sgn(gp.SMH), "open to close " + sgn(oc.SMH));
    tile("AI stocks above their 20-day average", pct(w.breadth_above20_prior_close, 0), "at the prior close, of " + w.names_in_breadth + " stocks");
    tile("AI stocks that opened higher", pct(w.breadth_gap_up, 0), "at the open of " + w.session);
    body.appendChild(g);
    body.appendChild(el("p", "wx-note", w.label));
    if (w.note) body.appendChild(el("p", "wx-note", w.note));
    det.appendChild(body);
    var behind = weekdaysBehind(w.session);
    if (behind != null && behind > 1) {
      var st = el("span", "tdy-tag warn", "Out of date: these market numbers are " + behind + " sessions old (Calgary date)");
      st.setAttribute("role", "status");
      box.appendChild(st);
    }
    box.appendChild(fearGauge(w));
    box.appendChild(det);
  }

  /* Tappable fear gauge: the VIX number, a four-band bar with a marker, and the band word. Tap opens the bands. */
  function fearGauge(w) {
    var v = w.vix_prior_close;
    var wrap = el("div", "tdy-fear");
    if (v == null) return wrap;
    var fb = window.Anchors.fearBand(v);
    var btn = el("button", "tdy-fearbtn"); btn.type = "button"; btn.setAttribute("aria-expanded", "false");
    var lab = window.Anchors.term("vix"); btn.appendChild(lab);
    btn.appendChild(el("b", "tdy-fearnum", v.toFixed(1)));
    var bar = el("span", "tdy-fearbar"); bar.setAttribute("aria-hidden", "true");
    window.Anchors.FEAR.forEach(function (b) { var seg = el("i"); seg.style.background = b[2]; bar.appendChild(seg); });
    var mk = el("u"); mk.style.left = Math.max(2, Math.min(98, (v - 10) / 30 * 100)) + "%"; bar.appendChild(mk);
    btn.appendChild(bar);
    btn.appendChild(el("span", "tdy-fearword", fb.word));
    var more = el("p", "tdy-fearmore"); more.hidden = true;
    more.textContent = "Prior close" + (w.vix_chg1_prior != null ? ", " + sgn(w.vix_chg1_prior) + " on the day" : "") + ". Under 15 calm · 15 to 25 normal · 25 to 30 elevated · 30+ high.";
    btn.addEventListener("click", function () { more.hidden = !more.hidden; btn.setAttribute("aria-expanded", String(!more.hidden)); });
    wrap.appendChild(btn); wrap.appendChild(more);
    return wrap;
  }

  /* "How accurate are we?": a fill bar toward the sample size needed before any score is stated. Honest while empty. */
  function record(r) {
    var box = $("record");
    box.textContent = "";
    if (!r) return;
    var det = el("details", "tdy-recd");
    var sum = el("summary", null);
    sum.appendChild(el("b", null, "How accurate are we? "));
    var need = r.need || 30;
    sum.appendChild(el("span", "an-pill " + (r.graded >= need ? "fresh" : "dir"), "graded " + r.graded + " of " + need));
    det.appendChild(sum);
    var bar = el("div", "tdy-meter"); bar.setAttribute("role", "img"); bar.setAttribute("aria-label", "Graded " + r.graded + " of " + need + " needed");
    var f = el("span", "tdy-fill"); f.style.width = Math.max(2, Math.min(100, r.graded / need * 100)) + "%"; bar.appendChild(f); det.appendChild(bar);
    det.appendChild(el("p", "tdy-line", r.top_fifth_big_share != null
      ? "When we flagged a day as one of the most likely big days (top fifth of guesses), " + pct(r.top_fifth_big_share, 0) + " really were big (" + r.n_top + " days). On the other days, " + pct(r.others_big_share, 0) + " were (" + r.n_others + " days). Only guesses made before the opening bell count."
      : (r.note || "No record yet.") + (r.pending ? " " + r.pending + " guesses are waiting to be graded." : "")));
    box.appendChild(det);
  }

  function section(title, items, render) {
    var s = el("div", "tdy-sec");
    s.appendChild(el("h4", null, title));
    var ul = el("ul");
    items.forEach(function (x) { var li = el("li"); render(li, x); ul.appendChild(li); });
    s.appendChild(ul);
    return s;
  }

  function meter(b) {
    var m = el("div", "tdy-meter");
    m.setAttribute("role", "img");
    m.setAttribute("aria-label", "Chance of a big move " + pct(b.p_big, 0) + "; usual " + pct(b.base_rate, 0));
    var f = el("span", "tdy-fill"); f.style.width = Math.max(0, Math.min(100, b.p_big * 100)) + "%"; m.appendChild(f);
    if (b.base_rate != null) { var bs = el("span", "tdy-base"); bs.style.left = Math.max(0, Math.min(100, b.base_rate * 100)) + "%"; m.appendChild(bs); }
    return m;
  }
  function bigLine(b) {
    var rel = b.base_rate == null ? "" : (b.p_big > b.base_rate ? " (above the usual " : " (at or below the usual ") + pct(b.base_rate, 0) + ")";
    return "Chance of a big move over the next 5 trading days: " + pct(b.p_big, 0) + rel + ". Otherwise a quiet stretch.";
  }
  function priceText(c) {
    return c.price ? c.price.close + " · close of " + c.price.date : "no price file";
  }

  /* Never a move alone: today's change next to the chip-stock fund (SMH), so -0.6% on a +1.2% day reads as lagging. */
  function dayVsBench(c, ch) {
    if (!ch || !ch.close || ch.close.length < 2) return null;
    var n = ch.close.length, a = ch.close[n - 2], b = ch.close[n - 1];
    if (a == null || b == null) return null;
    var mv = (b / a - 1) * 100, row = el("p", "tdy-daymove");
    row.appendChild(el("b", mv >= 0 ? "up" : "dn", AS.signed(mv)));
    var sm = T && T.bench && T.bench.smh;
    if (sm && sm.close && sm.close.length > 1 && sm.dates[sm.dates.length - 1] === ch.dates[n - 1]) {
      var m2 = (sm.close[sm.close.length - 1] / sm.close[sm.close.length - 2] - 1) * 100;
      row.appendChild(document.createTextNode(" last session · chips (SMH) " + AS.signed(m2)));
    } else row.appendChild(document.createTextNode(" last session"));
    return row;
  }

  /* ---------- the card: price, the big number, the 50/50 badge, the next date ---------- */
  function dirShort(c) { return String(c.direction || "50/50").split(",")[0]; }
  function nextSoon(c) { var ne = nextEvent(c); var n = ne ? daysAway(ne.lands) : null; return n != null && n >= 0 && n <= 5; }
  function matters(c) { return aboveUsual(c) || nextSoon(c); }
  /* IV first: the options-price read right under the ticker line, with the next dated item as one chip */
  function ivBlock(c) {
    var w = window.IvCoupon.todayBlock(c.options_gauges), ne = nextEvent(c);
    if (ne) {
      var n = daysAway(ne.lands), chips = el("div", "ivc-chips");
      chips.appendChild(el("span", "ivc-chip", "\uD83D\uDCC5 " + window.Anchors.short(ne.lands) + " \u00B7 " + ne.label.replace(/^[A-Z]+ /, "") + (n != null ? " \u00B7 " + window.Anchors.inWords(n) : "")));
      w.appendChild(chips);
    }
    return w;
  }
  function ivKey(c) {
    var rd = window.IvCoupon.read(c.options_gauges);
    return rd.kind === "rank" || rd.kind === "warming" ? rd.rank : (rd.kind === "swings" ? 200 + ({ Cheap: 0, Fair: 1, Expensive: 2 }[rd.words] || 1) : 1000);
  }
  function card(c) {
    var d = el("article", "tdy-card");
    d.dataset.ticker = c.ticker;
    if (state.selected === c.ticker) d.classList.add("is-selected");
    var h = el("div", "tdy-head");
    var h3 = el("h3");
    var a = el("a", "tdy-open", c.ticker);
    a.href = "/stock/" + encodeURIComponent(c.ticker);
    h3.appendChild(a);
    h.appendChild(h3);
    h.appendChild(el("span", "tdy-px", c.price ? "$" + c.price.close + " · close of " + c.price.date.slice(5) : "no price file"));
    h.appendChild(AS.starButton(c.ticker));
    d.appendChild(h);
    var chips = el("div", "as-chips"), bd = AS.badge(c.ticker), tb = AS.temperBadge(AS.temperament(window.Hot.weekSd(DOC && DOC.charts && DOC.charts[c.ticker])));
    if (bd) chips.appendChild(bd);
    if (tb) chips.appendChild(tb);
    if (chips.firstChild) d.appendChild(chips);
    if (window.IvCoupon) { var ivb = ivBlock(c); d.appendChild(ivb); if (window.Receipts) window.Receipts.wire(ivb, c.ticker); }
    var about = AS.line(c.ticker);
    if (about) d.appendChild(el("p", "tdy-about", about));
    var b = c.big_move, whyLine = null;
    if (b && b.p_big != null) {
      var ri = window.Anchors.ratioInfo(b);
      var big = el("div", "tdy-bigrow");
      var bn = el("span", "tdy-bignum"); window.Anchors.countUp(bn, b.p_big * 100, function (v) { return Math.round(v) + "%"; }); big.appendChild(bn);
      big.appendChild(el("span", "an-pill " + (ri ? ri.cls : "dir"), ri ? ri.text : "usual n/a"));
      if (window.Receipts && window.Receipts.topicForBig(b)) window.Receipts.attach(big, { ticker: c.ticker, topic: window.Receipts.topicForBig(b) });
      d.appendChild(big);
      d.appendChild(meter(b));
      var ch = DOC && DOC.charts && DOC.charts[c.ticker];
      var pr = el("div", "tdy-pillrow");
      pr.appendChild(el("span", "tdy-biglbl", "Swing chance, 5 sessions · usual " + pct(b.base_rate, 0)));
      d.appendChild(pr);
      var rg = window.EventChart && ch ? window.EventChart.rangeFor(ch, (nextEvent(c) && window.Anchors.kindOf(nextEvent(c).label) === "earnings") ? String(nextEvent(c).lands).slice(0, 10) : null) : null;
      var om = window.EventChart ? window.EventChart.optionsMove(c.iv) : null;
      if (rg) {
        var L = el("p", "tdy-range");
        L.appendChild(document.createTextNode("5-day range to " + window.Anchors.short(rg.to) + ": \u00B1" + rg.pct.toFixed(1) + "% ($" + rg.lo.toFixed(rg.lo >= 100 ? 0 : 2) + "\u2013$" + rg.hi.toFixed(rg.hi >= 100 ? 0 : 2) + ") \u00B7 "));
        if (rg.calibrated) L.appendChild(AS.termBtn("68% band", "band68")); else L.appendChild(document.createTextNode("rough band, not yet checked on past data"));
        L.appendChild(document.createTextNode(" \u00B7 from last close " + window.Anchors.short(rg.lastDate) + " \u00B7 "));
        if (om != null) { L.appendChild(AS.termBtn("options \u00B1" + om.toFixed(1) + "%", "expectedMove")); L.appendChild(document.createTextNode(" (" + window.Anchors.short(c.iv.asof) + ")")); }
        else L.appendChild(document.createTextNode("options not available yet"));
        d.appendChild(L);
      }
      var dm = dayVsBench(c, ch);
      if (dm) d.appendChild(dm);
      var y = wm().why(c, ch, { headlines: DOC && DOC.today && DOC.today.headlines, charts: DOC && DOC.charts });
      whyLine = y;
      var yl = el("p", "tdy-why tdy-why-" + y.kind);
      if (y.kind === "news" || y.kind === "event") yl.appendChild(el("span", "tdy-newsk", (y.kind === "news" ? "Same-week news \u00B7 " : "Dated event \u00B7 ") + window.Anchors.short(y.date)));
      yl.appendChild(document.createTextNode((y.kind === "news" || y.kind === "event" ? " " : "") + y.text));
      d.appendChild(yl);
      var sp = ch && ch.close ? window.Anchors.sparkline(ch.close.slice(-30), 200, 34) : null;
      if (sp) d.appendChild(sp);
    } else {
      d.appendChild(el("p", "tdy-line ev-thin", "No big-move guess stored for this stock yet."));
    }
    var ne = nextEvent(c);
    var badge = el("p", "tdy-next");
    if (ne) {
      var n = daysAway(ne.lands);
      var kind = window.Anchors ? window.Anchors.kindOf(ne.label) : "other";
      badge.className = "tdy-next " + (window.Anchors ? window.Anchors.KINDS[kind].cls : "");
      badge.textContent = window.Anchors.short(ne.lands) + " · " + ne.label + " · " + window.Anchors.inWords(n);
    } else {
      badge.textContent = "No dated event";
      badge.classList.add("none");
    }
    if (ne && window.Receipts && window.Receipts.topicForEvent(ne.label)) window.Receipts.attach(badge, { ticker: c.ticker, topic: window.Receipts.topicForEvent(ne.label) });
    d.appendChild(badge);
    var on = ownNews(c);
    if (on && !(whyLine && whyLine.kind === "news")) { var ol = el("p", "tdy-news"); ol.appendChild(el("span", "tdy-newsk", "News \u00B7 " + window.Anchors.short(on.date))); ol.appendChild(document.createTextNode(" " + on.title + (on.source ? " (" + on.source + ")" : ""))); d.appendChild(ol); }
    var nw = newsOf(c);
    if (nw) {
      var lk = /^([A-Z.\-]{1,6}) headline: /.exec(String(nw.label)) || (nw.kind === "linked" ? /linked via ([A-Z.\-]{1,6})/.exec(String(nw.source || "")) : null);
      var nl = el("p", "tdy-news" + (lk ? " is-linked" : ""));
      if (lk) { nl.appendChild(el("span", "tdy-newsk", "Linked: " + lk[1])); nl.appendChild(document.createTextNode(" " + String(nw.label).replace(/^[A-Z.\-]{1,6} headline: /, "") + " (a headline about " + lk[1] + ", not " + c.ticker + "\u2019s own news)")); }
      else { nl.appendChild(el("span", "tdy-newsk", "News")); nl.appendChild(document.createTextNode(" " + nw.label)); }
      d.appendChild(nl);
    }
    var en = wm().earningsNote(c, window.Anchors.todayCalgary());
    if (en) {
      var eg = el("p", "tdy-guard tdy-guard-earn");
      eg.appendChild(el("b", null, en.head + " "));
      eg.appendChild(document.createTextNode("Option prices usually fall after earnings, even when the stock moves as expected ("));
      eg.appendChild(AS.termBtn("IV crush", "ivCrush"));
      eg.appendChild(document.createTextNode(")."));
      d.appendChild(eg);
    }
    var wn = wm().wildNote(DOC && DOC.charts && DOC.charts[c.ticker]);
    if (wn) d.appendChild(el("p", "tdy-guard tdy-guard-wild", wn.text));
    var flags = el("p", "tdy-flags");
    flags.appendChild(el("span", "an-pill dir", "Direction " + dirShort(c)));
    if (c.thin) flags.appendChild(el("span", "tdy-tag warn", "Too few past cases for a guess"));
    var fs = window.Anchors.freshStamp(b);
    if (fs) flags.appendChild(el("span", "an-pill " + fs.cls, fs.text));
    d.appendChild(flags);
    var btn = el("button", "tdy-btn", "Why we say this");
    btn.type = "button";
    btn.addEventListener("click", function (e) { e.stopPropagation(); evidence(c); });
    d.appendChild(btn);
    d.addEventListener("click", function (e) {
      if (e.target.closest("button")) return;
      e.preventDefault();
      if (wide.matches) select(c.ticker); else window.location.href = a.href;
    });
    return d;
  }

  /* ---------- detail pane (wide screens): the longer facts ---------- */
  function detail(c) {
    var box = $("detail");
    box.textContent = "";
    var top = el("div", "tdy-dhead");
    top.appendChild(el("h2", null, c.ticker));
    var close = el("button", "tdy-btn", "Close");
    close.type = "button";
    close.addEventListener("click", function () { select(null); });
    top.appendChild(close);
    box.appendChild(top);
    box.appendChild(el("p", "tdy-px", priceText(c)));
    var b = c.big_move;
    if (b && b.p_big != null) {
      box.appendChild(meter(b));
      box.appendChild(el("p", "tdy-line", bigLine(b)));
      var meta = el("p", "tdy-src", "Guess made " + b.made_at + " from the close of " + b.feature_date + (b.before_bell ? " (before the bell)" : " (after the bell, so it is not scored)"));
      if (b.stale) meta.appendChild(el("span", "tdy-tag warn", "Out of date: made before the last close"));
      box.appendChild(meta);
    }
    box.appendChild(el("p", "tdy-dir", "Direction: " + c.direction));
    if (c.events && c.events.length) box.appendChild(section("Dates coming up", c.events, function (li, e) {
      li.textContent = e.lands + ": " + e.label + (e.merged > 1 ? " (" + e.merged + " sources agree)" : "");
      li.appendChild(el("span", "tdy-src", " [" + e.source + "]"));
    }));
    if (c.speakers && c.speakers.length) box.appendChild(section("Speakers (context, not a forecast)", c.speakers, function (li, s) {
      li.textContent = s.speaker + " · " + s.kind.replace(/_/g, " ") + " · " + s.date + " · market-moving: " + (window.Anchors ? window.Anchors.powerName(s.power) : s.power) + " (our judgement, not measured) · past talks in our data: " + s.earlier_events + (s.track === "too few cases" ? ", too few to say how the stock reacts" : "");
    }));
    if (c.links && c.links.length) box.appendChild(section("Related companies (sourced facts, no percentages)", c.links, function (li, l) {
      var a = el("a", null, l.relation.replace(/_/g, " ") + ": " + (l.direction === "from" ? "to " : "from ") + l.other);
      a.href = l.source; a.rel = "noopener noreferrer"; a.target = "_blank";
      li.appendChild(a);
      li.appendChild(el("span", "tdy-src", " [" + l.status + ", retrieved " + l.retrieved + "]"));
    }));
    var row = el("div", "tdy-actions");
    var full = el("a", "tdy-btn tdy-link", "Open the stock page");
    full.href = "/stock/" + encodeURIComponent(c.ticker);
    row.appendChild(full);
    var ev = el("button", "tdy-btn", "Why we say this");
    ev.type = "button";
    ev.addEventListener("click", function () { evidence(c); });
    row.appendChild(ev);
    box.appendChild(row);
  }

  function evidence(c) {
    var body = $("sheet-body");
    body.textContent = "";
    $("sheet-title").textContent = "Why we say this: " + c.ticker;
    var keys = ["big_move", "direction", "weather"];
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
    body.appendChild(el("p", "tdy-src", "All times are Calgary time. Board built " + T.made_at + "."));
    var dlg = $("sheet");
    if (dlg.showModal) dlg.showModal(); else dlg.setAttribute("open", "");
  }

  function select(ticker) {
    state.selected = ticker;
    var split = $("split"), box = $("detail");
    var c = ticker ? (T.cards || []).filter(function (x) { return x.ticker === ticker; })[0] : null;
    if (!c) { state.selected = null; split.classList.remove("has-sel"); box.hidden = true; box.textContent = ""; if (location.hash) history.replaceState(null, "", location.pathname); render(); return; }
    split.classList.add("has-sel");
    box.hidden = false;
    detail(c);
    history.replaceState(null, "", "#" + ticker);
    render();
  }

  function group(title, hint, cards) {
    var wrap = el("section", "tdy-group");
    if (title) {
      var h = el("h2", "tdy-gh", title);
      if (hint) h.appendChild(el("span", null, hint));
      wrap.appendChild(h);
    }
    var grid = el("div", "tdy-grid");
    cards.forEach(function (c) { grid.appendChild(card(c)); });
    wrap.appendChild(grid);
    return wrap;
  }
  function render() {
    var sort = $("sort").value;
    var cards = (T.cards || []).filter(passes);
    cards.sort(function (a, b) {
      if (sort === "name") return a.ticker < b.ticker ? -1 : 1;
      if (sort === "iv" && window.IvCoupon) return ivKey(a) - ivKey(b) || (a.ticker < b.ticker ? -1 : 1);
      var pa = bigOf(a), pb = bigOf(b);
      pa = pa == null ? -1 : pa; pb = pb == null ? -1 : pb;
      return pb - pa || (a.ticker < b.ticker ? -1 : 1);
    });
    var box = $("cards");
    box.textContent = "";
    if (!cards.length) {
      if (state.cat === "stars" && !AS.getStars().length) box.appendChild(AS.starterNote(render));
      else box.appendChild(el("p", "ev-thin", "No stock matches that filter."));
      return;
    }
    if (state.filter !== "all" || state.cat !== "all") { box.appendChild(group(null, null, cards)); return; }
    var hot = cards.filter(matters), rest = cards.filter(function (c) { return !matters(c); });
    if (hot.length) box.appendChild(group("Stocks that matter today", "above-usual swing chance or a date within 5 days", hot));
    if (rest.length) box.appendChild(group(hot.length ? "The rest" : null, null, rest));
  }

  function pills() {
    var box = $("pills");
    box.textContent = "";
    FILTERS.forEach(function (f) {
      var b = el("button", "tdy-pill", f[1]);
      b.type = "button";
      b.setAttribute("aria-pressed", state.filter === f[0] ? "true" : "false");
      b.addEventListener("click", function () { state.filter = f[0]; pills(); render(); });
      box.appendChild(b);
    });
  }

  /* ---------- How to read this: three rules, shown once, reopened with the ? button ---------- */
  var HOWTO_KEY = "ledger:howto-done";
  function howto(forceOpen) {
    var box = $("howto"), btn = $("howto-open"), done = false;
    try { done = localStorage.getItem(HOWTO_KEY) === "1"; } catch (e) { /* private mode: show every time */ }
    var open = forceOpen === true;            /* closed by default so the first stock card is about one thumb scroll away */
    box.hidden = !open;
    btn.setAttribute("aria-expanded", String(open));
    if (!open) return;
    box.textContent = "";
    box.appendChild(el("h2", null, "How to read a card in 30 seconds"));
    var ex = el("p", "as-example");
    ex.appendChild(document.createTextNode("A card says: "));
    ["39%", "About 1.6\u00D7 more jumpy than normal", "Direction 50/50"].forEach(function (t) { ex.appendChild(el("span", "as-ex", t)); });
    box.appendChild(ex);
    var ul = el("ul", "as-rules");
    [["\uD83C\uDFAF", "39% = chance of a big swing", "That is the chance this stock has a bigger-than-usual move in the next 5 trading days. The meter shows it; the tick on the meter is the usual chance."],
     ["\uD83D\uDCCF", "1.6\u00D7 more jumpy = compared with itself", "1.6\u00D7 means about 1.6 times this stock\u2019s own normal chance. 1.0\u00D7 is a normal stretch. Calm, Jumpy or Wild shows how far it usually moves in a week."],
     ["\u2696\uFE0F", "Direction 50/50 = we don\u2019t know which way", "No test has beaten a coin flip, so we never say up or down. A high number means \u201Clook closer\u201D, not \u201Cbuy\u201D or \u201Csell\u201D."]
    ].forEach(function (r) {
      var li = el("li", "as-rule");
      li.appendChild(el("span", "as-ico", r[0])); li.appendChild(el("b", null, r[1])); li.appendChild(el("p", null, r[2]));
      ul.appendChild(li);
    });
    box.appendChild(ul);
    var ok = el("button", "tdy-btn", "Got it");
    ok.type = "button";
    ok.addEventListener("click", function () { try { localStorage.setItem(HOWTO_KEY, "1"); } catch (e) { /* ignore */ } howto(false); });
    box.appendChild(ok);
    box.appendChild(el("span", "tdy-src", " Reopen any time with \u201C? How to read this\u201D. Research only, not advice."));
  }

  /* ---------- AI stack at a glance: one tile per stock, grouped by layer. Colour = which way it moved today (already happened);
     brightness = how big that is next to the stock's OWN usual day. The plain % is printed on every tile. ---------- */
  function heatmap() {
    var box = $("heat");
    box.textContent = "";
    var rows = {};
    (T.cards || []).forEach(function (c) { var dm = window.Hot.dayMove(DOC && DOC.charts && DOC.charts[c.ticker]); rows[c.ticker] = dm; });
    var have = Object.keys(rows).filter(function (t) { return rows[t]; });
    if (!have.length) { box.hidden = true; return; }
    box.hidden = false;
    var up = have.filter(function (t) { return rows[t].pct > 0; }).length, dn = have.filter(function (t) { return rows[t].pct < 0; }).length;
    var avg = have.reduce(function (a, t) { return a + rows[t].pct; }, 0) / have.length;
    var h = el("h2", null, "AI stack at a glance");
    box.appendChild(h);
    var tone = Math.max(up, dn) / have.length >= 0.75 ? "Most names moved the same way." : "Mixed: names moved differently.";
    var sm = T.bench && T.bench.smh && T.bench.smh.close && T.bench.smh.close.length > 1 ? (function (b) { var n = b.close.length; return (b.close[n - 1] / b.close[n - 2] - 1) * 100; }(T.bench.smh)) : null;
    box.appendChild(el("p", "as-heatnote", up + " up, " + dn + " down of " + have.length + " at the last close (" + window.Anchors.short(rows[have[0]].date) + "). Average " + signedPct(avg) + (sm != null ? "; chip fund (SMH) " + signedPct(sm) : "") + ". " + tone + " Brighter = bigger than its usual day."));
    var wrap = el("div", "as-hgroups");
    AS.CATS.forEach(function (cat) {
      var names = (T.cards || []).map(function (c) { return c.ticker; }).filter(function (t) { var k = AS.catOf(t); return k && k.id === cat.id; });
      if (!names.length) return;
      var g = el("div", "as-hg"); g.style.setProperty("--as-c", cat.color);
      var m = names.filter(function (t) { return rows[t]; });
      var a = m.length ? m.reduce(function (s2, t) { return s2 + rows[t].pct; }, 0) / m.length : null;
      var gh = el("div", "as-hgh"); gh.appendChild(el("b", null, cat.name)); gh.appendChild(el("span", null, a == null ? "no data" : "avg " + signedPct(a)));
      g.appendChild(gh);
      var tiles = el("div", "as-tiles");
      names.sort(function (x, y) { return (rows[y] ? Math.abs(rows[y].pct) : -1) - (rows[x] ? Math.abs(rows[x].pct) : -1); }).forEach(function (t) {
        var dm = rows[t], l = AS.tileLevel(dm && dm.x);
        var tl = el("a", "as-tile " + (dm ? (dm.pct >= 0 ? "up" : "dn") + " l" + l : "none") + (AS.isStarred(t) ? " starred" : ""));
        tl.href = "/stock/" + encodeURIComponent(t);
        tl.appendChild(el("b", null, t));
        tl.appendChild(el("span", null, dm ? AS.signed(dm.pct) : "n/a"));
        tl.setAttribute("aria-label", t + ", " + (dm ? (dm.pct >= 0 ? "up " : "down ") + Math.abs(dm.pct).toFixed(1) + " percent" + (dm.x != null ? ", " + dm.x.toFixed(1) + " times its usual day" : "") : "no move available"));
        tiles.appendChild(tl);
      });
      g.appendChild(tiles); wrap.appendChild(g);
    });
    box.appendChild(wrap);
    foldOnPhone(box);
  }
  /* On a phone the long sections start folded, so the first stock card is about one thumb scroll away. The first heading becomes the tap target. */
  function foldOnPhone(box) {
    var h = box.querySelector("h2");
    if (!h || box.querySelector(":scope > details.tdy-fold")) return;
    var det = el("details", "tdy-fold"), sum = el("summary");
    sum.textContent = h.textContent;
    var kids = Array.prototype.slice.call(box.childNodes).filter(function (n) { return n !== h; });
    det.appendChild(sum);
    kids.forEach(function (n) { det.appendChild(n); });
    box.textContent = "";
    box.appendChild(det);
    det.open = !(window.matchMedia && window.matchMedia("(max-width: 640px)").matches);
  }
  function signedPct(x) { return AS.signed(x); }

  /* "Your starred stocks this week": dated items 0 to 7 days out for the names starred under this name, soonest first. */
  function weekAhead() {
    var box = $("week");
    if (!box) return;
    box.textContent = "";
    var starred = AS.getStars(), who = window.Who && window.Who.name ? window.Who.name() : null;
    box.hidden = false;
    box.appendChild(el("h2", null, "Your starred stocks this week" + (who ? " \u00B7 " + who : "")));
    if (!starred.length) { box.appendChild(el("p", "as-weekhint", "Tap \u2606 on a stock to see its dates for the week here.")); return; }
    var w = wm().weekAhead(T.cards, starred, window.Anchors.todayCalgary(), DOC && DOC.charts);
    if (w.items.length) {
      var ul = el("ul", "as-weeklist");
      w.items.forEach(function (x) {
        var li = el("li", "as-weekrow " + (window.Anchors.KINDS[x.kind] ? window.Anchors.KINDS[x.kind].cls : ""));
        if (window.Anchors.KINDS[x.kind]) li.style.borderLeftColor = window.Anchors.KINDS[x.kind].color;
        var a = el("a", "as-weektk", x.ticker); a.href = "/stock/" + encodeURIComponent(x.ticker);
        li.appendChild(a);
        li.appendChild(el("span", "as-weeklbl", x.label.replace(new RegExp("^" + x.ticker + "\\s+"), "")));
        li.appendChild(el("span", "as-weekwhen", window.Anchors.short(x.date) + " \u00B7 " + window.Anchors.inWords(x.days)));
        ul.appendChild(li);
      });
      box.appendChild(ul);
    }
    if (w.quiet.length) {
      var q = el("p", "as-weekquiet", (w.items.length ? "Nothing dated this week: " : "Nothing dated this week for your " + w.n + " starred stocks: "));
      w.quiet.forEach(function (x, i) {
        if (i) q.appendChild(document.createTextNode(", "));
        var a2 = el("a", null, x.ticker + (x.pct != null ? " " + AS.signed(x.pct) : "")); a2.href = "/stock/" + encodeURIComponent(x.ticker);
        q.appendChild(a2);
      });
      box.appendChild(q);
    }
    foldOnPhone(box);
  }

  /* Range check: how often the real 5-session close stayed inside the shaded 68% band. Backtest until 100 real windows are graded in the last 30 days, then Live. */
  function calibration() {
    var box = $("calib");
    if (!box) return;
    fetch("/api/calibration", { headers: { Accept: "application/json" }, credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (c) {
        if (!c || (!c.backtest && !(c.live && c.live.n))) return;
        box.textContent = "";
        box.hidden = false;
        var live = c.mode === "live", L = c.live || {}, B = c.backtest;
        var det = el("details", "tdy-recd");
        var sum = el("summary");
        sum.appendChild(el("b", null, "Range check "));
        sum.appendChild(el("span", "an-pill " + (live ? "fresh" : "dir"), live ? "Live" : "Backtest"));
        if (live) sum.appendChild(document.createTextNode(" " + pct(L.share, 0) + " stayed inside"));
        else if (B) sum.appendChild(document.createTextNode(" " + pct(B.cover, 0) + " stayed inside"));
        det.appendChild(sum);
        var line = live
          ? "Live, last " + c.liveDays + " days: " + pct(L.share, 0) + " of " + L.n + " real 5-day closes stayed inside the shaded " + pct(c.aim, 0) + " range (aim " + pct(c.aim, 0) + ")."
          : "Backtest: on past 5-day windows these ranges had never seen, " + pct(B.cover, 0) + " of closes stayed inside the shaded " + pct(c.aim, 0) + " range (aim " + pct(c.aim, 0) + "), across " + B.stocks + " stocks and " + B.windows + " windows.";
        det.appendChild(el("p", "tdy-line", line));
        det.appendChild(el("p", "tdy-line", live
          ? "Windows overlap by 4 of 5 days and the stocks often move together, so there are fewer independent checks than " + L.n + "."
          : "Live record: " + L.n + " of " + c.liveMin + " real windows graded in the last " + c.liveDays + " days. This switches to Live by itself at " + c.liveMin + ". The backtest replays history, so it is not the same as a live record."));
        if (live && B) det.appendChild(el("p", "tdy-src", "Backtest for comparison: " + pct(B.cover, 0) + " across " + B.windows + " past windows."));
        box.appendChild(det);
      }).catch(function () { /* no badge is better than a wrong one */ });
  }

  /* one line at the very top: how many of the 39 are up and which AI-stack groups led or lagged (facts from the stored closes) */
  function packLine() {
    var box = $("pack");
    if (!box) return;
    var p = wm().pack(T.cards, DOC && DOC.charts, window.Anchors.short);
    box.hidden = !p;
    box.textContent = p ? p.text : "";
  }

  function load() {
    window.Snapshot.fetch()
      .then(function (r) { if (!r.ok) throw new Error("status " + r.status); return r.json(); })
      .then(function (doc) {
        DOC = doc;
        T = doc.today;
        if (!T || T.error || !T.cards) { $("state-msg").textContent = "The Today board has not been pushed yet" + (T && T.error ? " (" + T.error + ")" : "") + "."; return; }
        $("state-msg").textContent = "";
        $("asof").textContent = "Updated " + T.made_at;
        if (window.Shell) window.Shell.setTickers(T.cards.map(function (c) { return c.ticker; }));
        weather(T.weather);
        record(T.record);
        var fr = $("fresh"), newest = (T.cards || []).reduce(function (m, c) { return c.price && c.price.date > m ? c.price.date : m; }, ""), cb = window.Anchors.closeBehind(newest, window.Anchors.todayCalgary());
        if (fr) { fr.hidden = !cb; if (cb) fr.textContent = "Prices below are from the " + window.Anchors.short(cb.have) + " close. The " + window.Anchors.short(cb.want) + " close has not loaded yet, so the 5-day ranges start from the older price. The PC refreshes prices on weekdays at 7:15 AM and 6 PM Calgary time."; }
        var busy = T.cards.filter(aboveUsual).length, vd = el("p", "tdy-verdict", busy + " of " + T.cards.length + " stocks above usual swing chance (next 5 sessions)");
        $("asof").parentNode.insertBefore(vd, $("asof").nextSibling);
        $("bar").hidden = false;
        pills();
        AS.catPills($("cats"), state, render);
        $("cats").hidden = false;
        packLine();
        weekAhead();
        calibration();
        heatmap();
        howto(null);
        $("howto-open").addEventListener("click", function () { howto($("howto").hidden); });
        document.addEventListener("stars:change", function () { heatmap(); weekAhead(); render(); });
        $("sort").addEventListener("change", render);
        $("sheet-close").addEventListener("click", function () { $("sheet").close(); });
        document.addEventListener("shell:search", function (e) { state.query = e.detail || ""; render(); });
        if (window.Shell && window.Shell.searchValue()) state.query = window.Shell.searchValue();
        render();
        var h = decodeURIComponent((location.hash || "").slice(1)).toUpperCase();
        if (h && wide.matches) select(h);
      })
      .catch(function () { $("state-msg").textContent = "Could not load the Today board."; });
  }
  load();
}());
