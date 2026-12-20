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
  assert.match(js, /dark core, 50%/);
  assert.match(js, /68% swing band runs about/);          // plain-text summary for screen readers
  assert.match(read("today.js"), /chips \(SMH\)/);        // a move is never shown without the sector next to it
});

test("the guess's big-move line is in 'times a normal day', so 3.75 is not 375%", () => {
  const c = EC.coneCheck(walk(600, 11, 0.02), 3.75);
  assert.ok(c.bigShare > 0.005 && c.bigShare < 0.35, "share of windows past 3.75 normal days: " + c.bigShare);
  const js = read("event-chart.js");
  assert.doesNotMatch(js, /lastC \* \(1 [+-] s? ?\*? ?thr\)/);
  assert.match(js, /thr \* sig/);
  assert.match(js, /Math\.max\(0, lo - pad\)/);                 // a price axis never goes below $0
});

test("price ticks are round and inside the range", () => {
  const t = EC.niceTicks(97.4, 131.2, 4);
  assert.ok(t.length >= 3 && t.length <= 7);
  t.forEach((v) => assert.ok(v >= 97.4 && v <= 131.2));
  assert.ok(t.every((v) => Math.abs(v / 5 - Math.round(v / 5)) < 1e-9 || Math.abs(v * 2 - Math.round(v * 2)) < 1e-9));
  assert.deepEqual(Array.from(EC.niceTicks(0, 100, 4)), [0, 25, 50, 75, 100]);
});

test("dates older than the view are not drawn on its first day", () => {
  assert.match(read("event-chart.js"), /a\.date < ch\.dates\[a0\]\) return/);
});

test("the projection fan carries dollar labels, future date ticks and a readout you can scrub into", () => {
  const js = read("event-chart.js");
  assert.match(js, /dollar labels at the fan's right edge/);
  assert.match(js, /function futDate\(q\)/);
  assert.match(js, /the next 5 sessions get date ticks too/);
  assert.match(js, /if \(i >= N\) \{/);                      // readout for a future session: band only, no price
  assert.match(js, /N - 1 \+ \(SIG \? HORIZON : 0\)/);       // scrubbing may reach the last session of the fan
  assert.match(js, /direction 50\/50/);
});

/* ---- better band: three volatility estimates, earnings stretch, picked on held-out history ---- */
function rng(seed) { let s = seed >>> 0; return () => { s = (s * 1664525 + 1013904223) >>> 0; return (s + 0.5) / 4294967296; }; }
function gauss(u) { return Math.sqrt(-2 * Math.log(u())) * Math.cos(2 * Math.PI * u()); }
function dates(n) { const out = []; let d = new Date("2023-01-02T12:00:00Z"); while (out.length < n) { if (d.getUTCDay() % 6) out.push(d.toISOString().slice(0, 10)); d = new Date(d.getTime() + 86400000); } return out; }
function garch(n, seed, spikeAt) {                                  // volatility clusters (GARCH(1,1)); optional earnings days get a 3x shock
  const u = rng(seed), c = [100]; let v = 0.0003, r = 0;
  for (let i = 1; i < n; i++) { v = 0.00002 + 0.1 * r * r + 0.88 * v; r = Math.sqrt(v) * gauss(u) * (spikeAt && spikeAt.has(i) ? 3.5 : 1); c.push(c[i - 1] * Math.exp(r)); }
  return c;
}
test("bandEval needs 100 windows and says so", () => {
  const c = garch(120, 3), r = EC.bandEval(c, dates(120), []);
  assert.equal(r.enough, false);
});
test("on clustered volatility the chosen band is never meaningfully worse than the plain band on the untouched last 30%, and holds near its aim", () => {
  let worse = 0, switched = 0, cover = [];
  for (let seed = 1; seed <= 12; seed++) {
    const c = garch(900, seed * 17), r = EC.bandEval(c, dates(900), []);
    assert.equal(r.enough, true);
    cover.push(r.test.cover); if (r.method !== "flat60") switched++; if (r.gain < -0.03) worse++;
  }
  assert.ok(worse <= 1, "a switch made things >3% worse out of sample in " + worse + " of 12 series");
  assert.ok(cover.every((x) => x > 0.5 && x < 0.9), "held-out coverage stays sane: " + cover.map((x) => x.toFixed(2)).join());
  assert.ok(switched >= 1, "at least some clustered series should pick a newer method");
});
test("the recent-days-weigh-more estimate itself reacts to a calm-to-wild change faster than the 60-day average", () => {
  const u = rng(9), c = [100]; for (let i = 1; i < 400; i++) c.push(c[i - 1] * Math.exp((i < 380 ? 0.005 : 0.03) * gauss(u)));
  const r = EC.bandEval(c, dates(400), []);
  assert.ok(r.sigma.ewma > r.sigma.flat60, "after 20 wild days EWMA " + r.sigma.ewma + " vs 60-day " + r.sigma.flat60);
});
test("when volatility is steady, the plain band is kept (a newer method must beat it by 2% on the held-out stretch)", () => {
  const kept = [];
  for (let seed = 1; seed <= 12; seed++) {
    const u = rng(seed * 31), c = [100]; for (let i = 1; i < 900; i++) c.push(c[i - 1] * Math.exp(0.012 * gauss(u)));
    const r = EC.bandEval(c, dates(900), []); kept.push(r.method === "flat60" || Math.abs(r.gain) < 0.03);
  }
  assert.ok(kept.filter(Boolean).length >= 9, "steady series should not be sold a fancier band: " + kept.join());
});
test("earnings weeks that really run bigger stretch the band; with too few past earnings nothing is stretched", () => {
  const dts = dates(900), spikes = new Set(), earn = [];
  for (let i = 60; i < 880; i += 63) { spikes.add(i); earn.push(dts[i]); }
  const c = garch(900, 5, spikes), r = EC.bandEval(c, dts, earn);
  assert.equal(r.enough, true);
  assert.ok(r.mult > 1.4 && r.mult <= 2.5, "stretch " + r.mult);
  const few = EC.bandEval(c, dts, earn.slice(0, 3));
  assert.equal(few.mult, 1);
});
test("the band note names the method, the held-out coverage and never an arrow", () => {
  const js = read("event-chart.js");
  assert.ok(/Held out, it contained/.test(js) && /chosen on older data and scored on newer data/.test(js) && /we cannot say which is right yet/.test(js));
});
test("sessionsBetween counts weekdays", () => {
  assert.equal(EC.sessionsBetween("2026-12-18", "2026-12-21"), 1);
  assert.equal(EC.sessionsBetween("2026-12-14", "2026-12-18"), 4);
});

test("rangeFor gives the same 5-session band as the chart, with dollars and a target date, and refuses thin history", () => {
  const c = garch(600, 11), d = dates(600);
  const r = EC.rangeFor({ dates: d, close: c, anchors: [] }, null);
  assert.ok(r.lo < c[599] && r.hi > c[599] && r.pct > 0 && r.calibrated === true);
  assert.equal(r.to, EC.weekdayAfter(d[599], 5)); assert.equal(r.lastDate, d[599]);
  assert.ok(Math.abs(Math.log(r.hi / c[599]) + Math.log(r.lo / c[599])) < 1e-9, "symmetric in log terms");
  assert.equal(EC.rangeFor({ dates: d.slice(0, 40), close: c.slice(0, 40), anchors: [] }, null), null);
});
test("an earnings date inside the 5 sessions can only widen the range", () => {
  const dts = dates(900), sp = new Set(), earn = []; for (let i = 60; i < 880; i += 63) { sp.add(i); earn.push({ kind: "earnings", date: dts[i] }); }
  const c = garch(900, 5, sp), ch = { dates: dts, close: c, anchors: earn };
  const plain = EC.rangeFor(ch, null), soon = EC.rangeFor(ch, EC.weekdayAfter(dts[899], 2));
  assert.ok(soon.pct >= plain.pct);
});

test("options move is price x IV x sqrt(days/365) for 5 sessions, and absent without IV", () => {
  assert.ok(Math.abs(EC.optionsMove({ atm_iv: 0.5 }) - 0.5 * Math.sqrt(7 / 365) * 100) < 1e-9);
  assert.equal(EC.optionsMove(null), null);
  assert.ok(read("event-chart.js").includes("vs options"));
});

test("the Volume layer exists for any stock with a volume series, and draws every day against a normal line", () => {
  const js = read("event-chart.js");
  assert.ok(js.includes("ch.vol || []") && js.includes("the 1x (normal) line") && js.includes('"Volume", "end"'));
});
