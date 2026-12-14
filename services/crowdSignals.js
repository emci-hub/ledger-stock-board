/**
 * Crowd Signal results ledger (PROJECT_CONTEXT 4b). Paper only.
 *
 * Tickets are made on emci's PC (crowd-data/signal_run.py) and pushed here with
 * POST /api/signals/sync. This module validates the run document and stores it in
 * Turso. It never computes, estimates or AI-fills a number (CLAUDE.md rule 1).
 *
 * The record is append-only (rules 11 and 12):
 *   - a ticket is inserted once; a second copy of the same id is ignored, never merged
 *   - the only later changes are: open -> closed (outcome filled in) and
 *     closed -> reviewed (emci's one-line note). Nothing is deleted.
 */

const crypto = require("crypto");
const { dbExecute } = require("../db/schema");

const RUN_SCHEMA = "crowd-signal-run/1";
const SCOREBOARD_SCHEMA = "crowd-signal-scoreboard/1";
const PAPERDESK_SCHEMA = "crowd-signal-paperdesk/1";   // paper desk page: today's trade card + per-model scoreboard (built on the PC from its ledger)
const MAX_PAPERDESK_BYTES = 512 * 1024;
const MAX_SPECIALISTS = 20;
const MAX_SCOREBOARD_BYTES = 1024 * 1024;   // room for ticker_stats (stock list, dial signals.ticker_board)
const CHECKED_STATUSES = new Set(["signal", "sat_out", "data_problem"]);
const MAX_CHECKED = 400;
const CALLS = new Set(["CALL", "PUT", "NO TRADE"]);
const MAX_TICKETS = 1000;
const MAX_NOTE = 280;
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const MAX_CHART_CLOSES = 260; // a year of sessions at most; the PC sends crowd-data signals.chart.closes_days

class CrowdSignalError extends Error {
  constructor(errors) {
    super(`Invalid signal run: ${errors.slice(0, 5).join("; ")}`);
    this.name = "CrowdSignalError";
    this.errors = errors;
  }
}

const isObj = (v) => Boolean(v) && typeof v === "object" && !Array.isArray(v);

function validateTicket(t, i, errors) {
  const at = `tickets[${i}]`;
  if (!isObj(t)) return errors.push(`${at} must be an object`);
  if (typeof t.id !== "string" || !t.id) errors.push(`${at}.id is required`);
  if (typeof t.ticker !== "string" || !t.ticker) errors.push(`${at}.ticker is required`);
  if (!DATE_RE.test(String(t.signal_date || ""))) errors.push(`${at}.signal_date must be YYYY-MM-DD`);
  if (!CALLS.has(t.call)) errors.push(`${at}.call must be CALL, PUT or NO TRADE`);
  if (t.status !== "open") errors.push(`${at}.status must be "open" when first written`);
  if (t.paper_only !== true) errors.push(`${at}.paper_only must be true`);
  if (typeof t.desk !== "string" || !t.desk) errors.push(`${at}.desk is required`);
  if (typeof t.specialist !== "string" || !t.specialist) errors.push(`${at}.specialist is required`);
  if (!isObj(t.odds)) errors.push(`${at}.odds must be an object`);
  if (!isObj(t.judge)) errors.push(`${at}.judge must be an object`);
  if ((t.call === "CALL" || t.call === "PUT") && !isObj(t.contract)) errors.push(`${at}.contract is required for ${t.call}`);
  if (t.chart != null) {                    // optional: real daily closes for the pick chart
    const cl = isObj(t.chart) ? t.chart.closes : null;
    if (!Array.isArray(cl)) errors.push(`${at}.chart.closes must be an array`);
    else if (cl.length > MAX_CHART_CLOSES) errors.push(`${at}.chart.closes has more than ${MAX_CHART_CLOSES} rows`);
    else if (cl.some((c) => !isObj(c) || !DATE_RE.test(String(c.date || "")) || typeof c.close !== "number" || !Number.isFinite(c.close)))
      errors.push(`${at}.chart.closes rows need date YYYY-MM-DD and a numeric close`);
  }
}

function validateUpdate(u, i, errors) {
  const at = `updates[${i}]`;
  if (!isObj(u)) return errors.push(`${at} must be an object`);
  if (typeof u.id !== "string" || !u.id) errors.push(`${at}.id is required`);
  if (u.status === "closed") {
    if (!isObj(u.outcome)) errors.push(`${at}.outcome must be an object when closing`);
  } else if (u.status === "reviewed") {
    if (typeof u.note !== "string" || !u.note.trim()) errors.push(`${at}.note is required when reviewing`);
    else if (u.note.length > MAX_NOTE) errors.push(`${at}.note is over ${MAX_NOTE} characters`);
  } else {
    errors.push(`${at}.status must be "closed" or "reviewed"`);
  }
}

/** Optional health.checked (stock list): {TICKER: {status, setups: [{setup, value, trigger, off, fired}]}}. */
function validateChecked(checked, errors) {
  if (checked == null) return;
  if (!isObj(checked)) return errors.push("health.checked must be an object");
  const keys = Object.keys(checked);
  if (keys.length > MAX_CHECKED) return errors.push(`health.checked has more than ${MAX_CHECKED} tickers`);
  for (const k of keys) {
    const c = checked[k];
    const at = `health.checked.${k}`;
    if (!isObj(c)) { errors.push(`${at} must be an object`); continue; }
    if (!CHECKED_STATUSES.has(c.status)) errors.push(`${at}.status must be signal, sat_out or data_problem`);
    if (!Array.isArray(c.setups)) errors.push(`${at}.setups must be an array`);
    else if (c.setups.some((r) => !isObj(r) || typeof r.setup !== "string" || (r.value != null && !Number.isFinite(r.value))))
      errors.push(`${at}.setups rows need a setup name and a numeric value or null`);
  }
}

/** Pure check of a pushed run document. Throws CrowdSignalError with a fields list. */
function validateRun(doc) {
  const errors = [];
  if (!isObj(doc)) throw new CrowdSignalError(["body must be a JSON object"]);
  if (doc.schema !== RUN_SCHEMA) errors.push(`schema must be "${RUN_SCHEMA}"`);
  if (!DATE_RE.test(String(doc.as_of || ""))) errors.push("as_of must be YYYY-MM-DD");
  if (doc.paper_only !== true) errors.push("paper_only must be true");
  if (doc.synthetic === true) errors.push("synthetic example documents are for tests only");
  if (doc.sample === true || (Array.isArray(doc.tickets) && doc.tickets.some((t) => isObj(t) && t.sample === true))) {
    errors.push("sample tickets are for the preview only and are never stored");
  }
  const tickets = Array.isArray(doc.tickets) ? doc.tickets : null;
  const updates = doc.updates == null ? [] : Array.isArray(doc.updates) ? doc.updates : null;
  if (!tickets) errors.push("tickets must be an array");
  if (!updates) errors.push("updates must be an array");
  if (tickets && tickets.length > MAX_TICKETS) errors.push(`more than ${MAX_TICKETS} tickets`);
  (tickets || []).forEach((t, i) => validateTicket(t, i, errors));
  (updates || []).forEach((u, i) => validateUpdate(u, i, errors));
  validateChecked(doc.health && doc.health.checked, errors);
  if (errors.length) throw new CrowdSignalError(errors);
  return { tickets, updates: updates || [] };
}

/** Pure check of a pushed paper desk document (display only: every number comes from the PC ledger, never computed here). */
function validatePaperDesk(doc) {
  const errors = [];
  if (!isObj(doc)) throw new CrowdSignalError(["body must be a JSON object"]);
  if (doc.schema !== PAPERDESK_SCHEMA) errors.push(`schema must be "${PAPERDESK_SCHEMA}"`);
  if (doc.paper_only !== true) errors.push("paper_only must be true");
  if (typeof doc.as_of !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(doc.as_of)) errors.push("as_of must be YYYY-MM-DD");
  if (Buffer.byteLength(JSON.stringify(doc)) > MAX_PAPERDESK_BYTES) errors.push("paper desk document is too big");
  if (!Array.isArray(doc.card)) errors.push("card must be an array");
  else doc.card.forEach((c, i) => {
    if (!isObj(c) || typeof c.ticker !== "string" || !["CALL", "PUT", "NO TRADE"].includes(c.call)) errors.push(`card[${i}] needs ticker and call CALL, PUT or NO TRADE`);
  });
  if (!Array.isArray(doc.scoreboard)) errors.push("scoreboard must be an array");
  else doc.scoreboard.forEach((r, i) => {
    if (!isObj(r) || typeof r.model_id !== "string") errors.push(`scoreboard[${i}].model_id is required`);
  });
  if (errors.length) throw new CrowdSignalError(errors);
  return doc;
}

/** Pure check of a pushed model scoreboard (display only: numbers come from the PC, never computed here). */
function validateScoreboard(doc) {
  const errors = [];
  if (!isObj(doc)) throw new CrowdSignalError(["body must be a JSON object"]);
  if (doc.schema !== SCOREBOARD_SCHEMA) errors.push(`schema must be "${SCOREBOARD_SCHEMA}"`);
  if (doc.paper_only !== true) errors.push("paper_only must be true");
  if (Buffer.byteLength(JSON.stringify(doc)) > MAX_SCOREBOARD_BYTES) errors.push("scoreboard is too big");
  const sp = Array.isArray(doc.specialists) ? doc.specialists : null;
  if (!sp) errors.push("specialists must be an array");
  else if (sp.length > MAX_SPECIALISTS) errors.push(`more than ${MAX_SPECIALISTS} specialists`);
  (sp || []).forEach((x, i) => {
    if (!isObj(x)) return errors.push(`specialists[${i}] must be an object`);
    if (typeof x.name !== "string" || !x.name) errors.push(`specialists[${i}].name is required`);
    if (x.strategies != null && !Array.isArray(x.strategies)) errors.push(`specialists[${i}].strategies must be an array`);
  });
  if (doc.ticker_stats != null) {             // optional: stock list backtest rows (dial signals.ticker_board)
    const ts = doc.ticker_stats;
    if (!isObj(ts) || !Array.isArray(ts.rows) || !isObj(ts.totals || {})) errors.push("ticker_stats needs rows (array) and totals (object)");
    else if (ts.rows.some((r) => !isObj(r) || typeof r.ticker !== "string" || typeof r.strategy !== "string"
      || !Number.isFinite(r.cases) || !Number.isFinite(r.closed)))
      errors.push("ticker_stats rows need ticker, strategy, cases and closed");
  }
  if (errors.length) throw new CrowdSignalError(errors);
}

let tablesReady = null;
function ensureTables(exec = dbExecute) {
  if (tablesReady && exec === dbExecute) return tablesReady;
  const p = (async () => {
    await exec(`CREATE TABLE IF NOT EXISTS crowd_signal_runs (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      as_of TEXT NOT NULL, origin TEXT, model_version TEXT,
      health_json TEXT, ticket_count INTEGER, update_count INTEGER,
      doc_hash TEXT NOT NULL, received_at TEXT NOT NULL)`);
    await exec(`CREATE TABLE IF NOT EXISTS crowd_signal_tickets (
      id TEXT PRIMARY KEY,
      run_id INTEGER, signal_date TEXT NOT NULL, ticker TEXT NOT NULL, call TEXT NOT NULL,
      specialist TEXT, strategy TEXT, origin TEXT,
      picked INTEGER NOT NULL DEFAULT 0, conflict INTEGER NOT NULL DEFAULT 0,
      status TEXT NOT NULL, body_json TEXT NOT NULL,
      outcome_json TEXT, note TEXT,
      received_at TEXT NOT NULL, closed_at TEXT, reviewed_at TEXT)`);
    await exec(`CREATE TABLE IF NOT EXISTS crowd_signal_scoreboards (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      settings_id TEXT, created_at TEXT, body_json TEXT NOT NULL, received_at TEXT NOT NULL)`);
    await exec(`CREATE TABLE IF NOT EXISTS crowd_signal_paperdesk (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      as_of TEXT NOT NULL, body_json TEXT NOT NULL, received_at TEXT NOT NULL)`);
    await exec(`CREATE INDEX IF NOT EXISTS idx_crowd_signal_tickets_date
      ON crowd_signal_tickets(signal_date DESC, ticker)`);
  })();
  if (exec === dbExecute) tablesReady = p;
  return p;
}

/** Store one pushed run. Returns counts; never rewrites a stored ticket. */
async function saveRun(doc, { exec = dbExecute, now = () => new Date().toISOString() } = {}) {
  const { tickets, updates } = validateRun(doc);
  await ensureTables(exec);
  const received = now();
  const hash = crypto.createHash("sha256").update(JSON.stringify(doc)).digest("hex");
  const run = await exec(
    `INSERT INTO crowd_signal_runs (as_of, origin, model_version, health_json, ticket_count, update_count, doc_hash, received_at)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?)`,
    [doc.as_of, doc.origin || null, doc.model_version || null, JSON.stringify(doc.health || null),
     tickets.length, updates.length, hash, received]
  );
  const runId = Number(run.lastInsertRowid);
  let inserted = 0;
  for (const t of tickets) {
    const r = await exec(
      `INSERT OR IGNORE INTO crowd_signal_tickets
       (id, run_id, signal_date, ticker, call, specialist, strategy, origin, picked, conflict, status, body_json, received_at)
       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?, ?)`,
      [t.id, runId, t.signal_date, t.ticker, t.call, t.specialist, t.strategy || null, t.origin || doc.origin || null,
       t.judge && t.judge.picked ? 1 : 0, t.judge && t.judge.conflict ? 1 : 0, JSON.stringify(t), received]
    );
    inserted += Number(r.rowsAffected || 0);
  }
  let closed = 0;
  let reviewed = 0;
  for (const u of updates) {
    if (u.status === "closed") {
      const r = await exec(
        `UPDATE crowd_signal_tickets SET status = 'closed', outcome_json = ?, closed_at = ?
         WHERE id = ? AND status = 'open'`,
        [JSON.stringify(u.outcome), u.closed_at || received, u.id]
      );
      closed += Number(r.rowsAffected || 0);
    } else {
      const r = await exec(
        `UPDATE crowd_signal_tickets SET status = 'reviewed', note = ?, reviewed_at = ?
         WHERE id = ? AND status = 'closed' AND note IS NULL`,
        [u.note.trim(), received, u.id]
      );
      reviewed += Number(r.rowsAffected || 0);
    }
  }
  return {
    ok: true, runId, asOf: doc.as_of, receivedAt: received, docHash: hash,
    tickets: tickets.length, inserted, duplicates: tickets.length - inserted,
    updates: updates.length, closed, reviewed, ignoredUpdates: updates.length - closed - reviewed,
  };
}

/** Store one pushed scoreboard. Append-only: the newest row is shown, older ones stay as history. */
async function saveScoreboard(doc, { exec = dbExecute, now = () => new Date().toISOString() } = {}) {
  validateScoreboard(doc);
  await ensureTables(exec);
  const received = now();
  const r = await exec(
    `INSERT INTO crowd_signal_scoreboards (settings_id, created_at, body_json, received_at) VALUES (?, ?, ?, ?)`,
    [doc.settings_id || null, doc.created_at || null, JSON.stringify(doc), received]);
  return { ok: true, kind: "scoreboard", id: Number(r.lastInsertRowid), receivedAt: received,
    specialists: doc.specialists.length };
}

async function latestScoreboard({ exec = dbExecute } = {}) {
  await ensureTables(exec);
  const r = await exec(`SELECT * FROM crowd_signal_scoreboards ORDER BY id DESC LIMIT 1`);
  const row = r.rows[0];
  return row ? { ...JSON.parse(row.body_json), received_at: row.received_at } : null;
}

/** Store one paper desk document. Append-only: the newest row is shown, older ones stay as history. */
async function savePaperDesk(doc, { exec = dbExecute, now = () => new Date().toISOString() } = {}) {
  validatePaperDesk(doc);
  await ensureTables(exec);
  const received = now();
  const r = await exec(`INSERT INTO crowd_signal_paperdesk (as_of, body_json, received_at) VALUES (?, ?, ?)`, [doc.as_of, JSON.stringify(doc), received]);
  return { ok: true, kind: "paperdesk", id: Number(r.lastInsertRowid), receivedAt: received, card: doc.card.length, models: doc.scoreboard.length };
}

async function latestPaperDesk({ exec = dbExecute } = {}) {
  await ensureTables(exec);
  const r = await exec(`SELECT * FROM crowd_signal_paperdesk ORDER BY id DESC LIMIT 1`);
  const row = r.rows[0];
  return row ? { ...JSON.parse(row.body_json), received_at: row.received_at } : null;
}

function rowToTicket(row) {
  const t = JSON.parse(row.body_json);
  return {
    ...t,
    status: row.status,
    outcome: row.outcome_json ? JSON.parse(row.outcome_json) : null,
    note: row.note || null,
    closed_at: row.closed_at || null,
    received_at: row.received_at,
  };
}

async function listTickets({ limit = 300, exec = dbExecute } = {}) {
  await ensureTables(exec);
  const n = Math.max(1, Math.min(Number(limit) || 300, 2000));
  const r = await exec(
    `SELECT * FROM crowd_signal_tickets ORDER BY signal_date DESC, picked DESC, ticker, id LIMIT ?`, [n]);
  return r.rows.map(rowToTicket);
}

/** Newest run. health.checked (the stock list) is left out unless asked for: it is only read by the list. */
async function latestRun({ exec = dbExecute, withChecked = false } = {}) {
  await ensureTables(exec);
  const r = await exec(`SELECT * FROM crowd_signal_runs ORDER BY as_of DESC, id DESC LIMIT 1`);
  const row = r.rows[0];
  if (!row) return null;
  const health = row.health_json ? JSON.parse(row.health_json) : null;
  if (health && !withChecked) delete health.checked;
  return {
    asOf: row.as_of, origin: row.origin, modelVersion: row.model_version, receivedAt: row.received_at,
    health, tickets: row.ticket_count, updates: row.update_count,
  };
}

async function listTicketsFor(ticker, { limit = 500, exec = dbExecute } = {}) {
  await ensureTables(exec);
  const n = Math.max(1, Math.min(Number(limit) || 500, 2000));
  const r = await exec(`SELECT * FROM crowd_signal_tickets WHERE ticker = ? ORDER BY signal_date DESC, id LIMIT ?`,
    [String(ticker).toUpperCase(), n]);
  return r.rows.map(rowToTicket);
}

/** Track record from stored outcomes only. Paper and backtest are kept apart, never blended. */
function trackRecord(tickets) {
  const groups = {};
  const blank = () => ({ trades: 0, wins: 0, losses: 0, doubled: 0, avgReturnPct: null, worstReturnPct: null,
    bestReturnPct: null, open: 0, noTrade: 0, shadow: { trades: 0, wins: 0, avgReturnPct: null }, bySpecialist: {},
    byTier: {} });
  const sums = {};
  for (const t of tickets) {
    const g = (groups[t.origin || "paper"] ||= blank());
    const s = (sums[t.origin || "paper"] ||= { main: [], shadow: [] });
    if (t.call === "NO TRADE") { g.noTrade += 1; continue; }
    if (t.status === "open") { g.open += 1; continue; }
    const ret = t.outcome && Number.isFinite(t.outcome.return_pct) ? t.outcome.return_pct : null;
    if (ret == null) continue;
    // Risk tiers (paper forever): every tiered ticket is that tier's bet, picked or not.
    // YOLO = every CALL/PUT, no filter (the control group), counted beside its own tier.
    for (const tier of [t.risk_tier, t.yolo ? "YOLO" : null]) {
      if (!tier) continue;
      const bySp = (g.byTier[t.specialist] ||= {});
      const tr = (bySp[tier] ||= { trades: 0, wins: 0, doubled: 0, sum: 0 });
      tr.trades += 1; tr.sum += ret; if (ret > 0) tr.wins += 1; if (t.outcome.result === "target") tr.doubled += 1;
    }
    const picked = Boolean(t.judge && t.judge.picked);
    if (!picked) {
      g.shadow.trades += 1;
      if (ret > 0) g.shadow.wins += 1;
      s.shadow.push(ret);
      continue;
    }
    g.trades += 1;
    if (ret > 0) g.wins += 1; else g.losses += 1;
    if (t.outcome.result === "target") g.doubled += 1;
    s.main.push(ret);
    const sp = (g.bySpecialist[t.specialist] ||= { trades: 0, wins: 0, sum: 0 });
    sp.trades += 1; sp.sum += ret; if (ret > 0) sp.wins += 1;
  }
  const avg = (a) => (a.length ? Math.round((a.reduce((x, y) => x + y, 0) / a.length) * 100) / 100 : null);
  for (const [k, g] of Object.entries(groups)) {
    const s = sums[k];
    g.avgReturnPct = avg(s.main);
    g.worstReturnPct = s.main.length ? Math.min(...s.main) : null;
    g.bestReturnPct = s.main.length ? Math.max(...s.main) : null;
    g.shadow.avgReturnPct = avg(s.shadow);
    for (const sp of Object.values(g.bySpecialist)) {
      sp.avgReturnPct = Math.round((sp.sum / sp.trades) * 100) / 100;
      delete sp.sum;
    }
    for (const bySp of Object.values(g.byTier)) {
      for (const tr of Object.values(bySp)) {
        tr.avgReturnPct = Math.round((tr.sum / tr.trades) * 100) / 100;
        delete tr.sum;
      }
    }
  }
  return groups;
}

/**
 * Honesty check: tickets grouped by the chance they stated (10-point bins), next to how often it happened.
 * Only closed CALL/PUT tickets with a stated chance. Paper and backtest stay apart.
 */
const CAL_LINES = {
  breakeven: (o) => o.return_pct > 0,
  double: (o) => o.result === "target",
};
function calibration(tickets) {
  const out = {};
  for (const t of tickets) {
    if (t.call === "NO TRADE" || t.status === "open" || !t.outcome || !Number.isFinite(t.outcome.return_pct)) continue;
    const g = (out[t.origin || "paper"] ||= {});
    for (const [line, hit] of Object.entries(CAL_LINES)) {
      const said = t.odds && Number(t.odds[line]);
      if (!Number.isFinite(said)) continue;
      const lo = Math.min(90, Math.floor(said / 10) * 10);
      const key = `${lo}-${lo + 10}`;
      const b = ((g[line] ||= {})[key] ||= { n: 0, statedSum: 0, hits: 0 });
      b.n += 1;
      b.statedSum += said;
      if (hit(t.outcome)) b.hits += 1;
    }
  }
  for (const g of Object.values(out)) {
    for (const [line, bins] of Object.entries(g)) {
      g[line] = Object.entries(bins)
        .sort(([a], [b]) => parseInt(a, 10) - parseInt(b, 10))
        .map(([bin, b]) => ({ bin, n: b.n, statedAvg: Math.round((b.statedSum / b.n) * 10) / 10,
          actual: Math.round((b.hits / b.n) * 1000) / 10 }));
    }
  }
  return out;
}

module.exports = { RUN_SCHEMA, SCOREBOARD_SCHEMA, PAPERDESK_SCHEMA, validatePaperDesk, savePaperDesk, latestPaperDesk, CrowdSignalError, validateRun, validateScoreboard, ensureTables, saveRun,
  saveScoreboard, latestScoreboard, listTickets, listTicketsFor, latestRun, trackRecord, calibration };
