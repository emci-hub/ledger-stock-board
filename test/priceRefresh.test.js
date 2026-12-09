/**
 * Price-only refresh (Stock Desk chunk 1a, ruling B1): runs with AI off and
 * never calls a model.
 */
const { test } = require("node:test");
const assert = require("node:assert/strict");
const os = require("node:os");
const path = require("node:path");
const fs = require("node:fs");

const { runPriceRefresh } = require("../jobs/priceRefresh");

function fakeDeps(overrides = {}) {
  const calls = { prices: [], jobs: [], released: 0 };
  const deps = {
    getActiveBoardTickers: async () => ["AAA", "BBB"],
    prefetchBoardPrices: async (tickers, opts) => {
      calls.prices.push({ tickers, opts });
      return { tickers: tickers.length, priceTickers: tickers, priceWritten: tickers.length, missing: [], httpCalls: 1, twelveCredits: 2 };
    },
    createQuotaBudget: async () => ({}),
    runWithBudget: (_b, _o, fn) => fn(),
    recordJobRun: async (id, r) => calls.jobs.push({ id, ...r }),
    tryAcquireAdminLock: () => ({ ok: true }),
    releaseAdminLock: () => (calls.released += 1),
    ...overrides,
  };
  return { deps, calls };
}

test("price step pulls the live board and records the run", async () => {
  const { deps, calls } = fakeDeps();
  const out = await runPriceRefresh({ jobId: "price_refresh_0700", force: true }, deps);
  assert.equal(out.ok, true);
  assert.deepEqual(calls.prices, [{ tickers: ["AAA", "BBB"], opts: { force: true } }]);
  assert.equal(calls.jobs[0].id, "price_refresh_0700");
  assert.equal(calls.released, 1);
});

test("price step skips politely when another refresh holds the lock", async () => {
  const { deps, calls } = fakeDeps({ tryAcquireAdminLock: () => ({ ok: false, message: "busy" }) });
  const out = await runPriceRefresh({}, deps);
  assert.equal(out.skipped, true);
  assert.equal(calls.prices.length, 0);
});

test("price step failure is recorded and the lock is released", async () => {
  const { deps, calls } = fakeDeps({
    prefetchBoardPrices: async () => {
      throw new Error("quota");
    },
  });
  const out = await runPriceRefresh({}, deps);
  assert.equal(out.ok, false);
  assert.equal(calls.jobs[0].ok, false);
  assert.equal(calls.released, 1);
});

test("real price-only pull with AI off writes prices and makes no AI call", async () => {
  delete process.env.AI_ENABLED;
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "ledger-price-"));
  process.env.TURSO_DATABASE_URL = `file:${path.join(dir, "test.db")}`;

  const { initSchema } = require("../db/schema");
  await initSchema();

  // Count any model call: none may happen.
  const ai = require("../lib/aiProvider");
  let aiCalls = 0;
  ai.generateAnalysis = async () => {
    aiCalls += 1;
  };
  ai.generateJson = async () => {
    aiCalls += 1;
  };

  // Stand in for Twelve Data so the test needs no network or key.
  const dataFetch = require("../services/dataFetch");
  dataFetch.getPriceHistoryFromTwelveDataBatch = async (tickers) => ({
    byTicker: Object.fromEntries(
      tickers.map((t) => [t, { ticker: t, price: { current: 10, latestTradingDay: "2026-12-08" } }])
    ),
    httpCalls: 1,
    credits: tickers.length,
  });
  delete require.cache[require.resolve("../services/boardBatchPrefetch")];
  const { prefetchBoardPrices } = require("../services/boardBatchPrefetch");

  const result = await prefetchBoardPrices(["AAA", "BBB"], { force: true });
  assert.equal(result.priceWritten, 2);
  assert.deepEqual(result.missing, []);
  assert.equal(aiCalls, 0);

  const { getStockCacheEntry } = require("../services/cache");
  const entry = await getStockCacheEntry("AAA");
  assert.equal(entry.data.quote.price.current, 10);
});
