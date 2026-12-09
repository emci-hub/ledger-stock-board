/**
 * Stock Desk Phase 3 — EOD closes pushed from the owner's machine (ruling B5:
 * the server never runs yfinance). Own table with a source column, so Yahoo and
 * Twelve Data closes never mix unlabelled. Re-pushing a day replaces that day's
 * close for the same source only.
 */
const { getDb, dbExecute, dbAll, dbGet } = require("../db/schema");
const RULES = require("../config/deskPrices.json");
const { normalizeTicker } = require("../lib/faceCard/record");

class DeskPriceError extends Error {
  constructor(status, message, fields) {
    super(message);
    this.status = status;
    this.fields = fields || null;
  }
}

let tablePromise = null;
function ensureDeskPriceTable() {
  if (tablePromise) return tablePromise;
  tablePromise = dbExecute(`
    CREATE TABLE IF NOT EXISTS desk_price_closes (
      ticker TEXT NOT NULL,
      date TEXT NOT NULL,
      close REAL NOT NULL,
      source TEXT NOT NULL,
      pushed_at TEXT NOT NULL,
      PRIMARY KEY (ticker, date, source)
    )`).catch((err) => {
    tablePromise = null;
    throw err;
  });
  return tablePromise;
}

const YMD = /^\d{4}-\d{2}-\d{2}$/;

function validatePush(body) {
  const errors = [];
  const source = String(body?.source || "");
  if (!RULES.sources.includes(source)) errors.push(`source must be one of ${RULES.sources.join(", ")}`);
  const closes = Array.isArray(body?.closes) ? body.closes : null;
  if (!closes || !closes.length) errors.push("closes must be a non-empty list");
  else if (closes.length > RULES.maxClosesPerPush) errors.push(`at most ${RULES.maxClosesPerPush} closes per push`);
  const rows = [];
  (closes || []).forEach((c, i) => {
    const ticker = normalizeTicker(c?.ticker);
    const ok = ticker && YMD.test(String(c?.date || "")) && typeof c?.close === "number" && Number.isFinite(c.close) && c.close > 0;
    if (!ok) errors.push(`closes[${i}] needs ticker, date YYYY-MM-DD and a positive close`);
    else rows.push({ ticker, date: c.date, close: c.close });
  });
  if (errors.length) throw new DeskPriceError(400, "Price push shape is wrong.", errors.slice(0, 20));
  return { source, rows };
}

async function storeCloses(body, now = new Date()) {
  await ensureDeskPriceTable();
  const { source, rows } = validatePush(body);
  const at = new Date(now).toISOString();
  const stmts = rows.map((r) => ({
    sql: `INSERT INTO desk_price_closes (ticker, date, close, source, pushed_at) VALUES (?, ?, ?, ?, ?)
          ON CONFLICT (ticker, date, source) DO UPDATE SET close = excluded.close, pushed_at = excluded.pushed_at`,
    args: [r.ticker, r.date, r.close, source, at],
  }));
  for (let i = 0; i < stmts.length; i += 500) await getDb().batch(stmts.slice(i, i + 500), "write");
  return { ok: true, source, stored: rows.length, tickers: [...new Set(rows.map((r) => r.ticker))].length, pushedAt: at };
}

/** Newest-last closes for the chart, one source (the newest-pushed source for that ticker). */
async function getHistory(ticker, limit = RULES.chartHistoryBars) {
  await ensureDeskPriceTable();
  const latest = await dbGet(
    `SELECT source FROM desk_price_closes WHERE ticker = ? ORDER BY date DESC, pushed_at DESC LIMIT 1`,
    [ticker]
  );
  if (!latest) return { source: null, closes: [] };
  const rows = await dbAll(
    `SELECT date, close, pushed_at FROM desk_price_closes WHERE ticker = ? AND source = ? ORDER BY date DESC LIMIT ?`,
    [ticker, latest.source, limit]
  );
  return {
    source: latest.source,
    sourceLabel: RULES.sourceLabels[latest.source] || latest.source,
    closes: rows.reverse().map((r) => ({ date: r.date, close: Number(r.close) })),
    pushedAt: rows.length ? rows[0].pushed_at : null,
  };
}

module.exports = { DeskPriceError, ensureDeskPriceTable, storeCloses, getHistory, validatePush };
