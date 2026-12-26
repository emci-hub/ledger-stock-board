/* Shared anchor language for Today, Stock and Calendar: the five date types (Earnings, Macro, OPEX, Speaker, Filing),
   their colours, plain-English wording, and the "both doors" sentence. Display only: nothing here computes a model
   number. OPEX is the monthly options-expiry day (third Friday), a calendar rule, and is labelled rule-based.
   Text is set with textContent only; nothing from the data is parsed as HTML. */
(function () {
  "use strict";
  var KINDS = {
    earnings: { label: "Earnings", sub: "Company reports", cls: "k-earn", color: "#b9a6ff" },
    macro: { label: "Macro", sub: "Whole market", cls: "k-macro", color: "#6aa7ff" },
    opex: { label: "OPEX", sub: "Options expiry day", cls: "k-opex", color: "#7fd0e6" },
    speaker: { label: "Speaker", sub: "Talk or keynote", cls: "k-spk", color: "#d6a84a" },
    filing: { label: "Filing", sub: "SEC filing", cls: "k-file", color: "#5fbf8f" },
    policy: { label: "Policy", sub: "Government or legal", cls: "k-policy", color: "#e58fd0" },
    news: { label: "News", sub: "Company headline", cls: "k-news", color: "#f0a35e" },
    other: { label: "Event", sub: "Other", cls: "k-other", color: "#8a96b0" }
  };
  var MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function kindOf(label) {
    var s = String(label || "").toLowerCase();
    if (/^news: /.test(s)) return "news";
    if (/earn|results|quarter/.test(s)) return "earnings";
    if (/expir|opex|options/.test(s)) return "opex";
    if (/hearing|committee|deadline|lawsuit|\bsuit\b|response due|senate|congress|tariff|export (rule|control)|ruling|antitrust/.test(s)) return "policy";
    if (/speak|keynote|press conf|testimony|talk/.test(s)) return "speaker";
    if (/8-k|filing|10-k|10-q|sec /.test(s)) return "filing";
    if (/fed|fomc|cpi|jobs|payroll|inflation|rate|gdp|macro|pce/.test(s)) return "macro";
    return "other";
  }
  function parts(iso) {
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ""));
    return m ? { y: +m[1], m: +m[2] - 1, d: +m[3] } : null;
  }
  function short(iso) { var p = parts(iso); return p ? MON[p.m] + " " + p.d : "undated"; }
  function full(iso) { var p = parts(iso); return p ? MON[p.m] + " " + p.d + ", " + p.y : "undated"; }
  function todayCalgary() { return new Intl.DateTimeFormat("en-CA", { timeZone: "America/Edmonton" }).format(new Date()); }
  function daysBetween(a, b) { return Math.round((new Date(b + "T12:00:00Z") - new Date(a + "T12:00:00Z")) / 86400000); }
  function daysAway(iso) { var p = parts(iso); return p ? daysBetween(todayCalgary(), String(iso).slice(0, 10)) : null; }
  function inWords(n) {
    if (n == null) return "";
    if (n === 0) return "today";
    if (n === 1) return "tomorrow";
    if (n === -1) return "yesterday";
    return n > 0 ? "in " + n + " days" : Math.abs(n) + " days ago";
  }
  /* third Fridays (monthly options expiry) between two ISO dates, inclusive */
  function thirdFridays(fromIso, toIso) {
    var a = parts(fromIso), b = parts(toIso), out = [];
    if (!a || !b) return out;
    for (var y = a.y, m = a.m; y < b.y || (y === b.y && m <= b.m); m++) {
      if (m > 11) { m = 0; y++; }
      var first = new Date(Date.UTC(y, m, 1)).getUTCDay();
      var day = 1 + ((5 - first + 7) % 7) + 14;
      var iso = y + "-" + String(m + 1).padStart(2, "0") + "-" + String(day).padStart(2, "0");
      if (iso >= fromIso && iso <= toIso) out.push(iso);
      if (y === b.y && m === b.m) break;
    }
    return out;
  }

  /* ---------- plain-English words ---------- */
  function pct(p) { return p == null ? "?" : Math.round(p * 100) + "%"; }
  function mv(m) { return m == null ? "size n/a" : (m > 0 ? "+" : "") + m.toFixed(1) + "%"; }
  function timesNormal(x) { return x == null ? "size not recorded" : "Moved " + x + "x its normal day"; }
  function newsName(tier) {
    return tier === "confirmed" ? "Bad news flagged" : tier === "good" ? "Good news flagged (by rule)" : "Possible bad news (watch list)";
  }
  function powerName(n) { return n >= 3 ? "high" : n === 2 ? "medium" : n === 1 ? "low" : "not rated"; }
  function stateName(s) { return s === "wait" ? "Could go either way" : s === "good" ? "Leans good" : s === "bad" ? "Leans bad" : String(s || ""); }
  function doorsText(i) {
    if (i.kind !== "binary") return "One-sided date (" + (i.state === "bad" ? "leans bad" : "leans good") + "), the other door is not hidden: it can still go the other way.";
    if (i.thin || !i.good || !i.bad || i.good.p == null) return "Both doors: too few past cases, no percentage stated.";
    return "Both doors: up " + pct(i.good.p) + " (avg " + mv(i.good.move) + ", " + i.good.n + " cases) / down " + pct(i.bad.p) + " (avg " + mv(i.bad.move) + ", " + i.bad.n + " cases).";
  }
  /* two small bars for both doors; only when the counted history is deep enough */
  function doorsBars(i) {
    if (i.kind !== "binary" || i.thin || !i.good || !i.bad || i.good.p == null || i.bad.p == null) return null;
    var box = el("div", "an-doors");
    var bar = el("div", "an-dbar");
    bar.setAttribute("role", "img");
    bar.setAttribute("aria-label", "Up " + pct(i.good.p) + ", down " + pct(i.bad.p));
    var g = el("i", "up"); g.style.width = Math.round(i.good.p * 100) + "%";
    var b = el("i", "dn"); b.style.width = Math.round(i.bad.p * 100) + "%";
    bar.appendChild(g); bar.appendChild(b);
    box.appendChild(bar);
    var row = el("div", "an-drow");
    row.appendChild(el("span", "up", "Up " + pct(i.good.p) + " · avg " + mv(i.good.move)));
    row.appendChild(el("span", "dn", "Down " + pct(i.bad.p) + " · avg " + mv(i.bad.move)));
    box.appendChild(row);
    box.appendChild(el("p", "an-note", "From " + Math.min(i.good.n || 0, i.bad.n || 0) + "+ past cases like this. Both doors are always shown. Not a prediction."));
    return box;
  }

  /* a coloured kind tag: the word is always printed, colour is never the only signal */
  function tag(kind) {
    var k = KINDS[kind] || KINDS.other;
    var t = el("span", "an-tag " + k.cls, k.label);
    return t;
  }
  /* tappable chip for the strip under the chart. a = {key, kind, date, upcoming, title} */
  function chip(a, onTap) {
    var k = KINDS[a.kind] || KINDS.other;
    var b = el("button", "an-chip " + k.cls + (a.upcoming ? " is-up" : ""));
    b.type = "button";
    b.dataset.key = a.key;
    b.setAttribute("aria-pressed", "false");
    b.appendChild(el("small", null, (a.upcoming ? "Upcoming" : "Past") + " · " + k.label));
    b.appendChild(el("b", null, short(a.date) + " · " + a.title));
    b.addEventListener("click", function () { onTap(a); });
    return b;
  }

  /* ---------- ratio, freshness, Calgary time ---------- */
  /* Big-move chance as a multiple of the usual rate. The cutoffs are display-only wording, not a model setting. */
  var RATIO_HIGH = 1.5, RATIO_LOW = 0.8;
  /* "1.9x usual" in plain words: how much more (or less) jumpy than this stock's own normal */
  function ratioText(r) {
    if (r >= 1.15) { var up = Math.ceil(r); return (up - r > 0 && up - r < 0.2 ? "Nearly " + up : "About " + r.toFixed(1)) + "\u00D7 more jumpy than normal"; }
    if (r < 0.85) return "About " + r.toFixed(1) + "\u00D7 as jumpy as normal";
    return "About as jumpy as normal";
  }
  /* Dollars first: "$113 to $169" for a +/- percent move around a price. null when either is missing (never a guess). */
  function dollarRange(price, pct) {
    if (!(price > 0) || pct == null || !isFinite(pct)) return null;
    function f(v) { return "$" + (v >= 100 ? Math.round(v).toLocaleString("en-US") : v.toFixed(2)); }
    var lo = price * (1 - pct / 100), hi = price * (1 + pct / 100);
    return { lo: lo, hi: hi, text: f(lo) + " to " + f(hi) };
  }
  /* Market-wide dates (CPI, Fed, option expiry) and "pillar" earnings (one company's report that moves many linked stocks) show up once per stock.
     Keep one row and list the other stocks as "also moves". A stock's OWN earnings row is never merged with another stock's. */
  function collapseRepeats(items) {
    var out = [], idx = {};
    (items || []).forEach(function (i) {
      var k = kindOf(i.label), shared = k === "macro" || k === "opex" || /pillar event/i.test(String(i.label));
      if (!shared) { out.push(i); return; }
      var key = i.label + "|" + String(i.lands).slice(0, 10);
      if (idx[key] == null) { idx[key] = out.length; out.push(Object.assign({}, i, { also: [] })); return; }
      var g = out[idx[key]];
      if (i.ticker !== g.ticker && g.also.indexOf(i.ticker) < 0) g.also.push(i.ticker);
    });
    return out;
  }
  function ratioInfo(b) {
    if (!b || b.p_big == null || !b.base_rate) return null;
    var r = b.p_big / b.base_rate;
    return { x: r, text: ratioText(r), short: r.toFixed(1) + "× usual", word: r >= RATIO_HIGH ? "Above usual" : r < RATIO_LOW ? "Below usual" : "Near usual", cls: r >= RATIO_HIGH ? "hot" : r < RATIO_LOW ? "quiet" : "dir" };
  }
  /* "Guess from 12-15 · stale" or "Fresh · made ...". The guess is old when its features predate the last close. */
  function freshStamp(b) {
    if (!b) return null;
    var from = b.feature_date ? "Guess from " + short(b.feature_date) : "Guess";
    return b.stale ? { cls: "stale", text: from + " · old" } : { cls: "fresh", text: from + " · fresh" };
  }
  function mt(iso) {
    var d = new Date(iso);
    if (isNaN(d)) return String(iso || "");
    return new Intl.DateTimeFormat("en-US", { timeZone: "America/Edmonton", weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }).format(d) + " MT";
  }

  /* Shows the number at once. It used to count up from 0 over 0.6 s; numbers now appear final on load (no animation, no flicker of wrong values). */
  function countUp(node, value, fmt) {
    var f = fmt || function (v) { return String(Math.round(v)); };
    node.textContent = f(value);
  }
  /* a tiny line of the last closes, for a Today card (shape of the month, no axis) */
  function sparkline(closes, w, h) {
    var vals = (closes || []).filter(function (x) { return x != null; });
    if (vals.length < 5) return null;
    var NS = "http://www.w3.org/2000/svg", lo = Math.min.apply(0, vals), hi = Math.max.apply(0, vals), sp = hi - lo || 1;
    var svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", "0 0 " + w + " " + h); svg.setAttribute("class", "an-spark"); svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", "Last " + vals.length + " closes: " + (vals[vals.length - 1] >= vals[0] ? "higher" : "lower") + " than " + vals.length + " sessions ago");
    var pts = vals.map(function (v, i) { return (i / (vals.length - 1) * (w - 4) + 2).toFixed(1) + "," + (h - 2 - (v - lo) / sp * (h - 4)).toFixed(1); }).join(" ");
    var pl = document.createElementNS(NS, "polyline");
    pl.setAttribute("points", pts); pl.setAttribute("fill", "none"); pl.setAttribute("stroke", vals[vals.length - 1] >= vals[0] ? "#5fbf8f" : "#e0645c"); pl.setAttribute("stroke-width", "2"); pl.setAttribute("stroke-linejoin", "round");
    svg.appendChild(pl);
    return svg;
  }

  /* The real term as the label, a 2-4 word plain subtitle under it. Subtitles come from the shared glossary (glossary.js). */
  function term(key, cls) {
    var g = window.GLOSSARY && window.GLOSSARY.terms && window.GLOSSARY.terms[key];
    var w = el("span", "an-term" + (cls ? " " + cls : ""));
    w.appendChild(el("b", null, g ? g.tech : key));
    if (g) w.appendChild(el("small", null, g.plain));
    return w;
  }
  function termWord(key) { var g = window.GLOSSARY && window.GLOSSARY.terms && window.GLOSSARY.terms[key]; return g ? g.tech : key; }
  /* VIX rule-of-thumb bands (display wording only): under 15 calm, 15-25 normal, 25-30 elevated, 30+ high */
  var FEAR = [[15, "Calm", "#5fbf8f"], [25, "Normal", "#6aa7ff"], [30, "Elevated", "#e8b84f"], [999, "High", "#e0645c"]];
  function fearBand(v) { for (var i = 0; i < FEAR.length; i++) if (v < FEAR[i][0]) return { word: FEAR[i][1], color: FEAR[i][2], i: i }; return { word: "High", color: FEAR[3][2], i: 3 }; }

  /* newest close shown vs the newest close that should exist: the last weekday before today (Calgary). Returns {have, want} when behind, else null. Exchange holidays are not known, so a holiday can show it once. */
  function closeBehind(haveDate, today) {
    if (!haveDate || !today) return null;
    var d = new Date(today + "T12:00:00Z");
    do { d = new Date(d.getTime() - 86400000); } while (d.getUTCDay() % 6 === 0);
    var want = d.toISOString().slice(0, 10);
    return haveDate < want ? { have: haveDate, want: want } : null;
  }
  window.Anchors = {
    closeBehind: closeBehind,
    term: term, termWord: termWord, fearBand: fearBand, FEAR: FEAR,
    countUp: countUp, sparkline: sparkline, ratioInfo: ratioInfo, dollarRange: dollarRange, collapseRepeats: collapseRepeats, ratioText: ratioText, freshStamp: freshStamp, mt: mt,
    KINDS: KINDS, kindOf: kindOf, short: short, full: full, daysAway: daysAway, daysBetween: daysBetween, inWords: inWords,
    todayCalgary: todayCalgary, thirdFridays: thirdFridays, timesNormal: timesNormal, newsName: newsName, powerName: powerName,
    stateName: stateName, doorsText: doorsText, doorsBars: doorsBars, tag: tag, chip: chip, pct: pct, mv: mv, el: el
  };
}());
