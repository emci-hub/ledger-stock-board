/**
 * Stock Desk Phase 5 — flagged proposals (spec §10 "Proposals", §13).
 *
 * The system may attach a proposal to a stock (a better rung, band, strike or
 * expiry) or to the method (a rule it believes should change), each with its
 * evidence and the rule it would amend. A proposal never alters a card, a grade
 * or the method by itself. Only the owner's approval promotes it, and every
 * decision is logged.
 *
 * Append-only: card_proposals rows are never updated; a proposal's status is
 * its newest event in proposal_events (created → approved | rejected).
 */
const { getDb, dbExecute, dbGet, dbAll } = require("../db/schema");
const { normalizeTicker } = require("../lib/faceCard/record");
const { METHOD_VERSION } = require("../lib/faceCard/constants");
const RULES = require("../config/assessments.json");
const { AssessmentError } = require("./assessments");

let tablePromise = null;
function ensureProposalTables() {
  if (tablePromise) return tablePromise;
  tablePromise = (async () => {
    await dbExecute(`
      CREATE TABLE IF NOT EXISTS card_proposals (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ticker TEXT,
        kind TEXT NOT NULL,
        title TEXT NOT NULL,
        change_text TEXT NOT NULL,
        evidence TEXT NOT NULL,
        rule_amended TEXT NOT NULL,
        author TEXT NOT NULL,
        method_version TEXT NOT NULL,
        created_at TEXT NOT NULL
      )`);
    await dbExecute(`
      CREATE TABLE IF NOT EXISTS proposal_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        proposal_id INTEGER NOT NULL REFERENCES card_proposals(id),
        event TEXT NOT NULL CHECK (event IN ('created','approved','rejected')),
        actor TEXT NOT NULL,
        reason TEXT NOT NULL,
        at TEXT NOT NULL
      )`);
  })().catch((err) => {
    tablePromise = null;
    throw err;
  });
  return tablePromise;
}

function text(v, name, { required = true } = {}) {
  const s = String(v ?? "").trim();
  if (required && !s) throw new AssessmentError(400, `${name} is required.`);
  if (s.length > RULES.proposalMaxTextChars) throw new AssessmentError(400, `${name} is too long.`);
  return s;
}

/** Author from the credential (R4), as for records. */
function authorFor(credential, agentName) {
  if (credential === "owner") return "owner";
  if (credential !== "agent") throw new AssessmentError(401, "Unknown credential.");
  const n = String(agentName || "").trim();
  if (!new RegExp(RULES.agentNamePattern).test(n)) throw new AssessmentError(400, "agent name must be lower-case letters, digits or dashes.");
  return `agent:${n}@method-${METHOD_VERSION}`;
}

async function createProposal({ credential, agentName, proposal, now = new Date() }) {
  await ensureProposalTables();
  const author = authorFor(credential, agentName);
  const p = proposal || {};
  if (p.author != null && p.author !== author) {
    throw new AssessmentError(400, `Body author "${p.author}" does not match the credential (${author}).`);
  }
  const kind = String(p.kind || "");
  if (!RULES.proposalKinds.includes(kind)) throw new AssessmentError(400, `kind must be one of ${RULES.proposalKinds.join(" / ")}.`);
  let ticker = null;
  if (p.ticker != null && p.ticker !== "") {
    ticker = normalizeTicker(p.ticker);
    if (!ticker || ticker !== p.ticker) throw new AssessmentError(400, "ticker must be an upper-case ticker.");
  }
  const row = {
    title: text(p.title, "title"),
    change: text(p.change, "change"),
    evidence: text(p.evidence, "evidence"),
    rule: text(p.ruleAmended, "ruleAmended"),
  };
  const at = new Date(now).toISOString();
  const rs = await getDb().batch(
    [
      {
        sql: `INSERT INTO card_proposals (ticker, kind, title, change_text, evidence, rule_amended, author, method_version, created_at)
              VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`,
        args: [ticker, kind, row.title, row.change, row.evidence, row.rule, author, METHOD_VERSION, at],
      },
      {
        sql: `INSERT INTO proposal_events (proposal_id, event, actor, reason, at) VALUES (last_insert_rowid(), 'created', ?, ?, ?)`,
        args: [author, row.title, at],
      },
    ],
    "write"
  );
  return { ok: true, id: Number(rs[0].lastInsertRowid), status: "open", author };
}

const STATUS_SQL = `(SELECT e.event FROM proposal_events e WHERE e.proposal_id = p.id ORDER BY e.id DESC LIMIT 1)`;

async function getProposal(id) {
  await ensureProposalTables();
  const row = await dbGet(`SELECT p.*, ${STATUS_SQL} AS last_event FROM card_proposals p WHERE p.id = ?`, [Number(id)]);
  return row ? shape(row) : null;
}

function shape(r) {
  return {
    id: Number(r.id),
    ticker: r.ticker || null,
    kind: r.kind,
    title: r.title,
    change: r.change_text,
    evidence: r.evidence,
    ruleAmended: r.rule_amended,
    author: r.author,
    methodVersion: r.method_version,
    createdAt: r.created_at,
    status: r.last_event === "created" ? "open" : r.last_event,
  };
}

async function listOpenProposals() {
  await ensureProposalTables();
  const rows = await dbAll(
    `SELECT p.*, ${STATUS_SQL} AS last_event FROM card_proposals p ORDER BY p.created_at DESC`
  );
  return rows.map(shape).filter((p) => p.status === "open");
}

/**
 * The owner's decision. Only an open proposal can be decided, once; the event is
 * the whole effect (a proposal never edits a card or the method by itself).
 */
async function decideProposal({ id, action, reason, actor, now = new Date() }) {
  if (!actor || !String(actor).startsWith("owner")) throw new AssessmentError(403, "Only the owner decides a proposal.");
  if (action !== "approve" && action !== "reject") throw new AssessmentError(400, "action must be approve or reject.");
  const why = String(reason || "").trim();
  if (why.length < RULES.minReasonChars) throw new AssessmentError(400, "Every decision needs a reason.");
  const p = await getProposal(id);
  if (!p) throw new AssessmentError(404, "No such proposal.");
  if (p.status !== "open") throw new AssessmentError(409, `Proposal ${p.id} was already ${p.status}.`);
  const at = new Date(now).toISOString();
  const event = action === "approve" ? "approved" : "rejected";
  // Guarded insert: only lands if the newest event is still 'created' (no double decision).
  const rs = await dbExecute(
    `INSERT INTO proposal_events (proposal_id, event, actor, reason, at)
     SELECT ?, ?, ?, ?, ? WHERE (SELECT event FROM proposal_events WHERE proposal_id = ? ORDER BY id DESC LIMIT 1) = 'created'`,
    [p.id, event, actor, why, at, p.id]
  );
  if (!Number(rs.rowsAffected)) throw new AssessmentError(409, `Proposal ${p.id} was already decided.`);
  return { ok: true, id: p.id, status: event, actor, at };
}

async function proposalEvents(id) {
  await ensureProposalTables();
  return dbAll(`SELECT event, actor, reason, at FROM proposal_events WHERE proposal_id = ? ORDER BY id`, [Number(id)]);
}

module.exports = { ensureProposalTables, createProposal, getProposal, listOpenProposals, decideProposal, proposalEvents };
