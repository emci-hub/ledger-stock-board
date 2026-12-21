"use strict";
const test = require("node:test");
const assert = require("node:assert");
const fs = require("fs");
const path = require("path");
const AS = require("../public/ai-stack.js");
const Hot = require("../public/hot.js");
const read = (f) => fs.readFileSync(path.join(__dirname, "..", "public", f), "utf8");

function universe() {
  const rows = fs.readFileSync(path.join(__dirname, "..", "crowd-data", "calendars", "universe_ai.csv"), "utf8")
    .split("\n").filter((l) => l && !l.startsWith("#")).slice(1).map((l) => l.split(","));
  return rows.filter((r) => r[3] !== "pending").map((r) => r[0]);
}

test("the 5 categories cover exactly the frozen 39 names, once each", () => {
  const u = universe();
  assert.strictEqual(AS.CATS.length, 5);
  assert.strictEqual(u.length, 39);
  assert.deepStrictEqual(Object.keys(AS.STOCKS).sort(), u.slice().sort());
  const seen = AS.CATS.reduce((n, c) => n + AS.members(c.id).length, 0);
  assert.strictEqual(seen, 39);
  u.forEach((t) => { assert.ok(AS.catOf(t), t); assert.ok(AS.line(t) && AS.line(t).length > 20, t); });
});

test("company lines never state a direction or a trade", () => {
  Object.values(AS.STOCKS).forEach(([, l]) => assert.doesNotMatch(l, /\b(bullish|bearish|will rise|will fall|buy|sell|undervalued|cheap)\b/i, l));
});

test("temperament: typical week = std of real 5-session moves, Calm / Active / Wild cut-offs", () => {
  assert.strictEqual(AS.temperament(null), null);
  assert.strictEqual(AS.temperament(0.05).word, "Calm");      // 5%
  assert.strictEqual(AS.temperament(0.075).word, "Active");   // 7.5% is the first Active value
  assert.strictEqual(AS.temperament(0.10).word, "Active");
  assert.strictEqual(AS.temperament(0.13).word, "Wild");
  assert.strictEqual(AS.temperament(0.10).weekPct, 10);       // printed as measured, no scaling
});

test("tile brightness steps rise with the multiple of the stock's own usual day", () => {
  assert.deepStrictEqual([null, 0.2, 1, 2, 3].map(AS.tileLevel), [0, 0, 1, 2, 3]);
});

test("Hot.dailySd needs 20 usable returns and reads the last 60 sessions", () => {
  assert.strictEqual(Hot.dailySd({ close: [1, 2, 3] }), null);
  const close = []; let p = 100;
  for (let i = 0; i < 80; i++) { p *= i % 2 ? 1.01 : 0.99; close.push(p); }
  const sd = Hot.dailySd({ close });
  assert.ok(sd > 0.009 && sd < 0.012, String(sd));
});

test("Hot.weekSd measures real overlapping 5-session moves, not a scaled daily number", () => {
  assert.strictEqual(Hot.weekSd({ close: [1, 2, 3] }), null);
  // +1% every day: every 5-day move is identical, so the spread is 0 (a sqrt-5 scaling of daily moves would not say that)
  const up = []; let p = 100; for (let i = 0; i < 80; i++) { p *= 1.01; up.push(p); }
  assert.ok(Hot.weekSd({ close: up }) < 1e-9);
  // alternating +-5%: 5-day moves flip between two values, spread is about 5%
  const zz = []; p = 100; for (let i = 0; i < 80; i++) { p *= i % 2 ? 1.05 : 0.95; zz.push(p); }
  const w = Hot.weekSd({ close: zz });
  assert.ok(w > 0.04 && w < 0.06, String(w));
});

test("stars: any number, kept in the browser, unknown names ignored, starter trio exists", () => {
  const store = {}; global.localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = v; } };
  const w = AS.getStars; // uses root.localStorage = globalThis in Node
  assert.deepStrictEqual(w(), []);
  AS.setStars(["nvda", "MSFT", "ZZZZ"]);
  assert.deepStrictEqual(AS.getStars(), ["NVDA", "MSFT"]);
  for (const t of Object.keys(AS.STOCKS)) AS.toggleStar(t);   // no cap
  assert.ok(AS.getStars().length >= 37);
  assert.strictEqual(AS.isStarred("NVDA"), false);            // toggled off
  assert.deepStrictEqual(AS.STARTERS, ["NVDA", "MSFT", "TSM"]);
  assert.ok(AS.passesCat("AMD", "chips") && !AS.passesCat("AMD", "fabs") && AS.passesCat("AMD", "all"));
  delete global.localStorage;
});

test("Today, Stock and Calendar load the AI Stack script after Hot, and Today has the how-to card + heatmap hooks", () => {
  for (const [page, js] of [["today.html", "today.js"], ["stock.html", "stock-page.js"], ["calendar.html", "calendar.js"]]) {
    const h = read(page);
    assert.ok(h.indexOf("/hot.js") > 0 && h.indexOf("/ai-stack.js") > h.indexOf("/hot.js") && h.indexOf("/ai-stack.js") < h.indexOf("/" + js), page);
    assert.match(h, /ai-stack\.css/);
    assert.match(h, /id="cats"/, page);
  }
  const t = read("today.html");
  assert.match(t, /id="howto"/); assert.match(t, /id="howto-open"/); assert.match(t, /id="heat"/);
  assert.match(read("stock.html"), /id="ev-id"/);
  assert.match(read("today.js"), /ledger:howto-done/);
});

test("new UI code never says up or down for tomorrow", () => {
  for (const f of ["ai-stack.js", "today.js", "calendar.js", "stock-page.js"]) {
    assert.doesNotMatch(read(f).replace(/\/\*[\s\S]*?\*\//g, ""), /\b(bullish|bearish|will rise|will fall|buy now|sell now)\b/i, f);
  }
});
