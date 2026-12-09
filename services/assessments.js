/**
 * Stock Desk Phase 2 — assessment records, append-only (Part 5 R1, R2, R6).
 *
 * assessment_records: every write is a new row; nothing is ever updated or deleted.
 *   status 'draft' = an agent's pending draft, never read by the card.
 *   status 'live'  = a record the card may render (written by the owner, or an
 *                    approved draft copied forward with from_draft_id).
 * card_change_log: one event per write. An approval event and the live row it
 *   creates are written in one batch, so no live row from a draft can exist
 *   without its approval event.
 */
const { getDb, dbExecute, dbGet, dbAll } = require("../db/schema");
const { validateRecord, normalizeTicker } = require("../lib/faceCard/record");
const { METHOD_VERSION } = require("../lib/faceCard/constants");
const RULES = require("../config/assessments.json");
const { mapLegacyVerdict } = require("../lib/faceCard/legacyVerdict");

class AssessmentError extends Error {
  constructor(status, message, fields) {
    super(message);
    this.status = status;
    this.fields = fields || null;
  }
}

let tablePromise = null;
function ensureAssessmentTables() {
  if (tablePromise) return tablePromise;
  tablePromise = (async () => {
    await dbExecute(`
      CREATE TABLE IF NOT EXISTS assessment_records (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ticker TEXT NOT NULL,
        version INTEGER NOT NULL,
        status TEXT NOT NULL CHECK (status IN ('draft','live')),
        author TEXT NOT NULL,
        method_version TEXT NOT NULL,
        reason TEXT NOT NULL,
        record_json TEXT NOT NULL,
        assessed_at TEXT,
        recorded_at TEXT NOT NULL,
        from_draft_id INTEGER UNIQUE REFERENCES assessment_records(id),
        UNIQUE (ticker, version)
      )`);
    await dbExecute(`
      CREATE TABLE IF NOT EXISTS card_change_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ticker TEXT NOT NULL,
        event TEXT NOT NULL CHECK (event IN ('draft_created','record_created','draft_approved')),
        record_id INTEGER NOT NULL REFERENCES assessment_records(id),
        draft_id INTEGER REFERENCES assessment_records(id),
        actor TEXT NOT NULL,
        reason TEXT NOT NULL,
        at TEXT NOT NULL
      )`);
    await dbExecute(
      `CREATE INDEX IF NOT EXISTS idx_assessment_records_live ON assessment_records(ticker, status, version DESC)`
    );
  })().catch((err) => {
    tablePromise = null;
    throw err;
  });
  return tablePromise;
}

function cleanReason(reason) {
  const r = String(reason || "").trim();
  if (r.length < RULES.minReasonChars) throw new AssessmentError(400, "Every change needs a reason.");
  return r;
}

function agentAuthor(name) {
  const n = String(name || "").trim();
  if (!new RegExp(RULES.agentNamePattern).test(n)) {
    throw new AssessmentError(400, "agent name must be lower-case letters, digits or dashes.");
  }
  return `agent:${n}@method-${METHOD_VERSION}`;
}

/**
 * Store one record. The author comes from the credential (R4), never the body:
 *   credential 'owner' → live record, author 'owner'
 *   credential 'agent' → draft, author 'agent:<name>@method-<version>'
 * A body-supplied author that doesn't match is refused.
 */
async function submitRecord({ credential, agentName, record, reason, now = new Date() }) {
  await ensureAssessmentTables();
  if (credential !== "owner" && credential !== "agent") throw new AssessmentError(401, "Unknown credential.");
  const why = cleanReason(reason);
  const author = credential === "owner" ? "owner" : agentAuthor(agentName);
  if (record?.author != null && record.author !== author) {
    throw new AssessmentError(400, `Body author "${record.author}" does not match the credential (${author}).`);
  }
  const ticker = normalizeTicker(record?.ticker);
  if (!ticker || record.ticker !== ticker) throw new AssessmentError(400, "record.ticker must be an upper-case ticker.");
  const body = { ...record, author };
  for (const k of Object.keys(body)) if (k.startsWith("_") || k === "expect") delete body[k];
  if (body.legacyVerdict != null) {
    // Part 3 decision 1: mapped once, printed in the record, never a second state system.
    const legacy = mapLegacyVerdict(body.legacyVerdict);
    if (!legacy) throw new AssessmentError(400, "legacyVerdict must be ignore, watch, add or avoid.");
    body.legacy = legacy;
  }
  const problems = validateRecord(body);
  if (problems.length) throw new AssessmentError(400, "Record shape is wrong.", problems);

  const status = credential === "owner" ? "live" : "draft";
  const at = new Date(now).toISOString();
  const db = getDb();
  const next = await dbGet(`SELECT COALESCE(MAX(version), 0) + 1 AS v FROM assessment_records WHERE ticker = ?`, [ticker]);
  const version = Number(next.v);
  const rs = await db.batch(
    [
      {
        sql: `INSERT INTO assessment_records (ticker, version, status, author, method_version, reason, record_json, assessed_at, recorded_at)
              VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`,
        args: [ticker, version, status, author, METHOD_VERSION, why, JSON.stringify(body), body.assessedAt || null, at],
      },
      {
        sql: `INSERT INTO card_change_log (ticker, event, record_id, draft_id, actor, reason, at)
              VALUES (?, ?, last_insert_rowid(), NULL, ?, ?, ?)`,
        args: [ticker, status === "live" ? "record_created" : "draft_created", author, why, at],
      },
    ],
    "write"
  );
  const id = Number(rs[0].lastInsertRowid);
  return { ok: true, id, ticker, version, status, author };
}

/** R2 + R5 + R6: only the owner credential promotes a draft, and the promotion is logged in the same batch. */
async function approveDraft({ credential, draftId, reason, actor = "owner", now = new Date() }) {
  await ensureAssessmentTables();
  if (credential !== "owner") throw new AssessmentError(403, "Only the owner token can approve a draft.");
  const why = cleanReason(reason);
  const draft = await dbGet(`SELECT * FROM assessment_records WHERE id = ?`, [Number(draftId)]);
  if (!draft || draft.status !== "draft") throw new AssessmentError(404, "No such draft.");
  const already = await dbGet(`SELECT id FROM assessment_records WHERE from_draft_id = ?`, [draft.id]);
  if (already) throw new AssessmentError(409, `Draft ${draft.id} was already approved as record ${already.id}.`);

  const at = new Date(now).toISOString();
  const next = await dbGet(`SELECT COALESCE(MAX(version), 0) + 1 AS v FROM assessment_records WHERE ticker = ?`, [draft.ticker]);
  const version = Number(next.v);
  const rs = await getDb().batch(
    [
      {
        // The live row keeps the draft's author, so it traces back to who drafted it (R1).
        sql: `INSERT INTO assessment_records (ticker, version, status, author, method_version, reason, record_json, assessed_at, recorded_at, from_draft_id)
              VALUES (?, ?, 'live', ?, ?, ?, ?, ?, ?, ?)`,
        args: [draft.ticker, version, draft.author, draft.method_version, why, draft.record_json, draft.assessed_at, at, draft.id],
      },
      {
        sql: `INSERT INTO card_change_log (ticker, event, record_id, draft_id, actor, reason, at)
              VALUES (?, 'draft_approved', last_insert_rowid(), ?, ?, ?, ?)`,
        args: [draft.ticker, draft.id, actor, why, at],
      },
    ],
    "write"
  );
  return { ok: true, id: Number(rs[0].lastInsertRowid), ticker: draft.ticker, version, fromDraftId: Number(draft.id), author: draft.author };
}

/** The card's read: the newest live record. Drafts are never returned. */
async function getLiveRecord(ticker) {
  await ensureAssessmentTables();
  const row = await dbGet(
    `SELECT r.*, l.at AS approved_at FROM assessment_records r
       LEFT JOIN card_change_log l ON l.record_id = r.id AND l.event = 'draft_approved'
      WHERE r.ticker = ? AND r.status = 'live'
      ORDER BY r.version DESC LIMIT 1`,
    [ticker]
  );
  if (!row) return null;
  return {
    record: JSON.parse(row.record_json),
    meta: { id: Number(row.id), version: Number(row.version), fromDraftId: row.from_draft_id == null ? null : Number(row.from_draft_id), approvedAt: row.approved_at || null },
  };
}

async function listDrafts() {
  await ensureAssessmentTables();
  const rows = await dbAll(
    `SELECT d.id, d.ticker, d.version, d.author, d.reason, d.recorded_at, d.record_json
       FROM assessment_records d
      WHERE d.status = 'draft'
        AND NOT EXISTS (SELECT 1 FROM assessment_records l WHERE l.from_draft_id = d.id)
      ORDER BY d.recorded_at DESC`
  );
  return rows.map(({ record_json, ...r }) => {
    let record = null;
    try {
      record = JSON.parse(record_json);
    } catch {
      record = null;
    }
    return { ...r, record };
  });
}

async function history(ticker) {
  await ensureAssessmentTables();
  return dbAll(
    `SELECT id, ticker, event, record_id, draft_id, actor, reason, at FROM card_change_log
      WHERE ticker = ? ORDER BY id DESC LIMIT ?`,
    [ticker, RULES.historyLimit]
  );
}

/** Tickers that have at least one live record (the board's universe from the store). */
async function listLiveTickers() {
  await ensureAssessmentTables();
  const rows = await dbAll(`SELECT DISTINCT ticker FROM assessment_records WHERE status = 'live' ORDER BY ticker`);
  return rows.map((r) => r.ticker);
}

/**
 * When the ticker's current state began: the assessedAt (else recorded time) of the
 * oldest live version in the newest unbroken run of that state. Fact, not judgment.
 */
async function stateSince(ticker) {
  await ensureAssessmentTables();
  const rows = await dbAll(
    `SELECT record_json, assessed_at, recorded_at FROM assessment_records
      WHERE ticker = ? AND status = 'live' ORDER BY version DESC LIMIT ?`,
    [ticker, RULES.historyLimit]
  );
  let since = null;
  let state = null;
  for (const row of rows) {
    let s;
    try {
      s = JSON.parse(row.record_json).state;
    } catch {
      break;
    }
    if (state === null) state = s;
    if (s !== state) break;
    since = row.assessed_at || row.recorded_at;
  }
  return since;
}

module.exports = {
  AssessmentError,
  listLiveTickers,
  stateSince,
  ensureAssessmentTables,
  submitRecord,
  approveDraft,
  getLiveRecord,
  listDrafts,
  history,
};
