/**
 * Stock Desk Phase 2 — append-only records, agent drafts, owner approval (Part 5 R1–R6).
 */
const { test, before, after } = require("node:test");
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const os = require("node:os");
const path = require("node:path");
const fs = require("node:fs");

const { hashPassword } = require("../lib/siteGate");
const { mapLegacyVerdict } = require("../lib/faceCard/legacyVerdict");
const { METHOD_VERSION } = require("../lib/faceCard/constants");
const zzzt = require("./fixtures/zzzt.json");

const FAMILY = crypto.randomBytes(10).toString("hex");
const OWNER_PW = crypto.randomBytes(10).toString("hex");
const OWNER_TOKEN = crypto.randomBytes(16).toString("hex");
const AGENT_TOKEN = crypto.randomBytes(16).toString("hex");
const ENV = ["STOCKS_SESSION_SECRET", "STOCKS_GATE_PASSWORD_HASH", "STOCKS_OWNER_PASSWORD_HASH", "ASSESSMENT_OWNER_TOKEN", "ASSESSMENT_AGENT_TOKEN", "TURSO_DATABASE_URL"];
const saved = {};
let server;
let base;
let familyCookie;
let ownerCookie;

async function login(pw) {
  const res = await fetch(`${base}/login`, {
    method: "POST",
    redirect: "manual",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ password: pw }).toString(),
  });
  return (res.headers.get("set-cookie") || "").split(";")[0];
}

function call(method, p, { token, cookie, body } = {}) {
  const headers = { Accept: "application/json" };
  if (token) headers.Authorization = `Bearer ${token}`;
  if (cookie) headers.Cookie = cookie;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  return fetch(base + p, { method, headers, redirect: "manual", body: body === undefined ? undefined : JSON.stringify(body) });
}

const record = () => {
  const r = JSON.parse(JSON.stringify(zzzt));
  delete r.author;
  return r;
};

before(async () => {
  for (const k of ENV) saved[k] = process.env[k];
  process.env.TURSO_DATABASE_URL = `file:${path.join(fs.mkdtempSync(path.join(os.tmpdir(), "ledger-assess-")), "t.db")}`;
  process.env.STOCKS_SESSION_SECRET = "a".repeat(48);
  process.env.STOCKS_GATE_PASSWORD_HASH = hashPassword(FAMILY);
  process.env.STOCKS_OWNER_PASSWORD_HASH = hashPassword(OWNER_PW);
  process.env.ASSESSMENT_OWNER_TOKEN = OWNER_TOKEN;
  process.env.ASSESSMENT_AGENT_TOKEN = AGENT_TOKEN;
  const { app } = require("../server");
  await new Promise((r) => (server = app.listen(0, "127.0.0.1", r)));
  base = `http://127.0.0.1:${server.address().port}`;
  familyCookie = await login(FAMILY);
  ownerCookie = await login(OWNER_PW);
});

after(async () => {
  for (const k of ENV) {
    if (saved[k] === undefined) delete process.env[k];
    else process.env[k] = saved[k];
  }
  await new Promise((r) => server.close(r));
});

test("endpoints fail closed when the tokens are unset", async () => {
  const o = process.env.ASSESSMENT_OWNER_TOKEN;
  const a = process.env.ASSESSMENT_AGENT_TOKEN;
  process.env.ASSESSMENT_OWNER_TOKEN = "";
  process.env.ASSESSMENT_AGENT_TOKEN = "";
  try {
    assert.equal((await call("POST", "/api/assessments", { token: "x", body: {} })).status, 503);
  } finally {
    process.env.ASSESSMENT_OWNER_TOKEN = o;
    process.env.ASSESSMENT_AGENT_TOKEN = a;
  }
});

test("a site login alone cannot write a record", async () => {
  const body = { record: record(), reason: "test" };
  assert.equal((await call("POST", "/api/assessments", { cookie: ownerCookie, body })).status, 401);
  assert.equal((await call("POST", "/api/assessments", { cookie: familyCookie, body })).status, 401);
});

let draftId;
test("agent token stores a draft authored agent:<name>@method-<version>", async () => {
  const res = await call("POST", "/api/assessments", { token: AGENT_TOKEN, body: { record: record(), reason: "first draft", agent: "desk" } });
  assert.equal(res.status, 201);
  const out = await res.json();
  assert.equal(out.status, "draft");
  assert.equal(out.author, `agent:desk@method-${METHOD_VERSION}`);
  draftId = out.id;
});

test("a draft never renders on the card or appears in the card API", async () => {
  const res = await call("GET", `/api/card/${zzzt.ticker}`, { cookie: familyCookie });
  assert.equal(res.status, 404);
});

test("a body author that does not match the token is refused", async () => {
  const r = { ...record(), author: "owner" };
  const res = await call("POST", "/api/assessments", { token: AGENT_TOKEN, body: { record: r, reason: "sneaky", agent: "desk" } });
  assert.equal(res.status, 400);
});

test("every change needs a reason", async () => {
  const res = await call("POST", "/api/assessments", { token: AGENT_TOKEN, body: { record: record(), agent: "desk" } });
  assert.equal(res.status, 400);
});

test("promotion with the agent token or with only the site login fails", async () => {
  assert.equal((await call("POST", `/api/assessments/${draftId}/approve`, { token: AGENT_TOKEN, body: { reason: "ok" } })).status, 403);
  assert.equal((await call("POST", `/api/assessments/${draftId}/approve`, { cookie: ownerCookie, body: { reason: "ok" } })).status, 401);
  assert.equal((await call("POST", `/api/assessments/${draftId}/approve`, { cookie: familyCookie, body: { reason: "ok" } })).status, 401);
});

test("owner drafts list: owner login or owner token, never the family login", async () => {
  assert.equal((await call("GET", "/api/assessments/drafts", { cookie: familyCookie })).status, 401);
  const res = await call("GET", "/api/assessments/drafts", { cookie: ownerCookie });
  assert.equal(res.status, 200);
  assert.deepEqual((await res.json()).drafts.map((d) => Number(d.id)), [draftId]);
});

test("owner approval promotes the draft, logs it, and the card shows it", async () => {
  const res = await call("POST", `/api/assessments/${draftId}/approve`, { token: OWNER_TOKEN, body: { reason: "checked the vote date" } });
  assert.equal(res.status, 201);
  const out = await res.json();
  assert.equal(out.fromDraftId, draftId);
  assert.equal(out.author, `agent:desk@method-${METHOD_VERSION}`);

  const card = await (await call("GET", `/api/card/${zzzt.ticker}`, { cookie: familyCookie })).json();
  assert.equal(card.ok, true);
  assert.equal(card.card.recordMeta.fromDraftId, draftId);
  assert.equal(card.card.author, out.author);

  const hist = await (await call("GET", `/api/assessments/${zzzt.ticker}/history`, { token: OWNER_TOKEN })).json();
  assert.deepEqual(hist.events.map((e) => e.event), ["draft_approved", "draft_created"]);
  assert.equal(Number(hist.events[0].draft_id), draftId);

  assert.equal((await call("POST", `/api/assessments/${draftId}/approve`, { token: OWNER_TOKEN, body: { reason: "again" } })).status, 409);
});

test("no live row from a draft exists without its approval event", async () => {
  const { dbAll } = require("../db/schema");
  const orphans = await dbAll(`
    SELECT r.id FROM assessment_records r
     WHERE r.from_draft_id IS NOT NULL
       AND NOT EXISTS (SELECT 1 FROM card_change_log l WHERE l.record_id = r.id AND l.event = 'draft_approved')`);
  assert.deepEqual(orphans, []);
});

test("owner token writes a live record directly, author owner, newest version wins", async () => {
  const r = record();
  r.assessment.casePct = 60;
  const res = await call("POST", "/api/assessments", { token: OWNER_TOKEN, body: { record: r, reason: "owner re-grade" } });
  assert.equal(res.status, 201);
  const out = await res.json();
  assert.equal(out.status, "live");
  assert.equal(out.author, "owner");
  const card = await (await call("GET", `/api/card/${zzzt.ticker}`, { cookie: familyCookie })).json();
  assert.equal(card.card.recordMeta.version, out.version);
  assert.equal(card.card.author, "owner");
});

test("records are append-only: nothing was updated or deleted", async () => {
  const { dbAll } = require("../db/schema");
  const rows = await dbAll(`SELECT version, status FROM assessment_records WHERE ticker = ? ORDER BY version`, [zzzt.ticker]);
  assert.deepEqual(rows.map((x) => [Number(x.version), x.status]), [[1, "draft"], [2, "live"], [3, "live"]]);
});

test("legacy verdicts map once, and only ever to FOUND or nothing", () => {
  assert.equal(mapLegacyVerdict("add").mappedTo, "FOUND");
  assert.equal(mapLegacyVerdict("ignore").mappedTo, null);
  assert.equal(mapLegacyVerdict("nonsense"), null);
  assert.match(mapLegacyVerdict("watch").rule, /never sets/);
});
