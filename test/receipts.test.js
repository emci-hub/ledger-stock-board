/** Past Results receipts: validation, never-regrade, honest counts, no "edge" word, no Up/Down grading. */
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

process.env.TURSO_DATABASE_URL = `file:${path.join(os.tmpdir(), `receipts-${process.pid}-${Date.now()}.db`)}`;
process.env.TURSO_AUTH_TOKEN = "";
const R = require("../services/receipts");

const doc = (o) => ({ schema: "ledger-receipts/1", moves: [], trades: [], ...o });
const trade = (o) => ({ id: "NVDA|2026-12-23|50d|C|near", ticker: "NVDA", entry_date: "2026-12-23", horizon: "50d", type: "C", strike_key: "near", strike: 180, expiry: "2027-02-19", dte: 58, spot: 178, entry_ask: 10, iv_rank: 20, bucket: "cheap", grades: {}, ...o });

test("a bad document is refused with the field names, nothing stored", async () => {
  await assert.rejects(() => R.save({ schema: "x" }), (e) => e instanceof R.ReceiptsError);
  await assert.rejects(() => R.save(doc({ moves: [{ ticker: "nv dia", date: "x", kind: "nope", called: "" }] })), (e) => e.errors.length >= 3);
  await assert.rejects(() => R.save(doc({ trades: [trade({ entry_ask: 0 })] })), (e) => e.errors.includes("trades[0].entry_ask"));
});

test("move receipts: the plain hit rate, Building sample under 20, mid IV is shown but never counted", async () => {
  const rows = [];
  for (let i = 0; i < 18; i++) rows.push({ ticker: "NVDA", date: `2026-01-${String(i + 1).padStart(2, "0")}`, kind: "iv_cheap", called: "Cheap IV (<25)", expected_pct: 4, actual_pct: i < 11 ? 6 : 2, hit: i < 11, horizon_days: 5 });
  rows.push({ ticker: "NVDA", date: "2026-02-01", kind: "iv_mid", called: "Mid IV", expected_pct: 4, actual_pct: 3, hit: null, horizon_days: 5 });
  await R.save(doc({ moves: rows }));
  const a = await R.lookup({ ticker: "NVDA", topic: "iv_cheap" });
  assert.equal(a.moves.headline, "11 of 18 hit (61%)");
  assert.equal(a.moves.badge, R.CFG.building_label);
  assert.equal(a.title, "NVDA \u2014 Cheap IV (<25)");
  const m = await R.lookup({ ticker: "NVDA", topic: "iv_mid" });
  assert.equal(m.moves.n, 0);
  assert.equal(m.moves.shown, 1);
  assert.equal(m.moves.headline, "No graded calls yet");
  const s = R.summarizeMoves(Array.from({ length: 20 }, (_, i) => ({ hit: i % 2 })));
  assert.equal(s.badge, null);
});

test("option receipts: entry stays, graded +N never changes, hit rates and the Cheap / Mid / Expensive groups", async () => {
  const g5 = { status: "graded", date: "2026-12-31", bid: 13, ret_pct: 30 };
  await R.save(doc({ trades: [trade({ grades: { 5: g5 } })] }));
  await R.save(doc({ trades: [trade({ entry_ask: 99, grades: { 5: { status: "graded", date: "2027-01-02", bid: 1, ret_pct: -90 }, 10: { status: "graded", date: "2027-01-08", bid: 16, ret_pct: 60 } } })] }));
  const o = await R.lookup({ ticker: "NVDA", topic: "options", type: "C", horizon: "50d" });
  const t = o.options.stock.trades[0];
  assert.equal(t.entry_ask, 10);
  assert.equal(t.grades[5].ret_pct, 30);
  assert.equal(t.grades[10].ret_pct, 60);
  const h = o.options.stock.horizons;
  assert.equal(h[5].graded, 1);
  assert.equal(h[5].clears[20].pct, 100);
  assert.equal(h[5].clears[50].pct, 0);
  assert.equal(h[1].graded, 0);
  assert.equal(o.options.stock.buckets.cheap.logged, 1);
  assert.equal(o.options.stock.buckets.expensive.logged, 0);
  assert.match(o.options.stock.badge, /Live paper log started Dec 23, 2026 \u2014 building sample/);
  assert.equal(o.footer, R.CFG.footer);
});

test("the receipts code and config never use the word edge and never grade Up or Down", () => {
  for (const f of ["../services/receipts.js", "../config/receipts.json", "../public/receipts.js", "../public/receipts.css"]) {
    const p = path.join(__dirname, f);
    if (!fs.existsSync(p)) continue;
    const src = fs.readFileSync(p, "utf8");
    assert.ok(!/\bedge\b/i.test(src), `${f} says edge`);
    assert.ok(!/\b(bullish|bearish|went up|went down)\b/i.test(src), `${f} grades a direction`);
  }
});

test("topic iv picks the bucket from the rank with the config thresholds; no rank is the context-only group", async () => {
  assert.equal(R.resolveTopic("iv", "10"), "iv_cheap");
  assert.equal(R.resolveTopic("iv", 25), "iv_mid");
  assert.equal(R.resolveTopic("iv", 75.5), "iv_expensive");
  assert.equal(R.resolveTopic("iv", null), "iv_mid");
  assert.equal(R.resolveTopic("big", 1), "big");
  const a = await R.lookup({ ticker: "NVDA", topic: "iv", rank: 12 });
  assert.equal(a.topic, "iv_cheap");
  assert.match(a.baseline, /32%/);
  assert.ok(a.options.all_stocks.buckets.cheap);
});
