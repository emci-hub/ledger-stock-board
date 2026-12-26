/**
 * Past Results receipts (paper only, $0). Two honest engines, both pushed from emci's PC and stored in Turso:
 *  - Stock move receipts: what the app called on a past day (or IV bucket / event), the expected vs the real stock move, hit or miss.
 *  - Options contract receipts: a live forward paper log of the Contract Reference legs, graded at +1, +5 and +10 sessions from real Yahoo bid quotes.
 * The site only counts rows the PC sends. It never makes up a call, a quote or a grade, and never grades Up or Down (Direction stays 50/50).
 * Labels, thresholds and the sample size line live in config/receipts.json.
 */
const { dbExecute } = require("../db/schema");
const CFG = require("../config/receipts.json");

class ReceiptsError extends Error {
  constructor(message, errors) { super(message); this.name = "ReceiptsError"; this.errors = errors || []; }
}

let ready;
function ensureTables(exec = dbExecute) {
  if (ready && exec === dbExecute) return ready;
  const p = (async () => {
    await exec(`CREATE TABLE IF NOT EXISTS receipt_moves (
      ticker TEXT NOT NULL, day TEXT NOT NULL, kind TEXT NOT NULL, called TEXT NOT NULL,
      expected_pct REAL, actual_pct REAL, hit INTEGER, horizon_days INTEGER, note TEXT, updated_at TEXT NOT NULL,
      PRIMARY KEY (ticker, day, kind))`);
    try { await exec(`ALTER TABLE receipt_moves ADD COLUMN base_close REAL`); } catch (e) { /* already there */ }   // the close the % is measured from (dollars next to percent); null on older rows
    await exec(`CREATE TABLE IF NOT EXISTS receipt_option_trades (
      id TEXT PRIMARY KEY, ticker TEXT NOT NULL, entry_date TEXT NOT NULL, horizon TEXT NOT NULL, type TEXT NOT NULL, strike_key TEXT NOT NULL,
      strike REAL NOT NULL, expiry TEXT NOT NULL, dte INTEGER, spot REAL, entry_ask REAL NOT NULL, entry_bid REAL, iv_rank REAL, bucket TEXT,
      grades_json TEXT NOT NULL DEFAULT '{}', updated_at TEXT NOT NULL)`);
  })();
  if (exec === dbExecute) ready = p;
  return p;
}

const num = (v) => (v == null || v === "" ? null : (Number.isFinite(Number(v)) ? Number(v) : NaN));
const isDay = (v) => /^\d{4}-\d{2}-\d{2}$/.test(String(v || ""));
const isTicker = (v) => /^[A-Z][A-Z0-9.\-]{0,9}$/.test(String(v || ""));

function validateMove(r, i, errs) {
  const at = `moves[${i}]`;
  if (!isTicker(r.ticker)) errs.push(`${at}.ticker`);
  if (!isDay(r.date)) errs.push(`${at}.date`);
  if (!CFG.moves[r.kind]) errs.push(`${at}.kind`);
  if (!String(r.called || "")) errs.push(`${at}.called`);
  for (const k of ["expected_pct", "actual_pct", "base_close"]) if (Number.isNaN(num(r[k]))) errs.push(`${at}.${k}`);
  if (r.hit != null && r.hit !== true && r.hit !== false && r.hit !== 0 && r.hit !== 1) errs.push(`${at}.hit`);
}

function validateTrade(t, i, errs) {
  const at = `trades[${i}]`;
  if (!String(t.id || "")) errs.push(`${at}.id`);
  if (!isTicker(t.ticker)) errs.push(`${at}.ticker`);
  if (!isDay(t.entry_date)) errs.push(`${at}.entry_date`);
  if (!isDay(t.expiry)) errs.push(`${at}.expiry`);
  if (t.type !== "C" && t.type !== "P") errs.push(`${at}.type`);
  if (!(num(t.strike) > 0)) errs.push(`${at}.strike`);
  if (!(num(t.entry_ask) > 0)) errs.push(`${at}.entry_ask`);
  if (t.bucket != null && !CFG.buckets[t.bucket]) errs.push(`${at}.bucket`);
  if (t.grades != null && typeof t.grades !== "object") errs.push(`${at}.grades`);
}

/** A grade, once set, is never changed: existing graded entries win over what the PC sends again. */
function mergeGrades(oldG, newG) {
  const out = { ...(newG || {}) };
  for (const [k, v] of Object.entries(oldG || {})) if (v && v.status === "graded") out[k] = v;
  return out;
}

async function save(body, { exec = dbExecute, now = () => new Date().toISOString() } = {}) {
  if (!body || typeof body !== "object" || body.schema !== "ledger-receipts/1") throw new ReceiptsError("Not a receipts document.", ["schema"]);
  const moves = Array.isArray(body.moves) ? body.moves : [], trades = Array.isArray(body.trades) ? body.trades : [];
  const errs = [];
  moves.forEach((r, i) => validateMove(r, i, errs));
  trades.forEach((t, i) => validateTrade(t, i, errs));
  if (errs.length) throw new ReceiptsError("Bad receipts document.", errs.slice(0, 40));
  await ensureTables(exec);
  const at = now();
  for (const r of moves) {
    await exec(`INSERT OR REPLACE INTO receipt_moves (ticker, day, kind, called, expected_pct, actual_pct, hit, horizon_days, note, updated_at, base_close) VALUES (?,?,?,?,?,?,?,?,?,?,?)`,
      [r.ticker, r.date, r.kind, String(r.called), num(r.expected_pct), num(r.actual_pct), r.hit == null ? null : (r.hit ? 1 : 0), r.horizon_days == null ? null : Number(r.horizon_days), r.note ? String(r.note).slice(0, 200) : null, at, num(r.base_close)]);
  }
  let added = 0, updated = 0;
  for (const t of trades) {
    const old = await exec(`SELECT grades_json FROM receipt_option_trades WHERE id = ?`, [t.id]);
    if (old.rows.length) {
      const merged = mergeGrades(JSON.parse(String(old.rows[0].grades_json || "{}")), t.grades);
      await exec(`UPDATE receipt_option_trades SET grades_json = ?, updated_at = ? WHERE id = ?`, [JSON.stringify(merged), at, t.id]);   // the entry itself is never rewritten
      updated += 1;
    } else {
      await exec(`INSERT INTO receipt_option_trades (id, ticker, entry_date, horizon, type, strike_key, strike, expiry, dte, spot, entry_ask, entry_bid, iv_rank, bucket, grades_json, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)`,
        [t.id, t.ticker, t.entry_date, String(t.horizon || ""), t.type, String(t.strike_key || ""), Number(t.strike), t.expiry, num(t.dte), num(t.spot), Number(t.entry_ask), num(t.entry_bid), num(t.iv_rank), t.bucket || null, JSON.stringify(t.grades || {}), at]);
      added += 1;
    }
  }
  return { ok: true, moves: moves.length, trades_added: added, trades_updated: updated };
}

// ---------------------------------------------------------------- summaries (pure, tested without a database)
const pct1 = (x) => Math.round(x * 10) / 10;

/** Hit rate for rows that carry a call. "mid" IV rows have hit = null: shown, never counted. */
function summarizeMoves(rows) {
  const counted = rows.filter((r) => r.hit === 0 || r.hit === 1 || r.hit === true || r.hit === false);
  const hits = counted.filter((r) => r.hit === 1 || r.hit === true).length;
  const n = counted.length;
  const building = n < CFG.min_sample;
  return {
    n, hits, hit_pct: n ? Math.round((hits / n) * 100) : null, building,
    headline: n ? `${hits} of ${n} hit (${Math.round((hits / n) * 100)}%)` : "No graded calls yet",
    badge: building ? CFG.building_label : null,
    shown: rows.length
  };
}

function gradeOf(t, n) { const g = (t.grades || {})[String(n)]; return g && g.status === "graded" ? g : null; }

function summarizeOptions(trades) {
  const out = { horizons: {}, buckets: {}, building: true, started: CFG.options_started_label };
  const clear = CFG.clear_lines_pct;
  for (const n of CFG.grade_after_sessions) {
    const gs = trades.map((t) => gradeOf(t, n)).filter(Boolean);
    const rets = gs.map((g) => Number(g.ret_pct)).filter(Number.isFinite);
    out.horizons[n] = {
      graded: rets.length, pending: trades.length - rets.length,
      avg_ret_pct: rets.length ? pct1(rets.reduce((a, b) => a + b, 0) / rets.length) : null,
      clears: Object.fromEntries(clear.map((c) => [c, rets.length ? { n: rets.filter((x) => x >= c).length, pct: Math.round((rets.filter((x) => x >= c).length / rets.length) * 100) } : null]))
    };
  }
  const key = CFG.grade_after_sessions[CFG.grade_after_sessions.length - 1];
  out.building = Math.max(...CFG.grade_after_sessions.map((n) => out.horizons[n].graded)) < CFG.min_sample;
  for (const b of Object.keys(CFG.buckets)) {
    const sub = trades.filter((t) => t.bucket === b);
    const per = {};
    for (const n of CFG.grade_after_sessions) {
      const rets = sub.map((t) => gradeOf(t, n)).filter(Boolean).map((g) => Number(g.ret_pct)).filter(Number.isFinite);
      per[n] = { graded: rets.length, avg_ret_pct: rets.length ? pct1(rets.reduce((a, c) => a + c, 0) / rets.length) : null,
        clears: Object.fromEntries(clear.map((c) => [c, rets.length ? Math.round((rets.filter((x) => x >= c).length / rets.length) * 100) : null])) };
    }
    out.buckets[b] = { label: CFG.buckets[b], logged: sub.length, per, building: per[key].graded < CFG.min_sample };
  }
  out.badge = out.building ? `${CFG.options_started_label} \u2014 ${CFG.building_label.toLowerCase()}` : null;
  out.logged = trades.length;
  return out;
}

const toMove = (r) => ({ ticker: r.ticker, date: r.day, kind: r.kind, called: r.called, expected_pct: r.expected_pct == null ? null : Number(r.expected_pct), actual_pct: r.actual_pct == null ? null : Number(r.actual_pct), hit: r.hit == null ? null : Number(r.hit), horizon_days: r.horizon_days == null ? null : Number(r.horizon_days), note: r.note || null, base_close: r.base_close == null ? null : Number(r.base_close) });
const toTrade = (r) => ({ id: r.id, ticker: r.ticker, entry_date: r.entry_date, horizon: r.horizon, type: r.type, strike_key: r.strike_key, strike: Number(r.strike), expiry: r.expiry, dte: r.dte == null ? null : Number(r.dte), spot: r.spot == null ? null : Number(r.spot), entry_ask: Number(r.entry_ask), iv_rank: r.iv_rank == null ? null : Number(r.iv_rank), bucket: r.bucket || null, grades: JSON.parse(String(r.grades_json || "{}")) });

const OPTION_TOPICS = new Set(["options", "iv_cheap", "iv_mid", "iv_expensive"]);

/** Everything one drawer needs. topic is a key of config.moves or "options". */
/** topic "iv" + the stock's current 6m IV Rank picks the bucket (thresholds from config, same numbers the PC uses). No rank = the mid group, shown for context only. */
function resolveTopic(topic, rank) {
  if (topic !== "iv") return topic;
  const r = rank == null || rank === "" ? NaN : Number(rank);
  if (!Number.isFinite(r)) return "iv_mid";
  return r < CFG.iv_buckets.cheap_below ? "iv_cheap" : (r > CFG.iv_buckets.expensive_above ? "iv_expensive" : "iv_mid");
}

async function lookup({ ticker, topic: rawTopic, rank, type, horizon }, { exec = dbExecute } = {}) {
  const topic = resolveTopic(rawTopic, rank);
  if (!isTicker(ticker)) throw new ReceiptsError("A ticker is needed.", ["ticker"]);
  if (topic !== "options" && !CFG.moves[topic]) throw new ReceiptsError("Unknown topic.", ["topic"]);
  await ensureTables(exec);
  const out = { ok: true, ticker, topic, title: `${ticker} \u2014 ${topic === "options" ? "Options paper log" : CFG.moves[topic]}`, footer: CFG.footer, baseline: CFG.iv_baseline_pct[topic] != null ? CFG.iv_baseline_text.replace("{pct}", CFG.iv_baseline_pct[topic]) : null,
    what: topic === "options" ? "A live paper log of the reference Call and Put. Entry = the ask; exit = the real closing bid 1, 5 and 10 sessions later." : CFG.move_what[topic] };
  if (topic !== "options") {
    const r = await exec(`SELECT * FROM receipt_moves WHERE ticker = ? AND kind = ? ORDER BY day DESC`, [ticker, topic]);
    const rows = r.rows.map(toMove);
    out.moves = { ...summarizeMoves(rows), rows: rows.slice(0, CFG.max_rows) };
    const all = await exec(`SELECT hit FROM receipt_moves WHERE kind = ?`, [topic]);
    out.moves.all_stocks = summarizeMoves(all.rows.map((x) => ({ hit: x.hit })));
  }
  if (OPTION_TOPICS.has(topic)) {
    const where = ["1=1"], args = [];
    if (type === "C" || type === "P") { where.push("type = ?"); args.push(type); }
    if (/^[0-9]{1,3}d$/.test(String(horizon || ""))) { where.push("horizon = ?"); args.push(horizon); }
    const mine = await exec(`SELECT * FROM receipt_option_trades WHERE ticker = ? AND ${where.join(" AND ")} ORDER BY entry_date DESC, id`, [ticker, ...args]);
    const pool = await exec(`SELECT * FROM receipt_option_trades WHERE ${where.join(" AND ")}`, args);
    const mineT = mine.rows.map(toTrade), poolT = pool.rows.map(toTrade);
    out.options = { stock: { ...summarizeOptions(mineT), trades: mineT.slice(0, CFG.max_rows) }, all_stocks: summarizeOptions(poolT) };
  }
  return out;
}

module.exports = { resolveTopic, CFG, ReceiptsError, ensureTables, save, lookup, summarizeMoves, summarizeOptions, mergeGrades };
