/**
 * Site login gate (Stock Desk chunk 1a). Runs the real server.js app on a
 * random port; nothing here starts crons or touches Turso.
 */
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert/strict");
const crypto = require("node:crypto");

const { createSiteGate, hashPassword, safeNext } = require("../lib/siteGate");
const gateConfig = require("../config/siteGate.json");

// Test-only throwaway values, generated fresh each run.
const FAMILY_PW = crypto.randomBytes(12).toString("hex");
const OWNER_PW = crypto.randomBytes(12).toString("hex");
const PAPER_TOKEN = crypto.randomBytes(16).toString("hex");
const FAMILY_HASH = hashPassword(FAMILY_PW);
const OWNER_HASH = hashPassword(OWNER_PW);

const GATE_ENV = ["STOCKS_SESSION_SECRET", "STOCKS_GATE_PASSWORD_HASH", "STOCKS_OWNER_PASSWORD_HASH", "PAPER_SYNC_TOKEN"];
const saved = {};
let server;
let base;

function configure({ family = true, owner = true, secret = true, paper = true } = {}) {
  process.env.STOCKS_SESSION_SECRET = secret ? "s".repeat(48) : "";
  process.env.STOCKS_GATE_PASSWORD_HASH = family ? FAMILY_HASH : "";
  process.env.STOCKS_OWNER_PASSWORD_HASH = owner ? OWNER_HASH : "";
  process.env.PAPER_SYNC_TOKEN = paper ? PAPER_TOKEN : "";
}

async function req(path, { method = "GET", headers = {}, body, html = false } = {}) {
  const h = { ...headers };
  if (html) h.Accept = "text/html";
  else if (!h.Accept) h.Accept = "application/json";
  return fetch(base + path, { method, headers: h, body, redirect: "manual" });
}

async function login(password) {
  const res = await req("/login", {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ password, next: "/watchlist" }).toString(),
  });
  const setCookie = res.headers.get("set-cookie") || "";
  return { res, cookie: setCookie.split(";")[0] };
}

before(async () => {
  for (const k of GATE_ENV) saved[k] = process.env[k];
  configure();
  const { app } = require("../server");
  await new Promise((resolve) => {
    server = app.listen(0, "127.0.0.1", resolve);
  });
  base = `http://127.0.0.1:${server.address().port}`;
});

after(async () => {
  for (const k of GATE_ENV) {
    if (saved[k] === undefined) delete process.env[k];
    else process.env[k] = saved[k];
  }
  await new Promise((resolve) => server.close(resolve));
});

beforeEach(() => configure());

test("static file without a cookie redirects a browser to /login", async () => {
  const res = await req("/theme.css", { html: true });
  assert.equal(res.status, 302);
  assert.match(res.headers.get("location"), /^\/login\?next=/);
});

test("API route without a cookie answers 401", async () => {
  const res = await req("/api/board");
  assert.equal(res.status, 401);
});

test("fails closed with the env unset: 503 on pages and APIs", async () => {
  configure({ family: false });
  assert.equal((await req("/theme.css")).status, 503);
  assert.equal((await req("/api/board")).status, 503);
  configure({ secret: false });
  assert.equal((await req("/api/board")).status, 503);
});

test("/healthz and /login stay open, even with the env unset", async () => {
  configure({ family: false, secret: false });
  assert.equal((await req("/healthz")).status, 200);
  assert.equal((await req("/login", { html: true })).status, 200);
});

test("wrong password is refused with no cookie", async () => {
  const { res, cookie } = await login("not-the-password");
  assert.equal(res.status, 303);
  assert.match(res.headers.get("location"), /e=wrong/);
  assert.equal(cookie, "");
});

test("password in the URL query is ignored", async () => {
  const res = await req(`/login?password=${FAMILY_PW}`, { method: "POST" });
  assert.equal(res.status, 303);
  assert.match(res.headers.get("location"), /e=wrong/);
});

test("family login opens the site but not owner pages", async () => {
  const { res, cookie } = await login(FAMILY_PW);
  assert.equal(res.status, 303);
  assert.equal(res.headers.get("location"), "/watchlist");
  assert.match(res.headers.get("set-cookie"), /HttpOnly/);
  assert.match(res.headers.get("set-cookie"), /SameSite=Lax/);
  assert.equal((await req("/theme.css", { headers: { Cookie: cookie } })).status, 200);
  for (const p of ["/signals", "/dev-status", "/dev-status.html", "/dev%2Dstatus.html", "/DEV-STATUS", "/api/dev/status", "/api/admin/force-refresh"]) {
    const r = await req(p, { headers: { Cookie: cookie } });
    assert.equal(r.status, 403, `${p} should be owner-only`);
  }
});

test("owner login opens owner pages", async () => {
  const { cookie } = await login(OWNER_PW);
  assert.ok(cookie);
  assert.equal((await req("/signals", { headers: { Cookie: cookie }, html: true })).status, 200);
  assert.equal((await req("/dev-status", { headers: { Cookie: cookie }, html: true })).status, 200);
  assert.equal((await req("/theme.css", { headers: { Cookie: cookie } })).status, 200);
});

test("owner pages answer 503 when the owner hash is unset; family site still works", async () => {
  const { cookie } = await login(FAMILY_PW);
  configure({ owner: false });
  assert.equal((await req("/signals", { headers: { Cookie: cookie } })).status, 503);
  assert.equal((await req("/theme.css", { headers: { Cookie: cookie } })).status, 200);
  // The owner password no longer logs anyone in as owner.
  const second = await login(OWNER_PW);
  assert.equal(second.cookie, "");
});

test("a tampered cookie is refused", async () => {
  const { cookie } = await login(FAMILY_PW);
  const [name, value] = cookie.split("=");
  const [payload] = value.split(".");
  const forged = Buffer.from(JSON.stringify({ v: "v1", role: "owner", exp: Date.now() + 1e9 })).toString("base64url");
  assert.equal((await req("/api/board", { headers: { Cookie: `${name}=${forged}.${value.split(".")[1]}` } })).status, 401);
  assert.equal((await req("/api/board", { headers: { Cookie: `${name}=${payload}.AAAA` } })).status, 401);
});

test("changing a password logs out that role's sessions", async () => {
  const { cookie } = await login(FAMILY_PW);
  process.env.STOCKS_GATE_PASSWORD_HASH = hashPassword(FAMILY_PW);
  assert.equal((await req("/api/board", { headers: { Cookie: cookie } })).status, 401);
});

test("bearer paper token reads GET /api/paper; a wrong token does not", async () => {
  const ok = await req("/api/paper", { headers: { Authorization: `Bearer ${PAPER_TOKEN}` } });
  assert.notEqual(ok.status, 401);
  assert.notEqual(ok.status, 503);
  const bad = await req("/api/paper", { headers: { Authorization: "Bearer nope" } });
  assert.equal(bad.status, 401);
  // The token only opens that one read, nothing else.
  const other = await req("/api/paper/history", { headers: { Authorization: `Bearer ${PAPER_TOKEN}` } });
  assert.equal(other.status, 401);
});

test("POST /api/paper/sync keeps its own bearer auth even with the gate unconfigured", async () => {
  configure({ family: false, secret: false });
  const res = await req("/api/paper/sync", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: "{}",
  });
  assert.equal(res.status, 401);
});

test("CORS no longer answers other origins", async () => {
  const res = await req("/healthz", { headers: { Origin: "https://evil.example" } });
  assert.equal(res.headers.get("access-control-allow-origin"), null);
});

test("login is throttled after the configured number of failures", () => {
  let t = 1_000_000;
  const env = { STOCKS_SESSION_SECRET: "x".repeat(40), STOCKS_GATE_PASSWORD_HASH: FAMILY_HASH };
  const gate = createSiteGate({ env, now: () => t });
  const run = (password) => {
    const out = {};
    const res = {
      setHeader: (k, v) => (out[k] = v),
      redirect: (code, loc) => Object.assign(out, { code, loc }),
    };
    gate.handleLogin({ ip: "1.2.3.4", body: { password }, secure: true }, res);
    return out;
  };
  for (let i = 0; i < gateConfig.loginThrottle.maxAttempts; i += 1) {
    assert.match(run("wrong").loc, /e=wrong/);
  }
  assert.match(run(FAMILY_PW).loc, /e=throttled/);
  t += gateConfig.loginThrottle.windowMinutes * 60 * 1000 + 1;
  const ok = run(FAMILY_PW);
  assert.equal(ok.loc, "/");
  assert.match(ok["Set-Cookie"], /Secure/);
});

test("sessions expire", () => {
  let t = 5_000_000;
  const env = { STOCKS_SESSION_SECRET: "x".repeat(40), STOCKS_GATE_PASSWORD_HASH: FAMILY_HASH };
  const gate = createSiteGate({ env, now: () => t });
  const { value } = gate.signSession("family");
  const reqFor = () => ({ headers: { cookie: `${gateConfig.cookieName}=${value}` } });
  assert.equal(gate.readSession(reqFor()).role, "family");
  t += gateConfig.sessionHours.family * 3600 * 1000 + 1;
  assert.equal(gate.readSession(reqFor()), null);
});

test("login redirect target stays on this site", () => {
  assert.equal(safeNext("//evil.example"), "/");
  assert.equal(safeNext("https://evil.example"), "/");
  assert.equal(safeNext("/\\evil.example"), "/");
  assert.equal(safeNext("/watchlist?x=1"), "/watchlist?x=1");
});

test("no hard-coded dev password is left in server.js", () => {
  const src = require("node:fs").readFileSync(require.resolve("../server"), "utf8");
  assert.doesNotMatch(src, /DEV_STATUS_PASSWORD|ledger_dev|expectedDevPassword/);
});
