"use strict";
/* Pick chart view (lib/signalChart.js): contract arithmetic, counted odds only, dials default off. */
const { test } = require("node:test");
const assert = require("node:assert/strict");
const sc = require("../lib/signalChart");

const CFG = sc.CFG;
const base = () => ({
  call: "CALL", status: "open", ticker: "TEST", signal_date: "2026-12-08", underlying_close: 100, specialist: "expiry_30_45",
  strategy: "cp_volume_breakout", risk_tier: "Low",
  personality: { label: "Mover", iv: 0.4, iv_rank_pct: 50, implied_move_pct: 2, realized_move_pct: 3 },
  contract: { type: "C", strike: 105, expiry: "2027-01-15", dte: 36.5, iv: 0.5, quote_date: "2026-12-08" },
  checker: { entry_per_share: 2, breakeven_price: 107, move_needed_pct: 7, spread_pct: CFG.pros.maxSpreadPct, cost_per_contract: 200,
    tax_pct_of_premium: CFG.cons.minTimeValuePctOfPremium, tax_per_day: 0.05 },
  odds: { n: 50, enough: true, basis: "strategy_direction", double: CFG.pros.minDoubleChancePct, lose_most: CFG.cons.minLoseMostPct, expected_profit_pct: 4 },
  chart: { closes: [{ date: "2026-12-05", close: 99 }, { date: "2026-12-08", close: 100 }, { date: "bad", close: 1 }] },
});

test("dials are off by default", () => {
  assert.equal(CFG.enabled, false);
  assert.equal(CFG.impliedCone, false);
  assert.equal(sc.chartOn({}), false);
  assert.equal(sc.chartOn({ [CFG.envDial]: "1" }), true);
  assert.equal(sc.view(base(), { env: {} }).cone, null);
});

test("zones are at-expiry contract arithmetic for calls and puts", () => {
  const m = CFG.doublesMultiple;
  assert.deepEqual(sc.zones(base()), { side: "call", strike: 105, breakeven: 107, doubles: 105 + m * 2, expiry: "2027-01-15" });
  const p = base();
  p.contract.type = "P";
  p.checker.breakeven_price = 103;
  assert.equal(sc.zones(p).doubles, 105 - m * 2);
  const missing = base();
  delete missing.checker.entry_per_share;
  assert.equal(sc.zones(missing), null);
});

test("scenarios are the counted odds and add to 100; no cases = none", () => {
  const s = sc.scenarios(base().odds);
  assert.deepEqual(s.map((x) => x.key), ["good", "messy", "bad"]);
  assert.equal(s[0].chance, CFG.pros.minDoubleChancePct);
  assert.equal(s[2].chance, CFG.cons.minLoseMostPct);
  assert.equal(s.reduce((a, x) => a + x.chance, 0), 100);
  assert.equal(sc.scenarios({ n: 0, double: null, lose_most: null }), null);
});

test("cone = close x IV x sqrt(days/365), contract IV first", () => {
  const c = sc.cone(base());
  const move = 100 * 0.5 * Math.sqrt(36.5 / 365);
  assert.equal(c.high, Math.round((100 + move) * 100) / 100);
  assert.equal(c.low, Math.round((100 - move) * 100) / 100);
  const v = sc.view(base(), { env: { [CFG.impliedConeEnvDial]: "1" } });
  assert.deepEqual(v.cone, c);
  const noIv = base();
  delete noIv.contract.iv;
  delete noIv.personality.iv;
  assert.equal(sc.cone(noIv), null);
});

test("closes: only dated numeric rows pass through", () => {
  assert.equal(sc.closes(base()).length, 2);
  assert.deepEqual(sc.closes({}), []);
});

test("pros/cons use config thresholds; NOT YET con unless the tier passed the luck check", () => {
  const { pros, cons } = sc.prosCons(base(), null);
  assert.ok(pros.some((p) => p.text.includes("Doubled in")));
  assert.ok(pros.some((p) => p.text.includes("Tight spread")));
  assert.ok(cons.some((c) => c.text.includes("Lost most")));
  assert.ok(cons.some((c) => c.text.includes("Melts")));
  assert.ok(cons.some((c) => c.text.includes("NOT YET")));
  const below = base();
  below.odds.double = CFG.pros.minDoubleChancePct - 1;
  below.checker.spread_pct = CFG.pros.maxSpreadPct + 1;
  assert.ok(!sc.prosCons(below, null).pros.some((p) => p.text.includes("Doubled in") || p.text.includes("Tight spread")));
  assert.ok(!sc.prosCons(base(), CFG.passVerdict).cons.some((c) => c.text.includes("NOT YET")));
});

test("modifiers carry a source tag; data flags from config", () => {
  const t = base();
  t.checker.spread_pct = CFG.cons.wideSpreadPct;
  t.judge = { conflict: true };
  t.contract.quote_date = "2026-12-01";
  const tags = sc.modifiers(t).map((m) => `${m.tag}:${m.title}`);
  for (const want of ["REAL:setup", "COUNTED:Track record", "MARKET:Mover", "COUNTED:Low risk tier", "REAL:Conflict", "DATA:Wide spread", "DATA:Old quote"])
    assert.ok(tags.includes(want), want);
});

test("view: tier verdict from the scoreboard; NO TRADE gets none", () => {
  const board = { specialists: [{ name: "expiry_30_45", risk_tiers: [{ tier: "Low", verdict: CFG.passVerdict }] }] };
  assert.equal(sc.view(base(), { scoreboard: board, env: {} }).verdict, CFG.passVerdict);
  assert.equal(sc.view(base(), { env: {} }).verdict, null);
  assert.equal(sc.view({ ...base(), call: "NO TRADE" }), null);
});
