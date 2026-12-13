/** Paper desk page document: validated, stored append-only, owner-only read, bearer-only write. Local SQLite file, never Turso. */
const { test, before, after } = require("node:test");
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const os = require("node:os");
const path = require("node:path");

process.env.TURSO_DATABASE_URL = `file:${path.join(os.tmpdir(), `paper-desk-${process.pid}-${Date.now()}.db`)}`;
process.env.TURSO_AUTH_TOKEN = "";

const { hashPassword } = require("../lib/siteGate");
const crowd = require("../services/crowdSignals");

const OWNER_PW = crypto.randomBytes(12).toString("hex");
const FAMILY_PW = crypto.randomBytes(12).toString("hex");
const TOKEN = crypto.randomBytes(16).toString("hex");
let server;
let base;

const doc = () => ({ schema: crowd.PAPERDESK_SCHEMA, paper_only: true, as_of: "2026-12-14",
  card: [{ model_id: "m1", seat: "live", ticker: "NVDA", call: "CALL", strike: 100, expiry: "2027-01-15", entry: 4.2, contracts: 2 },
    { model_id: "m1", seat: "live", ticker: "AMD", call: "NO TRADE", why: ["inside the no-trade band"] }],
  scoreboard: [{ model_id: "m1", seat: "live", status: "active", closed_trades: 0, pnl: null, win_rate: null }], promotions: [] });

async function login(pw) {
  const res = await fetch(base + "/login", { method: "POST", redirect: "manual", headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ password: pw, next: "/signals" }).toString() });
  return (res.headers.get("set-cookie") || "").split(";")[0];
}
const push = (d, token = TOKEN) => fetch(base + "/api/signals/sync", { method: "POST",
  headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) }, body: JSON.stringify(d) });

before(async () => {
  process.env.STOCKS_SESSION_SECRET = "s".repeat(48);
  process.env.STOCKS_GATE_PASSWORD_HASH = hashPassword(FAMILY_PW);
  process.env.STOCKS_OWNER_PASSWORD_HASH = hashPassword(OWNER_PW);
  process.env.CROWD_SIGNAL_SYNC_TOKEN = TOKEN;
  const { app } = require("../server");
  await new Promise((resolve) => { server = app.listen(0, "127.0.0.1", resolve); });
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server && server.close());

test("validator rejects a document that is not paper only, has a bad call, or a bad date", () => {
  assert.throws(() => crowd.validatePaperDesk({ ...doc(), paper_only: false }), /paper_only/);
  assert.throws(() => crowd.validatePaperDesk({ ...doc(), as_of: "today" }), /as_of/);
  const bad = doc(); bad.card[0].call = "BUY";
  assert.throws(() => crowd.validatePaperDesk(bad), /CALL, PUT or NO TRADE/);
  assert.doesNotThrow(() => crowd.validatePaperDesk(doc()));
});

test("sync needs the bearer token; the newest document is what the owner reads; family cannot read it", async () => {
  assert.equal((await push(doc(), "")).status, 401);
  const r = await push(doc());
  assert.equal(r.status, 201);
  assert.equal((await r.json()).kind, "paperdesk");
  const second = doc(); second.as_of = "2026-12-15";
  assert.equal((await push(second)).status, 201);
  const owner = await login(OWNER_PW);
  const got = await (await fetch(base + "/api/signals/paper-desk", { headers: { Cookie: owner } })).json();
  assert.equal(got.as_of, "2026-12-15");
  assert.equal(got.card[1].call, "NO TRADE");
  const family = await login(FAMILY_PW);
  assert.notEqual((await fetch(base + "/api/signals/paper-desk", { headers: { Cookie: family }, redirect: "manual" })).status, 200);
});

test("a bad document is a 400 with the reasons", async () => {
  const bad = doc(); bad.card = "nope";
  const r = await push(bad);
  assert.equal(r.status, 400);
  assert.ok((await r.json()).fields.length);
});
