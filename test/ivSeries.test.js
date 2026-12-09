/**
 * Stock Desk Phase 6 — the Desk-owned 30-day ATM IV series and its percentile
 * (one printed definition, config/deskOptions.json).
 */
const { test } = require("node:test");
const assert = require("node:assert/strict");
const { atmByExpiry, atmIv30, ivPercentile, IV_SERIES } = require("../lib/faceCard/ivSeries");

const D = "2026-01-05";
const shift = (ymd, n) => new Date(Date.parse(`${ymd}T00:00:00Z`) + n * 86400000).toISOString().slice(0, 10);
function chain(spec) {
  // spec: [{dte, iv}] → calls and puts at three strikes around 100; ATM strike 100 carries the iv.
  const rows = [];
  for (const { dte, iv, putIv } of spec) {
    for (const strike of [90, 100, 110]) {
      rows.push({ expiry: shift(D, dte), strike, type: "C", iv: strike === 100 ? iv : iv + 0.2 });
      rows.push({ expiry: shift(D, dte), strike, type: "P", iv: strike === 100 ? (putIv ?? iv) : iv + 0.2 });
    }
  }
  return rows;
}

test("ATM per expiry: nearest strike to the underlying, call and put averaged", () => {
  const atm = atmByExpiry(chain([{ dte: 20, iv: 0.4, putIv: 0.5 }]), 101, D);
  assert.equal(atm.length, 1);
  assert.equal(atm[0].strike, 100);
  assert.ok(Math.abs(atm[0].iv - 0.45) < 1e-12);
});

test("30-day value interpolates total variance between the bracketing expiries", () => {
  const r = atmIv30(chain([{ dte: 20, iv: 0.4 }, { dte: 40, iv: 0.5 }, { dte: 90, iv: 0.9 }]), 100, D);
  // w20 = 0.16×20 = 3.2, w40 = 0.25×40 = 10 → w30 = 6.6 → iv30 = √(6.6/30)
  assert.ok(Math.abs(r.iv - Math.sqrt(6.6 / IV_SERIES.targetDays)) < 1e-12);
  assert.equal(r.near.dte, 20);
  assert.equal(r.far.dte, 40);
});

test("no bracketing pair → no value (never extrapolated); no underlying → no value", () => {
  assert.equal(atmIv30(chain([{ dte: 40, iv: 0.5 }, { dte: 60, iv: 0.6 }]), 100, D).iv, null);
  assert.equal(atmIv30(chain([{ dte: 20, iv: 0.4 }, { dte: 40, iv: 0.5 }]), null, D).iv, null);
});

test("percentile = share of prior observations below today's, needs the minimum history", () => {
  const mk = (n, f) => Array.from({ length: n }, (_, i) => ({ date: shift(D, i), iv: f(i) }));
  const thin = mk(IV_SERIES.minHistoryObs, (i) => i / 100); // min-1 prior + today
  const p0 = ivPercentile(thin, thin[thin.length - 1].date);
  assert.equal(p0.pct, null);
  assert.match(p0.reason, /prior observations/);

  const s = mk(100, (i) => (i + 1) / 100); // .01 … 1.00 ascending
  s.push({ date: shift(D, 100), iv: 0.5 });
  const p = ivPercentile(s, shift(D, 100));
  assert.equal(p.obs, 100);
  assert.equal(p.pct, 49); // .01 … .49 are below .50
});

test("percentile looks back at most the configured number of observations", () => {
  const n = IV_SERIES.percentileLookbackObs + 50;
  const s = Array.from({ length: n }, (_, i) => ({ date: shift(D, i), iv: 1 }));
  s.push({ date: shift(D, n), iv: 2 });
  assert.equal(ivPercentile(s, shift(D, n)).obs, IV_SERIES.percentileLookbackObs);
});
