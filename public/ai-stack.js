/* AI Stack: the plain-English map of the frozen 39 names, shared by Today, Stock and Calendar.
   Static, hand-written facts only: no API, no model, no AI. Works in the browser (window.AiStack) and in Node (require).
   - 5 categories (the 9 universe layers in calendars/universe_ai.csv folded into 5 plain groups)
   - one sentence per company ("what it does"), checked by emci in the PR
   - temperament (Calm / Active / Wild) from the stock's own last 60 sessions
   - starred names, kept in this browser only (localStorage), nothing is sent anywhere
   Direction is never stated here. Temperament says how far a stock usually moves in a week, not which way. */
(function (root) {
  "use strict";

  var CATS = [
    { id: "fabs", name: "Equipment & Fabs", short: "Fabs", color: "#7fb6ff", blurb: "The machines, software and factories that make chips." },
    { id: "chips", name: "AI Chips & Memory", short: "Chips", color: "#3ee0ff", blurb: "The processors that run AI, and the memory and storage that feed them." },
    { id: "net", name: "Servers & Networking", short: "Servers", color: "#b79bff", blurb: "The servers, switches and cables that tie the chips together." },
    { id: "power", name: "Power & Cooling", short: "Power", color: "#ffb454", blurb: "The electricity and cooling that keep data centers running." },
    { id: "cloud", name: "Cloud & AI Labs", short: "Cloud", color: "#6fd6a0", blurb: "The companies that rent out AI computing or build the AI itself." }
  ];

  /* ticker: [category id, one plain sentence] */
  var STOCKS = {
    NVDA: ["chips", "Designs the graphics chips that most AI models are trained and run on."],
    AMD: ["chips", "Makes processors and AI chips that compete with NVIDIA and Intel."],
    AVGO: ["chips", "Builds custom AI chips for big tech and the networking chips that link them."],
    MRVL: ["chips", "Makes custom data-center chips and the networking chips that move AI data."],
    ARM: ["chips", "Licenses the chip blueprints used in nearly every phone and a growing share of servers."],
    MU: ["chips", "Makes the memory that feeds data to AI chips."],
    SNDK: ["chips", "Makes flash storage (SSDs) used in data centers and devices."],
    WDC: ["chips", "Makes hard drives that store the huge data sets behind AI."],
    STX: ["chips", "Makes high-capacity hard drives for data centers."],
    TSM: ["fabs", "Makes other companies' chips for a fee, including most of the top AI chips."],
    INTC: ["fabs", "Designs its own PC and server chips and is building a factory business for others."],
    ASML: ["fabs", "Sole maker of the machines needed to print the most advanced chips."],
    AMAT: ["fabs", "Sells the machines that deposit and etch the layers inside chips."],
    LRCX: ["fabs", "Sells etching and deposition machines used to build memory and logic chips."],
    KLAC: ["fabs", "Sells inspection tools that find defects while chips are being made."],
    SNPS: ["fabs", "Sells the software engineers use to design and test new chips."],
    CDNS: ["fabs", "Sells chip-design and testing software, a rival to Synopsys."],
    ANET: ["net", "Makes the fast network switches inside big cloud data centers."],
    CRDO: ["net", "Makes the fast connection chips and cables between servers."],
    ALAB: ["net", "Makes chips that keep data moving cleanly between AI chips and memory inside servers."],
    COHR: ["net", "Makes the lasers and optical parts that carry data between AI servers."],
    LITE: ["net", "Makes lasers and optical parts used in data-center and telecom networks."],
    CIEN: ["net", "Makes the equipment that sends internet traffic over long fiber links."],
    SMCI: ["net", "Builds AI server racks, mostly around NVIDIA chips."],
    DELL: ["net", "Sells servers and PCs, including AI servers."],
    CLS: ["net", "Manufactures servers and networking gear for cloud companies."],
    VRT: ["power", "Makes the power and cooling systems that keep data centers running."],
    GEV: ["power", "Makes gas turbines and grid equipment that generate and move electricity."],
    ETN: ["power", "Makes electrical gear that distributes power inside buildings and data centers."],
    CEG: ["power", "Largest US nuclear power producer, selling steady power to data centers."],
    VST: ["power", "Owns power plants and sells electricity, including to data centers."],
    MSFT: ["cloud", "Runs the Azure cloud and is a close partner of OpenAI."],
    GOOGL: ["cloud", "Runs Google Cloud and builds its own Gemini AI models and AI chips."],
    AMZN: ["cloud", "Runs AWS, the largest cloud, and designs its own AI chips."],
    META: ["cloud", "Spends heavily on AI data centers for Facebook, Instagram and its Llama models."],
    ORCL: ["cloud", "Sells cloud services and databases and is building large AI data centers."],
    CRWV: ["cloud", "Rents out NVIDIA chip computing power to AI companies."],
    NBIS: ["cloud", "Rents AI computing power from its own data centers."],
    ANT: ["cloud", "Anthropic, maker of the Claude AI models. It began trading on Nasdaq on Nov 19, 2026, so it has only a few weeks of price history and its numbers are thin."]
  };

  /* Cut-offs set on the real 39 (PC check 2026-12-21, real overlapping 5-session moves, last 60 sessions): typical weeks ranged 3.8% (MSFT) to 16.3% (LITE), median 10.1%.
     Calm under 7.5% and Wild from 13% are about the 20th and 80th percentile: 8 Calm, 22 Active, 9 Wild (ANT, 21 closes, is thin).
     The words compare each stock with the other AI names here, not with the whole market. */
  var TEMPER = { calmBelow: 7.5, wildFrom: 13, lookback: 60 };   // percent, typical week
  var STAR_KEY = "ledger:stars";
  var STARTERS = ["NVDA", "MSFT", "TSM"];

  function cat(id) { for (var i = 0; i < CATS.length; i++) if (CATS[i].id === id) return CATS[i]; return null; }
  function catOf(ticker) { var s = STOCKS[String(ticker || "").toUpperCase()]; return s ? cat(s[0]) : null; }
  function line(ticker) { var s = STOCKS[String(ticker || "").toUpperCase()]; return s ? s[1] : null; }
  function members(id) { return Object.keys(STOCKS).filter(function (t) { return STOCKS[t][0] === id; }); }

  /* typical week = std. dev. of the real overlapping 5-session moves in the last 60 sessions (Hot.weekSd), no scaling. Returns {weekPct, level, word} or null. */
  function temperament(weekSd) {
    if (weekSd == null || !isFinite(weekSd)) return null;
    var w = weekSd * 100;
    var level = w < TEMPER.calmBelow ? 0 : w < TEMPER.wildFrom ? 1 : 2;
    return { weekPct: w, level: level, word: ["Calm", "Active", "Wild"][level] };
  }

  /* heatmap tile: plain % move, and how big that is next to the stock's own usual day (brightness steps 0..3) */
  function tileLevel(x) { return x == null ? 0 : x < 0.75 ? 0 : x < 1.5 ? 1 : x < 2.5 ? 2 : 3; }

  /* plain signed percent for a move already in percent units: "+1.2%" / "\u22121.2%" (a real minus sign, never an arrow) */
  function signed(p, d) {
    if (p == null || !isFinite(p)) return "n/a";
    var v = Math.abs(p).toFixed(d == null ? 1 : d), zero = Number(v) === 0;
    return (zero ? "" : p > 0 ? "+" : "\u2212") + v + "%";
  }

  /* ---- stars (browser only) ---- */
  function storage() { try { return root.localStorage || null; } catch (e) { return null; } }
  function getStars() {
    var s = storage(); if (!s) return [];
    try { var v = JSON.parse(s.getItem(STAR_KEY) || "[]"); return Array.isArray(v) ? v.filter(function (t) { return typeof t === "string"; }) : []; } catch (e) { return []; }
  }
  function setStars(list) {
    var s = storage(), clean = [], seen = {};
    list.forEach(function (t) { t = String(t).toUpperCase(); if (!seen[t] && STOCKS[t]) { seen[t] = 1; clean.push(t); } });
    if (s) { try { s.setItem(STAR_KEY, JSON.stringify(clean)); } catch (e) { /* private mode */ } }
    if (root.document && root.CustomEvent) root.document.dispatchEvent(new root.CustomEvent("stars:change", { detail: clean }));
    return clean;
  }
  function isStarred(t) { return getStars().indexOf(String(t).toUpperCase()) >= 0; }
  function toggleStar(t) {
    t = String(t).toUpperCase();
    var cur = getStars(), i = cur.indexOf(t);
    if (i >= 0) cur.splice(i, 1); else cur.push(t);
    return setStars(cur);
  }

  /* ---- small DOM helpers (browser only; text via textContent) ---- */
  function el(tag, cls, text) { var n = root.document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }

  function starButton(ticker) {
    var b = el("button", "as-star", "\u2606");
    b.type = "button";
    function paint() {
      var on = isStarred(ticker);
      b.textContent = on ? "\u2605" : "\u2606";
      b.setAttribute("aria-pressed", on ? "true" : "false");
      b.setAttribute("aria-label", (on ? "Remove " : "Add ") + ticker + (on ? " from" : " to") + " my starred stocks");
      b.title = on ? "Starred. Tap to remove." : "Star this stock";
      b.classList.toggle("on", on);
    }
    b.addEventListener("click", function (e) { e.preventDefault(); e.stopPropagation(); toggleStar(ticker); });
    function onChange() { if (!b.isConnected) { root.document.removeEventListener("stars:change", onChange); return; } paint(); }
    root.document.addEventListener("stars:change", onChange);
    paint();
    return b;
  }
  /* a word that opens its one-sentence plain definition on tap (the shared glossary bubble). key = a glossary.js term. */
  function termBtn(label, key) {
    var g = root.GLOSSARY && root.GLOSSARY.terms && root.GLOSSARY.terms[key];
    if (!g) return root.document.createTextNode(label);
    var b = el("button", "ui-tip as-term", label);
    b.type = "button";
    b.setAttribute("data-tip", g.tip);
    b.setAttribute("data-tech", g.tech);
    b.setAttribute("aria-label", "What is " + g.tech + "? " + label);
    return b;
  }
  function badge(ticker, long) {
    var c = catOf(ticker); if (!c) return null;
    var b = el("span", "as-badge", long ? c.name : c.short);
    b.style.setProperty("--as-c", c.color);
    b.title = c.name + ": " + c.blurb;
    return b;
  }
  function temperBadge(t, long) {
    if (!t) return null;
    var b = el("span", "as-temper lv" + t.level);
    var bars = el("i", "as-bars"); bars.setAttribute("aria-hidden", "true");
    for (var i = 0; i < 3; i++) bars.appendChild(el("u", i <= t.level ? "on" : ""));
    b.appendChild(bars);
    b.appendChild(root.document.createTextNode((long ? "Typical week \u00B1" + t.weekPct.toFixed(0) + "% \u00B7 " : "\u00B1" + t.weekPct.toFixed(0) + "% \u00B7 ") + t.word));
    b.title = "How far this stock usually moves over 5 trading days, measured on its real 5-day moves in the last 60 sessions. Calm / Active / Wild compares it with the other AI stocks here. Not a prediction, and it does not say which way.";
    return b;
  }
  /* category pill row: All stacks + 5 categories + Starred. state = {cat:"all"|id|"stars"}; onChange called after a tap */
  function catPills(box, state, onChange) {
    box.textContent = "";
    var items = [["all", "All stacks"]].concat(CATS.map(function (c) { return [c.id, c.name]; }), [["stars", "\u2605 Starred"]]);
    items.forEach(function (it) {
      var b = el("button", "tdy-pill as-pill", it[1]);
      b.type = "button";
      b.setAttribute("aria-pressed", state.cat === it[0] ? "true" : "false");
      var c = cat(it[0]); if (c) b.style.setProperty("--as-c", c.color);
      b.addEventListener("click", function () { state.cat = it[0]; catPills(box, state, onChange); onChange(); });
      box.appendChild(b);
    });
  }
  /* does a ticker pass the category pill? Starred uses the stars list. */
  function passesCat(ticker, c) {
    if (!c || c === "all") return true;
    if (c === "stars") return isStarred(ticker);
    var k = catOf(ticker); return !!k && k.id === c;
  }
  /* shown when Starred is chosen and nothing is starred yet */
  function starterNote(onAdd) {
    var p = el("div", "as-starter");
    p.appendChild(el("p", null, "No starred stocks yet. Tap \u2606 on any stock to build your own short list, or start with " + STARTERS.join(", ") + "."));
    var b = el("button", "tdy-btn", "Star " + STARTERS.join(", "));
    b.type = "button";
    b.addEventListener("click", function () { setStars(STARTERS); if (onAdd) onAdd(); });
    p.appendChild(b);
    return p;
  }

  var api = { CATS: CATS, STOCKS: STOCKS, TEMPER: TEMPER, STARTERS: STARTERS, cat: cat, catOf: catOf, line: line, members: members,
    temperament: temperament, tileLevel: tileLevel, signed: signed, termBtn: termBtn, getStars: getStars, setStars: setStars, isStarred: isStarred, toggleStar: toggleStar,
    starButton: starButton, badge: badge, temperBadge: temperBadge, catPills: catPills, passesCat: passesCat, starterNote: starterNote };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.AiStack = api;
}(typeof window !== "undefined" ? window : globalThis));
