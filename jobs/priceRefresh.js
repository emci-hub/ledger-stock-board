/**
 * Price-only refresh (Stock Desk chunk 1a, ruling B1).
 *
 * The 07:00 and 13:00 UTC crons used to return early when AI was paused, so
 * prices froze along with the AI work. This job is the mechanical half on its
 * own: pull the live board's daily bars from Twelve Data and write them to the
 * cache + price_history_log. It never calls discovery, Gemini or Claude.
 *
 * server.js runs it only while AI is paused. With AI on, refreshBoard() already
 * pulls prices first, so running both would spend Twelve Data credits twice.
 *
 * Dependencies are injectable so the test can prove no AI module is touched.
 */

function defaultDeps() {
  const { getActiveBoardTickers } = require("../lib/boardPicks");
  const { prefetchBoardPrices } = require("../services/boardBatchPrefetch");
  const { createQuotaBudget, runWithBudget } = require("../services/quotaBudget");
  const { recordJobRun } = require("../services/jobRuns");
  const { tryAcquireAdminLock, releaseAdminLock } = require("../services/adminActionLock");
  return {
    getActiveBoardTickers,
    prefetchBoardPrices,
    createQuotaBudget,
    runWithBudget,
    recordJobRun,
    tryAcquireAdminLock,
    releaseAdminLock,
  };
}

/**
 * @param {object} options
 * @param {string} options.jobId   job_runs id to record under
 * @param {boolean} options.force  true = re-pull every ticker; false = only stale prices
 */
async function runPriceRefresh(options = {}, injected = null) {
  const deps = injected || defaultDeps();
  const jobId = options.jobId || "price_refresh";
  const force = Boolean(options.force);

  const lock = deps.tryAcquireAdminLock("board_refresh");
  if (!lock.ok) {
    const summary = `skipped — ${lock.message || "another refresh is running"}`;
    await deps.recordJobRun(jobId, { ok: true, summary }).catch(() => {});
    return { ok: false, skipped: true, summary };
  }

  try {
    const tickers = await deps.getActiveBoardTickers();
    const budget = await deps.createQuotaBudget();
    const outcomes = { refreshedFields: [], skippedNoQuota: [], skippedReserveProtected: [] };
    const result = await deps.runWithBudget(budget, outcomes, () =>
      deps.prefetchBoardPrices(tickers, { force })
    );
    const summary = `price-only (AI paused) · written=${result.priceWritten}/${result.priceTickers.length} · missing=${result.missing.length} · TD credits=${result.twelveCredits}`;
    await deps.recordJobRun(jobId, { ok: result.missing.length === 0, summary, detail: result }).catch(() => {});
    return { ok: true, ...result, summary };
  } catch (err) {
    const summary = `price-only failed: ${err.message}`;
    await deps.recordJobRun(jobId, { ok: false, summary }).catch(() => {});
    return { ok: false, error: err.message, summary };
  } finally {
    deps.releaseAdminLock("board_refresh");
  }
}

module.exports = { runPriceRefresh };
