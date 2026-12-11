/**
 * Event Desk snapshot (unified app). The cards are COUNTED on emci's PC (crowd-data event-objects: reader label ->
 * Day 0 price -> pooled cells) and pushed here with POST /api/events/sync. This module validates and stores the
 * latest snapshot. It never computes, estimates or AI-fills a number (CLAUDE.md rule 1): odds are shown only when the
 * PC says the cell earned them, otherwise the page says "too few cases".
 */
const crypto = require("crypto");
const { dbExecute } = require("../db/schema");

const SCHEMA = "event-desk/1";
const MAX_CARDS = 2000;
const MAX_BYTES = 2 * 1024 * 1024;
const isObj = (v) => Boolean(v) && typeof v === "object" && !Array.isArray(v);

class EventDeskError extends Error {
  constructor(errors) {
    super(`Invalid event desk snapshot: ${errors.slice(0, 5).join("; ")}`);
    this.name = "EventDeskError";
    this.errors = errors;
  }
}

function validate(doc) {
  const errors = [];
  if (!isObj(doc)) throw new EventDeskError(["body must be an object"]);
  if (doc.schema !== SCHEMA) errors.push(`schema must be "${SCHEMA}"`);
  if (!Array.isArray(doc.cells)) errors.push("cells must be an array");
  if (!Array.isArray(doc.cards)) errors.push("cards must be an array");
  else if (doc.cards.length > MAX_CARDS) errors.push(`cards over ${MAX_CARDS}`);
  (Array.isArray(doc.cards) ? doc.cards : []).slice(0, MAX_CARDS).forEach((c, i) => {
    if (!isObj(c)) return errors.push(`cards[${i}] must be an object`);
    if (typeof c.ticker !== "string" || !c.ticker) errors.push(`cards[${i}].ticker is required`);
    if (!/^\d{4}-\d{2}-\d{2}$/.test(String(c.day0 || ""))) errors.push(`cards[${i}].day0 must be YYYY-MM-DD`);
    if (typeof c.tier !== "string") errors.push(`cards[${i}].tier is required`);
    if (c.odds != null && !isObj(c.odds)) errors.push(`cards[${i}].odds must be an object or null`);
  });
  if (JSON.stringify(doc).length > MAX_BYTES) errors.push("snapshot over 2 MB");
  if (errors.length) throw new EventDeskError(errors);
}

let ready;
function ensureTables(exec = dbExecute) {
  if (ready && exec === dbExecute) return ready;
  const p = exec(`CREATE TABLE IF NOT EXISTS event_desk_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT, doc_hash TEXT NOT NULL, body_json TEXT NOT NULL, received_at TEXT NOT NULL)`);
  if (exec === dbExecute) ready = p;
  return p;
}

async function save(doc, { exec = dbExecute, now = () => new Date().toISOString() } = {}) {
  validate(doc);
  await ensureTables(exec);
  const hash = crypto.createHash("sha256").update(JSON.stringify(doc)).digest("hex");
  const received = now();
  const r = await exec(`INSERT INTO event_desk_snapshots (doc_hash, body_json, received_at) VALUES (?, ?, ?)`,
    [hash, JSON.stringify(doc), received]);
  return { ok: true, id: Number(r.lastInsertRowid), receivedAt: received, cards: doc.cards.length, cells: doc.cells.length };
}

async function latest({ exec = dbExecute } = {}) {
  await ensureTables(exec);
  const r = await exec(`SELECT * FROM event_desk_snapshots ORDER BY id DESC LIMIT 1`);
  const row = r.rows[0];
  return row ? { ...JSON.parse(row.body_json), received_at: row.received_at } : null;
}

module.exports = { SCHEMA, EventDeskError, validate, save, latest };
