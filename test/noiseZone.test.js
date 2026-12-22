/** Noise zone & size sandbox: arithmetic on the page's own numbers, never a stop level or an order. */
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
global.window = undefined;
const NZ = require("../public/noise-zone.js");

test("room, level, shares and cost for $100 of risk on a $55 stock with a 13.6% swing", () => {
  const c = NZ.calc({ price: 55, movePct: 13.6363636, risk: 100, buffer: 1 });
  assert.ok(Math.abs(c.room - 7.5) < 0.001);
  assert.ok(Math.abs(c.down - 47.5) < 0.001 && Math.abs(c.up - 62.5) < 0.001);
  assert.equal(c.shares, 13);
  assert.ok(Math.abs(c.cost - 715) < 0.001);
});

test("1.5x room means fewer shares for the same dollar risk", () => {
  const a = NZ.calc({ price: 55, movePct: 13.6363636, risk: 100, buffer: 1 }), b = NZ.calc({ price: 55, movePct: 13.6363636, risk: 100, buffer: 1.5 });
  assert.equal(b.shares, 8);
  assert.ok(b.shares < a.shares);
});

test("1.5x wider swings than usual reads as about 33% fewer shares", () => {
  const c = NZ.calc({ price: 55, movePct: 13.6363636, risk: 100, buffer: 1, ratio: 1.5 });
  assert.deepEqual(c.change, { word: "fewer", pct: 33 });
  const l = NZ.lines(c, 100);
  assert.match(l.compare, /1\.5\u00D7 usual/);
  assert.match(l.compare, /about 33% fewer shares for the same \$100 risk/);
  assert.equal(NZ.calc({ price: 55, movePct: 10, risk: 100, ratio: 0.8 }).change.word, "more");
  assert.equal(NZ.calc({ price: 55, movePct: 10, risk: 100, ratio: 1.0 }).change.word, "same");
});

test("less than one share is said plainly, and bad inputs give nothing", () => {
  assert.match(NZ.lines(NZ.calc({ price: 800, movePct: 10, risk: 50 }), 50).size, /less than 1 share/);
  assert.equal(NZ.calc({ price: 0, movePct: 10, risk: 50 }), null);
  assert.equal(NZ.calc({ price: 50, movePct: 10, risk: -5 }), null);
  assert.equal(NZ.swingRatio([1, 2, 3]), null);
});

test("swing ratio compares the last 10 days with the 60 before", () => {
  const calm = [], wild = [];
  let a = 100, b = 100;
  for (let i = 0; i < 70; i++) { a *= 1 + (i % 2 ? 0.004 : -0.004); b *= 1 + (i % 2 ? 0.004 : -0.004); calm.push(a); wild.push(b); }
  for (let i = 0; i < 10; i++) { a *= 1 + (i % 2 ? 0.004 : -0.004); calm.push(a); b *= 1 + (i % 2 ? 0.012 : -0.012); wild.push(b); }
  assert.ok(Math.abs(NZ.swingRatio(calm) - 1) < 0.1);
  assert.ok(NZ.swingRatio(wild) > 2.5);
});

test("wording: the honest footer, no stop-level instruction, no 'edge'", () => {
  const js = fs.readFileSync(path.join(__dirname, "..", "public", "noise-zone.js"), "utf8");
  assert.match(js, /Math sandbox for learning, not trade advice or an order\. Stops do not protect against overnight gaps \(like earnings\)\./);
  assert.doesNotMatch(js, /set your stop|put your stop|place your stop/i);
  assert.doesNotMatch(js, /\bedge\b/i);
  assert.doesNotMatch(js, /innerHTML|insertAdjacentHTML/);
  assert.match(fs.readFileSync(path.join(__dirname, "..", "public", "stock.html"), "utf8"), /noise-zone\.js/);
});
