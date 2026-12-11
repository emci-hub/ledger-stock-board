/** Event Desk: push needs the bearer token, bad shapes are 400, the page needs login, thin cells carry no odds. */
const { test, before, after } = require("node:test");
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const os = require("node:os");
const path = require("node:path");

process.env.TURSO_DATABASE_URL = `file:${path.join(os.tmpdir(), `event-desk-${process.pid}-${Date.now()}.db`)}`;
process.env.TURSO_AUTH_TOKEN = "";
const { hashPassword } = require("../lib/siteGate");
const eventDesk = require("../services/eventDesk");

const TOKEN = crypto.randomBytes(16).toString("hex");
const FAMILY_PW = crypto.randomBytes(12).toString("hex");
let server;
let base;

const doc = () => ({
  schema: "event-desk/1", scope: "test", cells: [{ era: "ai_race", pool: "RESULTS_OUTLOOK", tier: "confirmed", events: 3, earns_odds: false }],
  cards: [{ ticker: "NVDA", day0: "2026-01-05", tier: "confirmed", odds: null, odds_note: "too few cases (n=3, need 30)" }],
});
const push = (body, token = TOKEN) => fetch(base + "/api/events/sync", {
  method: "POST", headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
  body: JSON.stringify(body),
});

before(async () => {
  process.env.STOCKS_SESSION_SECRET = "s".repeat(48);
  process.env.STOCKS_GATE_PASSWORD_HASH = hashPassword(FAMILY_PW);
  process.env.CROWD_SIGNAL_SYNC_TOKEN = TOKEN;
  const { app } = require("../server");
  await new Promise((r) => { server = app.listen(0, "127.0.0.1", r); });
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server && server.close());

test("push needs the token", async () => {
  assert.equal((await push(doc(), "")).status, 401);
  assert.equal((await push(doc(), "wrong")).status, 401);
});

test("bad shape is 400 with fields", async () => {
  const r = await push({ schema: "nope", cells: [], cards: [{ ticker: "" }] });
  assert.equal(r.status, 400);
  assert.ok((await r.json()).fields.length >= 2);
});

test("a good snapshot is stored and read back; thin cell carries no odds", async () => {
  const r = await push(doc());
  assert.equal(r.status, 201);
  const latest = await eventDesk.latest();
  assert.equal(latest.cards[0].odds, null);
  assert.match(latest.cards[0].odds_note, /too few cases/);
});

test("reading and the page need the site login", async () => {
  assert.equal((await fetch(base + "/api/events", { redirect: "manual" })).status === 200, false);
  assert.equal((await fetch(base + "/events", { redirect: "manual" })).status === 200, false);
});
