/** Synced stars (per name, no accounts) and the range check (backtest now, live after 100 graded windows). */
const { test, before, after } = require("node:test");
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const os = require("node:os");
const path = require("node:path");

process.env.TURSO_DATABASE_URL = `file:${path.join(os.tmpdir(), `stars-${process.pid}-${Date.now()}.db`)}`;
process.env.TURSO_AUTH_TOKEN = "";
const stars = require("../services/stars");
const bandLog = require("../services/bandLog");

/** a stock chart of n closes ending 2026-12-18 on weekdays only, small steady wobble */
function chart(n, seed = 1) {
  const close = [], dates = [];
  let p = 100, d = new Date("2026-12-18T12:00:00Z");
  const days = [];
  while (days.length < n) { if (d.getUTCDay() % 6) days.push(d.toISOString().slice(0, 10)); d = new Date(d.getTime() - 86400000); }
  days.reverse();
  let s = seed;
  days.forEach((day) => { s = (s * 16807) % 2147483647; p *= 1 + ((s / 2147483647) - 0.5) * 0.03; close.push(+p.toFixed(3)); dates.push(day); });
  return { close, dates, anchors: [] };
}

test("star names: clean, limited, and the same name in any case is one list", async () => {
  assert.equal(stars.cleanName("  Mom  "), "Mom");
  assert.throws(() => stars.cleanName(""), /1 to 20/);
  assert.throws(() => stars.cleanName("<b>x</b>"), /1 to 20/);
  assert.deepEqual(stars.cleanStars(["nvda", "NVDA", "msft", "bad ticker!"]), ["NVDA", "MSFT"]);
  const a = await stars.put("Emci", ["NVDA", "TSM"]);
  assert.equal(a.name, "Emci");
  const b = await stars.get("EMCI");
  assert.deepEqual(b.stars, ["NVDA", "TSM"]);
  await stars.put("emci", ["MU"]);
  assert.deepEqual((await stars.get("Emci")).stars, ["MU"]);
  assert.equal((await stars.get("Emci")).name, "Emci");
  assert.deepEqual(await stars.profiles(), ["Emci"]);
  assert.deepEqual((await stars.get("Nobody")).stars, []);
});

test("two names stay separate and at most 12 names can exist", async () => {
  await stars.put("Mom", ["ORCL"]);
  assert.deepEqual((await stars.get("Emci")).stars, ["MU"]);
  assert.deepEqual((await stars.get("Mom")).stars, ["ORCL"]);
  for (let i = 0; i < 10; i++) await stars.put("Guest" + i, []);
  await assert.rejects(() => stars.put("Thirteenth", []), (e) => e.status === 409);
});

test("the range check stores one band per stock per close date, grades it 5 sessions later, and never re-grades", async () => {
  const full = chart(260), early = { ...full, close: full.close.slice(0, 255), dates: full.dates.slice(0, 255) };
  const first = await bandLog.recordAndGrade({ charts: { NVDA: early }, today: { cards: [] } });
  assert.equal(first.added, 1); assert.equal(first.graded, 0);
  assert.equal((await bandLog.recordAndGrade({ charts: { NVDA: early } })).added, 0);   // same close date: not stored twice
  const second = await bandLog.recordAndGrade({ charts: { NVDA: full } });
  assert.equal(second.graded, 1);                                                     // 255th close + 5 sessions = 260th
  assert.equal(second.added, 1);                                                      // and the new close date got its own band
  const s = await bandLog.summary();
  assert.equal(s.gradedTotal, 1);
  assert.equal(s.mode, "backtest");
  assert.equal(s.live.n, 1);
  assert.equal((await bandLog.recordAndGrade({ charts: { NVDA: full } })).graded, 0);
});

test("backtest pools held-out coverage, and the badge flips to live only at 100 graded windows in 30 days", async () => {
  const doc = { charts: { AMD: chart(700, 3), MU: chart(700, 5) } };
  const bt = await bandLog.saveBacktest(doc);
  assert.equal(bt.stocks, 2);
  assert.ok(bt.windows > 100 && bt.cover > 0.4 && bt.cover <= 1);
  assert.equal((await bandLog.summary()).backtest.stocks, 2);
  // 105 graded windows inside the last 30 days
  const { dbExecute } = require("../db/schema");
  for (let i = 0; i < 105; i++) {
    await dbExecute(`INSERT OR IGNORE INTO band_log (ticker, close_date, made_at, last_close, lo, hi, calibrated, graded_on, outcome_close, inside) VALUES (?, ?, 'x', 100, 95, 105, 1, '2026-12-18', 101, ?)`, ["T" + i, "2026-12-11", i % 4 === 0 ? 0 : 1]);
  }
  const s = await bandLog.summary();
  assert.equal(s.mode, "live");
  assert.ok(s.live.n >= 100 && s.live.share > 0.7 && s.live.share < 0.8);
});

test("stars and the range check need the site login", async () => {
  process.env.STOCKS_SESSION_SECRET = "s".repeat(48);
  process.env.STOCKS_GATE_PASSWORD_HASH = require("../lib/siteGate").hashPassword(crypto.randomBytes(8).toString("hex"));
  const { app } = require("../server");
  const server = await new Promise((r) => { const s = app.listen(0, "127.0.0.1", () => r(s)); });
  try {
    const base = `http://127.0.0.1:${server.address().port}`;
    for (const [m, p] of [["GET", "/api/stars/profiles"], ["GET", "/api/stars/Emci"], ["PUT", "/api/stars/Emci"], ["GET", "/api/calibration"]]) {
      const r = await fetch(base + p, { method: m, redirect: "manual", headers: { "content-type": "application/json" }, body: m === "PUT" ? "{\"stars\":[\"NVDA\"]}" : undefined });
      assert.notEqual(r.status, 200, m + " " + p);
    }
  } finally { server.close(); }
});
