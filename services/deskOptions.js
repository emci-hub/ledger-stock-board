/**
 * Stock Desk Phase 6 — option quotes and the Desk-owned IV series.
 *
 * Quotes are pushed from the owner's PC (yfinance or the crowd-data store; the
 * server never pulls them). Columns match crowd-data/crowd_data/schema.py.
 * Only the newest few sessions of full chains are kept (Turso size); the daily
 * 30-day ATM IV computed from each chain is kept forever in iv_series, so the
 * percentile history belongs to the Desk from day 1 and survives a vendor switch.
 */
const { getDb, dbExecute, dbAll, dbGet } = require("../db/schema");
const RULES = require("../config/deskOptions.json");
const { normalizeTicker } = require("../lib/faceCard/record");
const { atmIv30, ivPercentile } = require("../lib/faceCard/ivSeries");

class DeskOptionsError extends Error {
  constructor(status, message, fields) {
    super(message);
    this.status = status;
    this.fields = fields || null;
  }
}

let tablePromise = null;
function ensureDeskOptionsTables() {
  if (tablePromise) return tablePromise;
  tablePromise = (async () => {
    await dbExecute(`
      CREATE TABLE IF NOT EXISTS options_quotes (
        ticker TEXT NOT NULL,
        date TEXT NOT NULL,
        expiry TEXT NOT NULL,
        strike REAL NOT NULL,
        type TEXT NOT NULL CHECK (type IN ('C','P')),
        source TEXT NOT NULL,
        bid REAL, ask REAL, mid REAL, volume REAL, open_interest REAL, iv REAL, delta REAL,
        underlying_close REAL,
        pushed_at TEXT NOT NULL,
        PRIMARY KEY (ticker, date, expiry, strike, type, source)
      )`);
    await dbExecute(`
      CREATE TABLE IF NOT EXISTS iv_series (
        ticker TEXT NOT NULL,
        date TEXT NOT NULL,
        iv30 REAL NOT NULL,
        near_expiry TEXT,
        far_expiry TEXT,
        underlying REAL NOT NULL,
        source TEXT NOT NULL,
        series_name TEXT NOT NULL,
        computed_at TEXT NOT NULL,
        PRIMARY KEY (ticker, date)
      )`);
  })().catch((err) => {
    tablePromise = null;
    throw err;
  });
  return tablePromise;
}

const YMD = /^\d{4}-\d{2}-\d{2}$/;
const num = (x) => (typeof x === "number" && Number.isFinite(x) ? x : null);
const TYPE = { C: "C", P: "P", CALL: "C", PUT: "P" };

/** Crowd-data's mid rule: only when both sides are real. */
function midOf(bid, ask) {
  return bid !== null && ask !== null && bid >= 0 && ask > 0 && ask >= bid ? (bid + ask) / 2 : null;
}

function validatePush(body) {
  const errors = [];
  const source = String(body?.source || "");
  if (!RULES.sources.includes(source)) errors.push(`source must be one of ${RULES.sources.join(", ")}`);
  const list = Array.isArray(body?.rows) ? body.rows : null;
  if (!list || !list.length) errors.push("rows must be a non-empty list");
  else if (list.length > RULES.maxRowsPerPush) errors.push(`at most ${RULES.maxRowsPerPush} rows per push`);
  const rows = [];
  (list || []).forEach((r, i) => {
    const ticker = normalizeTicker(r?.ticker);
    const type = TYPE[String(r?.type || "").toUpperCase()];
    const strike = num(r?.strike);
    if (!ticker || !YMD.test(String(r?.date || "")) || !YMD.test(String(r?.expiry || "")) || !type || !(strike > 0)) {
      errors.push(`rows[${i}] needs ticker, date and expiry (YYYY-MM-DD), type C/P and a positive strike`);
      return;
    }
    const bid = num(r.bid);
    const ask = num(r.ask);
    rows.push({
      ticker, date: r.date, expiry: r.expiry, strike, type, bid, ask,
      mid: num(r.mid) ?? midOf(bid, ask),
      volume: num(r.volume), open_interest: num(r.open_interest), iv: num(r.iv), delta: num(r.delta),
      underlying_close: num(r.underlying_close),
    });
  });
  if (errors.length) throw new DeskOptionsError(400, "Options push shape is wrong.", errors.slice(0, 20));
  return { source, rows };
}

async function underlyingFor(ticker, date, rows) {
  const fromRows = rows.map((r) => num(r.underlying_close)).find((x) => x !== null);
  if (fromRows) return fromRows;
  try {
    const row = await dbGet(`SELECT close FROM desk_price_closes WHERE ticker = ? AND date = ? ORDER BY pushed_at DESC LIMIT 1`, [ticker, date]);
    return row ? Number(row.close) : null;
  } catch {
    return null; // price table not created yet
  }
}

/** Recompute one day's IV point from that day's stored chain. */
async function recomputeIv(ticker, date, source, now) {
  const rows = await dbAll(
    `SELECT expiry, strike, type, iv, underlying_close FROM options_quotes WHERE ticker = ? AND date = ? AND source = ?`,
    [ticker, date, source]
  );
  const chain = rows.map((r) => ({ expiry: r.expiry, strike: Number(r.strike), type: r.type, iv: num(r.iv === null ? null : Number(r.iv)), underlying_close: r.underlying_close === null ? null : Number(r.underlying_close) }));
  const underlying = await underlyingFor(ticker, date, chain);
  const res = atmIv30(chain, underlying, date);
  if (res.iv === null) return { ticker, date, iv30: null, reason: underlying === null ? "no underlying close" : res.reason };
  await dbExecute(
    `INSERT INTO iv_series (ticker, date, iv30, near_expiry, far_expiry, underlying, source, series_name, computed_at)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
     ON CONFLICT (ticker, date) DO UPDATE SET iv30 = excluded.iv30, near_expiry = excluded.near_expiry,
       far_expiry = excluded.far_expiry, underlying = excluded.underlying, source = excluded.source,
       series_name = excluded.series_name, computed_at = excluded.computed_at`,
    [ticker, date, res.iv, res.near.expiry, res.far.expiry, underlying, source, RULES.ivSeries.name, new Date(now).toISOString()]
  );
  return { ticker, date, iv30: res.iv, reason: null };
}

/** Keep only the newest chainRetentionSessions quote dates per ticker (iv_series is never pruned). */
async function pruneChains(ticker) {
  await dbExecute(
    `DELETE FROM options_quotes WHERE ticker = ? AND date NOT IN (
       SELECT date FROM (SELECT DISTINCT date FROM options_quotes WHERE ticker = ? ORDER BY date DESC LIMIT ?))`,
    [ticker, ticker, RULES.chainRetentionSessions]
  );
}

async function storeQuotes(body, now = new Date()) {
  await ensureDeskOptionsTables();
  const { source, rows } = validatePush(body);
  const at = new Date(now).toISOString();
  const stmts = rows.map((r) => ({
    sql: `INSERT INTO options_quotes (ticker, date, expiry, strike, type, source, bid, ask, mid, volume, open_interest, iv, delta, underlying_close, pushed_at)
          VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
          ON CONFLICT (ticker, date, expiry, strike, type, source) DO UPDATE SET
            bid = excluded.bid, ask = excluded.ask, mid = excluded.mid, volume = excluded.volume,
            open_interest = excluded.open_interest, iv = excluded.iv, delta = excluded.delta,
            underlying_close = excluded.underlying_close, pushed_at = excluded.pushed_at`,
    args: [r.ticker, r.date, r.expiry, r.strike, r.type, source, r.bid, r.ask, r.mid, r.volume, r.open_interest, r.iv, r.delta, r.underlying_close, at],
  }));
  for (let i = 0; i < stmts.length; i += 500) await getDb().batch(stmts.slice(i, i + 500), "write");

  const days = [...new Set(rows.map((r) => `${r.ticker}|${r.date}`))].map((k) => k.split("|"));
  const iv = [];
  for (const [ticker, date] of days) iv.push(await recomputeIv(ticker, date, source, now));
  for (const ticker of new Set(rows.map((r) => r.ticker))) await pruneChains(ticker);
  return { ok: true, source, stored: rows.length, days: days.length, iv, pushedAt: at };
}

/** Newest quote for one named contract, or null. */
async function getContractQuote(ticker, { expiry, strike, type }) {
  await ensureDeskOptionsTables();
  const t = TYPE[String(type || "").toUpperCase()];
  if (!YMD.test(String(expiry || "")) || num(strike) === null || !t) return null;
  const row = await dbGet(
    `SELECT * FROM options_quotes WHERE ticker = ? AND expiry = ? AND strike = ? AND type = ? ORDER BY date DESC, pushed_at DESC LIMIT 1`,
    [ticker, expiry, strike, t]
  );
  if (!row) return null;
  const n = (k) => (row[k] === null || row[k] === undefined ? null : Number(row[k]));
  return {
    ticker, date: row.date, expiry: row.expiry, strike: n("strike"), type: row.type, source: row.source,
    sourceLabel: RULES.sourceLabels[row.source] || row.source,
    bid: n("bid"), ask: n("ask"), mid: n("mid"), volume: n("volume"), openInterest: n("open_interest"), iv: n("iv"), delta: n("delta"),
    underlying: n("underlying_close"),
  };
}

/** The ticker's IV series and today's percentile (by the one printed definition). */
async function getIvView(ticker) {
  await ensureDeskOptionsTables();
  const rows = await dbAll(`SELECT date, iv30, source FROM iv_series WHERE ticker = ? ORDER BY date DESC LIMIT ?`, [ticker, RULES.ivSeries.percentileLookbackObs + 1]);
  if (!rows.length) return null;
  const series = rows.map((r) => ({ date: r.date, iv: Number(r.iv30) }));
  const latest = series[0];
  const p = ivPercentile(series, latest.date);
  return {
    seriesName: RULES.ivSeries.name,
    definition: RULES.ivSeries.definition,
    percentileDefinition: RULES.ivSeries.percentileDefinition,
    date: latest.date,
    iv30: latest.iv,
    percentile: p.pct,
    observations: p.obs,
    reason: p.reason,
    source: rows[0].source,
  };
}

module.exports = { DeskOptionsError, ensureDeskOptionsTables, storeQuotes, getContractQuote, getIvView, validatePush, midOf };
