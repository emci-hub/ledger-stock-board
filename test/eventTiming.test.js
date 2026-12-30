/** Event Timing card: plain sentences from stored numbers, n on every figure, no direction call, no options claim, no buy/sell day. */
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
global.window = undefined;
const ET = require("../public/event-timing.js");

const card = {
  normal_day_pct: 2.2, n_earn: 12, unknown_timing: 0,
  runup: { 14: { n: 12, x: 0.9, small: true }, 10: { n: 12, x: 0.84, small: true }, 5: { n: 12, x: 0.99, small: true }, 1: { n: 12, x: 0.61, small: true } },
  anchor: { n: 12, x: 1.96, small: true, share_above_1: 0.7, last4: [{ date: "2026-02-26", move_pct: -5.5, x: 2.5 }, { date: "2026-05-21", move_pct: -1.8, x: 0.8 }] },
  after_earnings: { n: 12, x: 0.98, share_above_1: 0.5, small: true },
  after_big: { n: 16, x: 0.84, share_above_1: 0.38, small: true },
};

test("the three facts read in plain words with n", () => {
  const L = ET.lines(card, null);
  assert.match(L.runupSum, /Usually a calm run-up: swings ran 0\.6\u20131\.0\u00D7 a normal day\. Based on 12 past reports \(small sample\)/);
  assert.equal(L.anchor.big, "2.0\u00D7");
  assert.match(L.anchor.text, /\u00B14\.3% vs \u00B12\.2%\) \u00B7 Based on 12 past times/);
  assert.equal(L.last4.length, 2);
  assert.match(L.after, /about usual \(1\.0\u00D7 a normal day, 6 of 12 stayed above normal; Based on 12 past times\) \(small sample\)/);
  assert.match(L.afterBig, /cooled down/);
  assert.match(L.tie, /Share Size Calculator/);
  assert.match(L.tie, /does not protect against a gap/);
});

test("too few cases shows no number", () => {
  const L = ET.lines({ normal_day_pct: 2, runup: {}, anchor: { n: 2, too_few: true }, after_earnings: { n: 2, too_few: true }, after_big: null }, null);
  assert.equal(L.anchor.big, null);
  assert.match(L.anchor.text, /Too few past times \(2\)/);
  assert.match(L.after, /too few past times to judge \(only 2\)/);
  assert.equal(L.runupSum, null);
});

test("pool line and missing card", () => {
  const L = ET.lines(card, { anchor: { n: 400, x: 1.9 }, after_earnings: { n: 400, x: 1.1, too_few: false } });
  assert.match(L.pool, /All 39 stocks together: earnings day 1\.9\u00D7 a normal day \(Based on 400 past times\); the week after runs 1\.1\u00D7/);
  assert.equal(ET.lines(null, null), null);
});

test("wording: no edge, no buy/sell day, no options price, direction 50/50, set with textContent", () => {
  const js = fs.readFileSync(path.join(__dirname, "..", "public", "event-timing.js"), "utf8");
  assert.doesNotMatch(js, /\bedge\b/i);
  assert.doesNotMatch(js, /\bbuy on\b|\bsell on\b|best day/i);
  assert.doesNotMatch(js, /innerHTML|insertAdjacentHTML/);
  assert.match(js, /options pricing waits for 2027 chains/);
  assert.match(js, /Direction: 50\/50/);
  const html = fs.readFileSync(path.join(__dirname, "..", "public", "stock.html"), "utf8");
  assert.match(html, /event-timing\.js/);
  assert.match(html, /id="evtiming"/);
});

test("the size calculator is renamed and collapsed behind a button", () => {
  const js = fs.readFileSync(path.join(__dirname, "..", "public", "noise-zone.js"), "utf8");
  assert.match(js, /Share Size Calculator/);
  assert.doesNotMatch(js, /Noise zone & size sandbox"\)/);
  assert.match(js, /det\.hidden = true/);
});
