/** The swing band check and the chart's honest rules (no arrows, no HTML injection, layers only when data exists). */
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const pub = path.join(__dirname, "..", "public");
const read = (f) => fs.readFileSync(path.join(pub, f), "utf8");
const win = {};
vm.runInNewContext(read("event-chart.js"), { window: win, document: {}, Math, Date });
const EC = win.EventChart;

function walk(n, seed, vol) { let r = seed, v = 100; const o = []; for (let i = 0; i < n; i++) { r = (r * 9301 + 49297) % 233280; v *= 1 + ((r / 233280) - 0.5) * 2 * vol; o.push(v); } return o; }

test("the band check needs 30 windows and says so when it has fewer", () => {
  assert.equal(EC.coneCheck(walk(70, 1, 0.02), null).enough, false);
});

test("the band is learned on older windows and scored on newer ones", () => {
  const c = EC.coneCheck(walk(500, 7, 0.02), 0.07);
  assert.equal(c.enough, true);
  assert.ok(c.k >= 1 && c.k < 3);
  assert.ok(c.nTest > 100 && c.nTest < c.n);
  assert.ok(c.calCoverage >= 0 && c.calCoverage <= 1 && c.rawCoverage >= 0 && c.rawCoverage <= 1);
  assert.ok(Math.abs(c.calCoverage - 0.68) < 0.15, "calibrated band lands near its target out of sample: " + c.calCoverage);
  assert.equal(c.indep, Math.round(c.n / 5));
});

test("chart code draws no up/down arrow and writes no HTML; layers depend on stored data", () => {
  const js = read("event-chart.js");
  assert.doesNotMatch(js, /innerHTML|insertAdjacentHTML|document\.write/);
  assert.doesNotMatch(js, /target price|p_up|p_down/i);
  assert.match(js, /opts\.fear && opts\.fear\.close/);      // Market Fear chip only when the snapshot carries VIX history
  assert.match(js, /pinch|pointerdown/);
  assert.match(read("stock.html"), /id="nextup"/);
});

test("Calendar offers 1W, 2W, 30D and All and prints times in Calgary, not UTC", () => {
  const js = read("calendar.js");
  assert.match(js, /\["1W", 7\], \["2W", 14\], \["30D", 30\]/);
  assert.match(js, /A\.mt\(/);
  assert.doesNotMatch(js, /" UTC"/);
});

test("the band has an inner 50% tier learned the same out-of-sample way", () => {
  const c = EC.coneCheck(walk(500, 11, 0.02), null);
  assert.ok(c.kIn > 0 && c.kIn < c.k);
  const js = read("event-chart.js");
  assert.match(js, /inner 50% · outer 68%/);
  assert.match(js, /68% swing band runs about/);          // plain-text summary for screen readers
  assert.match(read("today.js"), /chips \(SMH\)/);        // a move is never shown without the sector next to it
});
