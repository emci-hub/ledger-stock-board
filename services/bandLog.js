/**
 * Range check: how often did a stock's 5-session close land inside the 68% band the app drew for it?
 * - Backtest: the same band code the pages run (public/event-chart.js bandEval), scored on each stock's untouched last 30% of past windows.
 * - Live: every sync stores the band for each stock's last close; five sessions later the real close is looked up in the stored chart and graded.
 * Nothing here predicts a direction. Display only. A row is never changed after it is graded.
 */
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const { dbExecute } = require("../db/schema");

const AIM = 0.68;
const HORIZON = 5;
const LIVE_MIN = 100;        // graded windows in the last 30 days before the badge says "Live"
const LIVE_DAYS = 30;

let EC = null;
function bandCode() {
  if (EC) return EC;
  const win = {};
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, "..", "public", "event-chart.js"), "utf8"), { window: win, document: {}, Math, Date });
  EC = win.EventChart;
  return EC;
}

let ready;
function ensureTables(exec = dbExecute) {
  if (ready && exec === dbExecute) return ready;
  const p = (async () => {
    await exec(`CREATE TABLE IF NOT EXISTS band_log (
      ticker TEXT NOT NULL, close_date TEXT NOT NULL, made_at TEXT NOT NULL,
      last_close REAL NOT NULL, lo REAL NOT NULL, hi REAL NOT NULL, calibrated INTEGER NOT NULL,
      graded_on TEXT, outcome_close REAL, inside INTEGER,
      PRIMARY KEY (ticker, close_date))`);
    await exec(`CREATE TABLE IF NOT EXISTS band_backtest (id INTEGER PRIMARY KEY CHECK (id = 1), body_json TEXT NOT NULL, updated_at TEXT NOT NULL)`);
  })();
  if (exec === dbExecute) ready = p;
  return p;
}

const nextEarnings = (card, lastDate) => {
  const d = (card && card.events || []).filter((e) => e.kind !== "linked" && /earnings/i.test(String(e.label)) && String(e.lands || "").slice(0, 10) > lastDate)
    .map((e) => String(e.lands).slice(0, 10)).sort()[0];
  return d || null;
};

/** Store today's band for every stock with a chart (once per stock per close date), then grade every older band whose 5th session has closed. */
async function recordAndGrade(doc, { exec = dbExecute, now = () => new Date().toISOString() } = {}) {
  const ec = bandCode(), charts = (doc && doc.charts) || {}, cards = {};
  ((doc && doc.today && doc.today.cards) || []).forEach((c) => { cards[c.ticker] = c; });
  await ensureTables(exec);
  let added = 0, graded = 0;
  for (const t of Object.keys(charts)) {
    const ch = charts[t];
    if (!ch || !Array.isArray(ch.close) || !Array.isArray(ch.dates) || ch.close.length < 62) continue;
    const N = ch.close.length, last = ch.dates[N - 1];
    const band = ec.rangeFor(ch, nextEarnings(cards[t], last));
    if (band && band.calibrated) {
      const r = await exec(`INSERT OR IGNORE INTO band_log (ticker, close_date, made_at, last_close, lo, hi, calibrated) VALUES (?, ?, ?, ?, ?, ?, 1)`,
        [t, last, now(), band.last, band.lo, band.hi]);
      added += Number(r.rowsAffected || 0);
    }
    const open = await exec(`SELECT close_date, lo, hi FROM band_log WHERE ticker = ? AND graded_on IS NULL`, [t]);
    for (const row of open.rows) {
      const i = ch.dates.indexOf(String(row.close_date));
      if (i < 0 || i + HORIZON >= N) continue;
      const c = ch.close[i + HORIZON];
      if (!(c > 0)) continue;
      await exec(`UPDATE band_log SET graded_on = ?, outcome_close = ?, inside = ? WHERE ticker = ? AND close_date = ? AND graded_on IS NULL`,
        [ch.dates[i + HORIZON], c, c >= Number(row.lo) && c <= Number(row.hi) ? 1 : 0, t, String(row.close_date)]);
      graded += 1;
    }
  }
  return { added, graded };
}

/** Pooled held-out coverage of the same band, per stock on its last 30% of past windows. */
function backtest(doc) {
  const ec = bandCode(), charts = (doc && doc.charts) || {};
  let windows = 0, hit = 0, stocks = 0;
  Object.keys(charts).sort().forEach((t) => {
    const ch = charts[t];
    if (!ch || !Array.isArray(ch.close) || ch.close.length < 200) return;
    const last = ch.dates[ch.dates.length - 1];
    const earn = (ch.anchors || []).filter((a) => a.kind === "earnings" && a.date <= last).map((a) => a.date);
    const r = ec.bandEval(ch.close, ch.dates, earn);
    if (!r.enough) return;
    stocks += 1; windows += r.nTest; hit += r.test.cover * r.nTest;
  });
  return stocks ? { stocks, windows, cover: hit / windows, aim: AIM } : null;
}

async function saveBacktest(doc, { exec = dbExecute, now = () => new Date().toISOString() } = {}) {
  await ensureTables(exec);
  const b = backtest(doc);
  if (!b) return null;
  await exec(`INSERT INTO band_backtest (id, body_json, updated_at) VALUES (1, ?, ?) ON CONFLICT(id) DO UPDATE SET body_json = excluded.body_json, updated_at = excluded.updated_at`,
    [JSON.stringify(b), now()]);
  return b;
}

/** What the badge needs. mode is "live" once the last 30 days hold LIVE_MIN graded windows, else "backtest". */
async function summary({ exec = dbExecute } = {}) {
  await ensureTables(exec);
  const bt = await exec(`SELECT body_json, updated_at FROM band_backtest WHERE id = 1`);
  const backtestRow = bt.rows[0] ? { ...JSON.parse(bt.rows[0].body_json), updatedAt: String(bt.rows[0].updated_at) } : null;
  const total = await exec(`SELECT COUNT(*) AS n, COALESCE(SUM(inside), 0) AS k, MAX(graded_on) AS newest FROM band_log WHERE graded_on IS NOT NULL`);
  const newest = total.rows[0].newest ? String(total.rows[0].newest) : null;
  let live = { n: 0, inside: 0, share: null, from: null, to: newest };
  if (newest) {
    const from = new Date(new Date(newest + "T12:00:00Z").getTime() - LIVE_DAYS * 86400000).toISOString().slice(0, 10);
    const w = await exec(`SELECT COUNT(*) AS n, COALESCE(SUM(inside), 0) AS k FROM band_log WHERE graded_on IS NOT NULL AND graded_on > ?`, [from]);
    const n = Number(w.rows[0].n), k = Number(w.rows[0].k);
    live = { n, inside: k, share: n ? k / n : null, from, to: newest };
  }
  return { aim: AIM, liveMin: LIVE_MIN, liveDays: LIVE_DAYS, gradedTotal: Number(total.rows[0].n), mode: live.n >= LIVE_MIN ? "live" : "backtest", live, backtest: backtestRow };
}

module.exports = { AIM, LIVE_MIN, LIVE_DAYS, HORIZON, recordAndGrade, backtest, saveBacktest, summary };
