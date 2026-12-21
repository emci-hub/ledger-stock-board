/**
 * Starred stocks, kept per "who's looking" name so every phone and PC that picks the same name sees the same list.
 * There are no accounts: the name is a label, not a login (the site gate still guards every call). Last write wins.
 * The list only ever holds ticker symbols; the page filters them to the frozen 39.
 */
const { dbExecute } = require("../db/schema");

const NAME_RE = /^[A-Za-z0-9][A-Za-z0-9 .'-]{0,19}$/;
const TICKER_RE = /^[A-Z][A-Z0-9.-]{0,9}$/;
const MAX_PROFILES = 12;
const MAX_STARS = 60;

class StarsError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}

let ready;
function ensureTables(exec = dbExecute) {
  if (ready && exec === dbExecute) return ready;
  const p = exec(`CREATE TABLE IF NOT EXISTS star_profiles (
    key TEXT PRIMARY KEY, name TEXT NOT NULL, stars_json TEXT NOT NULL, updated_at TEXT NOT NULL)`);
  if (exec === dbExecute) ready = p;
  return p;
}

function cleanName(raw) {
  const name = String(raw == null ? "" : raw).trim().replace(/\s+/g, " ");
  if (!NAME_RE.test(name)) throw new StarsError(400, "Use 1 to 20 letters, numbers or spaces for the name.");
  return name;
}
function cleanStars(list) {
  if (!Array.isArray(list)) throw new StarsError(400, "stars must be a list of tickers");
  const out = [], seen = {};
  list.forEach((t) => {
    const s = String(t).toUpperCase();
    if (TICKER_RE.test(s) && !seen[s]) { seen[s] = 1; out.push(s); }
  });
  if (out.length > MAX_STARS) throw new StarsError(400, "too many starred stocks");
  return out;
}

async function profiles({ exec = dbExecute } = {}) {
  await ensureTables(exec);
  const r = await exec(`SELECT name FROM star_profiles ORDER BY name COLLATE NOCASE`);
  return r.rows.map((x) => String(x.name));
}

async function get(rawName, { exec = dbExecute } = {}) {
  const name = cleanName(rawName);
  await ensureTables(exec);
  const r = await exec(`SELECT name, stars_json, updated_at FROM star_profiles WHERE key = ?`, [name.toLowerCase()]);
  const row = r.rows[0];
  return row ? { name: String(row.name), stars: JSON.parse(row.stars_json), updatedAt: String(row.updated_at) } : { name, stars: [], updatedAt: null };
}

async function put(rawName, stars, { exec = dbExecute, now = () => new Date().toISOString() } = {}) {
  const name = cleanName(rawName), list = cleanStars(stars);
  await ensureTables(exec);
  const key = name.toLowerCase();
  const have = await exec(`SELECT name FROM star_profiles WHERE key = ?`, [key]);
  if (!have.rows.length) {
    const n = await exec(`SELECT COUNT(*) AS n FROM star_profiles`);
    if (Number(n.rows[0].n) >= MAX_PROFILES) throw new StarsError(409, "There are already " + MAX_PROFILES + " names. Pick one of them.");
  }
  const at = now();
  await exec(`INSERT INTO star_profiles (key, name, stars_json, updated_at) VALUES (?, ?, ?, ?)
    ON CONFLICT(key) DO UPDATE SET stars_json = excluded.stars_json, updated_at = excluded.updated_at`,
  [key, have.rows.length ? String(have.rows[0].name) : name, JSON.stringify(list), at]);
  return { name: have.rows.length ? String(have.rows[0].name) : name, stars: list, updatedAt: at };
}

module.exports = { StarsError, NAME_RE, MAX_PROFILES, MAX_STARS, cleanName, cleanStars, profiles, get, put };
