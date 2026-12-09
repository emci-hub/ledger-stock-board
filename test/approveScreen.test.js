/**
 * Stock Desk Phase 5 — one approval channel for agent drafts and system proposals.
 * Owner login only (never the family password, never an agent token); every
 * decision needs a reason and is logged; a proposal never edits a card itself.
 */
const { test, before, after } = require("node:test");
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const os = require("node:os");
const path = require("node:path");
const fs = require("node:fs");

const { hashPassword } = require("../lib/siteGate");
const zzzt = require("./fixtures/zzzt.json");

const FAMILY = crypto.randomBytes(10).toString("hex");
const OWNER_PW = crypto.randomBytes(10).toString("hex");
const OWNER_TOKEN = crypto.randomBytes(16).toString("hex");
const AGENT_TOKEN = crypto.randomBytes(16).toString("hex");
const ENV = ["STOCKS_SESSION_SECRET", "STOCKS_GATE_PASSWORD_HASH", "STOCKS_OWNER_PASSWORD_HASH", "ASSESSMENT_OWNER_TOKEN", "ASSESSMENT_AGENT_TOKEN", "TURSO_DATABASE_URL"];
const saved = {};
let server;
let base;
let family;
let owner;
const H = { "X-Desk-Approve": "1" };

async function login(pw) {
  const res = await fetch(`${base}/login`, {
    method: "POST",
    redirect: "manual",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ password: pw }).toString(),
  });
  return (res.headers.get("set-cookie") || "").split(";")[0];
}

function call(method, p, { cookie, token, body, headers = {} } = {}) {
  const h = { Accept: "application/json", ...headers };
  if (cookie) h.Cookie = cookie;
  if (token) h.Authorization = `Bearer ${token}`;
  if (body !== undefined) h["Content-Type"] = "application/json";
  return fetch(base + p, { method, headers: h, redirect: "manual", body: body === undefined ? undefined : JSON.stringify(body) });
}

function draftRecord(ticker) {
  const r = JSON.parse(JSON.stringify(zzzt));
  delete r.author;
  r.ticker = ticker;
  return r;
}

before(async () => {
  for (const k of ENV) saved[k] = process.env[k];
  process.env.TURSO_DATABASE_URL = `file:${path.join(fs.mkdtempSync(path.join(os.tmpdir(), "ledger-approve-")), "t.db")}`;
  process.env.STOCKS_SESSION_SECRET = "a".repeat(48);
  process.env.STOCKS_GATE_PASSWORD_HASH = hashPassword(FAMILY);
  process.env.STOCKS_OWNER_PASSWORD_HASH = hashPassword(OWNER_PW);
  process.env.ASSESSMENT_OWNER_TOKEN = OWNER_TOKEN;
  process.env.ASSESSMENT_AGENT_TOKEN = AGENT_TOKEN;
  const { app } = require("../server");
  await new Promise((r) => (server = app.listen(0, "127.0.0.1", r)));
  base = `http://127.0.0.1:${server.address().port}`;
  family = await login(FAMILY);
  owner = await login(OWNER_PW);
});

after(async () => {
  for (const k of ENV) {
    if (saved[k] === undefined) delete process.env[k];
    else process.env[k] = saved[k];
  }
  await new Promise((r) => server.close(r));
});

test("the family login never opens the approve screen or its API (R5)", async () => {
  for (const p of ["/desk/approve", "/api/desk-approve/queue", "/desk-approve.js"]) {
    assert.equal((await call("GET", p, { cookie: family })).status, 403, p);
  }
  assert.equal((await call("POST", "/api/desk-approve/drafts/1", { cookie: family, headers: H, body: { reason: "nope" } })).status, 403);
  assert.equal((await call("GET", "/desk/approve", { cookie: owner })).status, 200);
});

test("an agent token can't approve through the screen's API", async () => {
  const r = await call("POST", "/api/desk-approve/drafts/1", { token: AGENT_TOKEN, headers: H, body: { reason: "sneaky" } });
  assert.notEqual(r.status, 201);
});

test("draft → queue → owner tap → live card, logged with the screen as actor", async () => {
  const w = await call("POST", "/api/assessments", { token: AGENT_TOKEN, body: { agent: "desk", record: draftRecord("QQA"), reason: "agent draft" } });
  assert.equal(w.status, 201);
  const { id } = await w.json();
  assert.equal((await call("GET", "/api/card/QQA", { cookie: family })).status, 404, "draft never renders");

  const q = await (await call("GET", "/api/desk-approve/queue", { cookie: owner })).json();
  const d = q.drafts.find((x) => x.id === id);
  assert.ok(d);
  assert.equal(d.ticker, "QQA");
  assert.equal(d.state, zzzt.state);

  assert.equal((await call("POST", `/api/desk-approve/drafts/${id}`, { cookie: owner, body: { reason: "looks right" } })).status, 403, "no header → refused");
  assert.equal(
    (await call("POST", `/api/desk-approve/drafts/${id}`, { cookie: owner, headers: { ...H, Origin: "https://evil.example" }, body: { reason: "looks right" } })).status,
    403,
    "cross-site → refused"
  );
  assert.equal((await call("POST", `/api/desk-approve/drafts/${id}`, { cookie: owner, headers: H, body: { reason: "" } })).status, 400, "reason required");
  const ok = await call("POST", `/api/desk-approve/drafts/${id}`, { cookie: owner, headers: H, body: { reason: "looks right" } });
  assert.equal(ok.status, 201);
  assert.equal((await call("GET", "/api/card/QQA", { cookie: family })).status, 200);

  const log = await (await call("GET", "/api/assessments/QQA/history", { cookie: owner })).json();
  const ev = log.events.find((e) => e.event === "draft_approved");
  assert.equal(ev.actor, "owner (approve screen)");
  assert.equal(ev.reason, "looks right");
  const again = await (await call("GET", "/api/desk-approve/queue", { cookie: owner })).json();
  assert.equal(again.drafts.some((x) => x.id === id), false, "approved draft leaves the queue");
});

test("proposals: author from the token, checked shape, owner decides once, card untouched", async () => {
  const good = { ticker: "QQA", kind: "band", title: "Tighten GOOD band", change: "GOOD high 22 → 21", evidence: "three closes rejected at 21.5", ruleAmended: "§10.8 LONG-TERM STOCK bands" };
  assert.equal((await call("POST", "/api/assessments/proposals", { token: AGENT_TOKEN, body: { agent: "desk", proposal: { ...good, author: "owner" } } })).status, 400);
  assert.equal((await call("POST", "/api/assessments/proposals", { token: AGENT_TOKEN, body: { agent: "desk", proposal: { ...good, kind: "vibes" } } })).status, 400);
  assert.equal((await call("POST", "/api/assessments/proposals", { token: AGENT_TOKEN, body: { agent: "desk", proposal: { ...good, evidence: "" } } })).status, 400);
  assert.equal((await call("POST", "/api/assessments/proposals", { cookie: owner, body: { proposal: good } })).status, 401, "needs a token, not a login");

  const c = await call("POST", "/api/assessments/proposals", { token: AGENT_TOKEN, body: { agent: "desk", proposal: good } });
  assert.equal(c.status, 201);
  const { id, author } = await c.json();
  assert.match(author, /^agent:desk@method-v/);

  const before = await (await call("GET", "/api/card/QQA", { cookie: family })).json();
  const q = await (await call("GET", "/api/desk-approve/queue", { cookie: owner })).json();
  assert.ok(q.proposals.some((p) => p.id === id && p.status === "open"));

  assert.equal((await call("POST", `/api/desk-approve/proposals/${id}`, { cookie: family, headers: H, body: { action: "approve", reason: "ok" } })).status, 403);
  assert.equal((await call("POST", `/api/desk-approve/proposals/${id}`, { cookie: owner, headers: H, body: { action: "maybe", reason: "ok" } })).status, 400);
  const ok = await call("POST", `/api/desk-approve/proposals/${id}`, { cookie: owner, headers: H, body: { action: "approve", reason: "evidence holds" } });
  assert.equal(ok.status, 201);
  assert.equal((await ok.json()).status, "approved");
  assert.equal((await call("POST", `/api/desk-approve/proposals/${id}`, { cookie: owner, headers: H, body: { action: "reject", reason: "changed mind" } })).status, 409);

  const after = await (await call("GET", "/api/card/QQA", { cookie: family })).json();
  assert.deepEqual(after.card.boxes, before.card.boxes, "approval alone never edits the card");
  assert.equal((await (await call("GET", "/api/desk-approve/queue", { cookie: owner })).json()).proposals.some((p) => p.id === id), false);

  const { proposalEvents } = require("../services/proposals");
  const evs = await proposalEvents(id);
  assert.deepEqual(evs.map((e) => e.event), ["created", "approved"]);
  assert.equal(evs[1].actor, "owner (approve screen)");
});

test("a method-rule proposal needs no ticker and can be rejected", async () => {
  const c = await call("POST", "/api/assessments/proposals", {
    token: OWNER_TOKEN,
    body: { proposal: { kind: "method rule", title: "Gate window 5 days", change: "windowsDays.gate 7 → 5", evidence: "too many chips", ruleAmended: "P4-2" } },
  });
  assert.equal(c.status, 201);
  const { id } = await c.json();
  const r = await call("POST", `/api/desk-approve/proposals/${id}`, { cookie: owner, headers: H, body: { action: "reject", reason: "keep 7 for now" } });
  assert.equal((await r.json()).status, "rejected");
});
