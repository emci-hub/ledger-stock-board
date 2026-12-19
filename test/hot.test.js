"use strict";
const test = require("node:test");
const assert = require("node:assert");
const Hot = require("../public/hot.js");

const dB = (a, b) => Math.round((new Date(b + "T12:00:00Z") - new Date(a + "T12:00:00Z")) / 86400000);
const flat = (n, jump) => { const c = [100]; for (let i = 1; i < n; i++) c.push(c[i - 1] * (1 + (i % 2 ? 0.004 : -0.004))); if (jump) c.push(c[c.length - 1] * (1 + jump)); return c; };
const chart = (close, vol) => ({ dates: close.map((_, i) => "d" + i), close, vol });
const TODAY = "2026-12-19";

test("hot needs at least two of four plain signals, and names each one", () => {
  const card = { ticker: "MU", big_move: { p_big: 0.3, base_rate: 0.15, stale: false }, events: [{ lands: "2026-12-22", label: "Earnings" }] };
  const f = Hot.facts(card, chart(flat(80, 0.001), Array(80).fill(1)), TODAY, dB);
  assert.deepStrictEqual(f.signals.map((s) => s.id), ["swing", "date"]);
  assert.ok(f.hot);
  const one = Hot.facts({ ticker: "X", events: [{ lands: "2026-12-22", label: "Earnings" }] }, chart(flat(80), Array(80).fill(1)), TODAY, dB);
  assert.strictEqual(one.n, 1); assert.ok(!one.hot);
});

test("a stale guess never counts as a signal", () => {
  const f = Hot.facts({ ticker: "A", big_move: { p_big: 0.4, base_rate: 0.1, stale: true } }, chart(flat(80), Array(80).fill(1)), TODAY, dB);
  assert.strictEqual(f.n, 0);
});

test("a big day versus the stock's own normal and busy volume both fire", () => {
  const vol = Array(80).fill(1); vol[vol.length - 1] = 2.2;
  const f = Hot.facts({ ticker: "B" }, chart(flat(80, 0.05), vol), TODAY, dB);
  assert.deepStrictEqual(f.signals.map((s) => s.id).sort(), ["move", "volume"]);
  assert.ok(f.day.pct > 4 && f.day.x >= 2);
});

test("missing data fires nothing and never throws", () => {
  const f = Hot.facts({ ticker: "C" }, null, TODAY, dB);
  assert.strictEqual(f.n, 0); assert.strictEqual(f.day, null);
});

test("window-period items and past dates are not 'next up'", () => {
  const f = Hot.facts({ ticker: "D", events: [{ lands: "2026-12-18", label: "Old" }, { lands: "2026-12-20", label: "Healing window", precision: "window" }] }, null, TODAY, dB);
  assert.strictEqual(f.next, null);
});

test("rank puts the most signals first and never mentions direction", () => {
  const cards = [{ ticker: "ZZ", events: [] }, { ticker: "MU", big_move: { p_big: 0.3, base_rate: 0.1, stale: false }, events: [{ lands: "2026-12-21", label: "Earnings" }] }];
  const r = Hot.rank(cards, { MU: chart(flat(80), Array(80).fill(1)) }, TODAY, dB);
  assert.strictEqual(r.list[0].ticker, "MU"); assert.deepStrictEqual(r.hot.map((x) => x.ticker), ["MU"]);
  assert.ok(!/\b(up|down|bull|bear|rise|fall|buy|sell)\b/i.test(JSON.stringify(r.list.map((x) => x.signals))));
});
