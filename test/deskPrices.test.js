/**
 * Stock Desk Phase 3 — EOD closes pushed from the owner's PC, labelled by source;
 * the card uses them only when the DESK_LIVE_PRICES dial is on.
 */
const { test, before, after } = require("node:test");
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const os = require("node:os");
const path = require("node:path");
const fs = require("node:fs");

const { hashPassword } = require("../lib/siteGate");
const gates = require("../lib/faceCard/gates");
const zzzt = require("./fixtures/zzzt.json");

const PW = crypto.randomBytes(10).toString("hex");
const PRICE_TOKEN = crypto.randomBytes(16).toString("hex");
const OWNER_TOKEN = crypto.randomBytes(16).toString("hex");
const ENV = ["STOCKS_SESSION_SECRET", "STOCKS_GATE_PASSWORD_HASH", "DESK_PRICE_TOKEN", "ASSESSMENT_OWNER_TOKEN", "DESK_LIVE_PRICES", "TURSO_DATABASE_URL"];
const saved = {};
let server;
let base;
let cookie;

function call(method, p, { token, body } = {}) {
  const headers = { Accept: "application/json" };
  if (token) headers.Authorization = `Bearer ${token}`;
  else headers.Cookie = cookie;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  return fetch(base + p, { method, headers, redirect: "manual", body: body === undefined ? undefined : JSON.stringify(body) });
}

before(async () => {
  for (const k of ENV) saved[k] = process.env[k];
  process.env.TURSO_DATABASE_URL = `file:${path.join(fs.mkdtempSync(path.join(os.tmpdir(), "ledger-prices-")), "t.db")}`;
  process.env.STOCKS_SESSION_SECRET = "p".repeat(48);
  process.env.STOCKS_GATE_PASSWORD_HASH = hashPassword(PW);
  process.env.DESK_PRICE_TOKEN = PRICE_TOKEN;
  process.env.ASSESSMENT_OWNER_TOKEN = OWNER_TOKEN;
  const { app } = require("../server");
  await new Promise((r) => (server = app.listen(0, "127.0.0.1", r)));
  base = `http://127.0.0.1:${server.address().port}`;
  const res = await fetch(`${base}/login`, {
    method: "POST",
    redirect: "manual",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ password: PW }).toString(),
  });
  cookie = (res.headers.get("set-cookie") || "").split(";")[0];
  // One live record to price.
  const rec = JSON.parse(JSON.stringify(zzzt));
  delete rec.author;
  const w = await call("POST", "/api/assessments", { token: OWNER_TOKEN, body: { record: rec, reason: "seed for price test" } });
  assert.equal(w.status, 201);
});

after(async () => {
  for (const k of ENV) {
    if (saved[k] === undefined) delete process.env[k];
    else process.env[k] = saved[k];
  }
  await new Promise((r) => server.close(r));
});

const closes = (vals) => vals.map(([date, close]) => ({ ticker: zzzt.ticker, date, close }));

test("price push needs the price token and fails closed without it", async () => {
  assert.equal((await call("POST", "/api/desk/prices", { body: { source: "yfinance", closes: closes([["2026-12-08", 19]]) } })).status, 401);
  const t = process.env.DESK_PRICE_TOKEN;
  process.env.DESK_PRICE_TOKEN = "";
  try {
    assert.equal((await call("POST", "/api/desk/prices", { token: "x", body: {} })).status, 503);
  } finally {
    process.env.DESK_PRICE_TOKEN = t;
  }
});

test("bad shapes and unknown sources are refused", async () => {
  const bad = await call("POST", "/api/desk/prices", { token: PRICE_TOKEN, body: { source: "made-up", closes: [{ ticker: "x y", date: "yesterday", close: -1 }] } });
  assert.equal(bad.status, 400);
  assert.ok((await bad.json()).fields.length >= 2);
});

test("the PC can ask which tickers to pull (live records only)", async () => {
  const body = await (await call("GET", "/api/desk/tickers", { token: PRICE_TOKEN })).json();
  assert.deepEqual(body.tickers, [zzzt.ticker]);
});

test("pushed closes are stored by source and feed the chart history", async () => {
  const res = await call("POST", "/api/desk/prices", {
    token: PRICE_TOKEN,
    body: { source: "yfinance", closes: closes([["2026-12-04", 17.5], ["2026-12-07", 18.2], ["2026-12-08", 19.1]]) },
  });
  assert.equal(res.status, 201);
  // Re-pushing a day replaces that day's close for that source only.
  await call("POST", "/api/desk/prices", { token: PRICE_TOKEN, body: { source: "yfinance", closes: closes([["2026-12-08", 19.0]]) } });
  const { card } = await (await call("GET", `/api/card/${zzzt.ticker}`)).json();
  assert.equal(card.history.source, "yfinance");
  assert.deepEqual(card.history.closes.map((c) => c.close), [17.5, 18.2, 19.0]);
});

test("dial off: the card keeps pricing from the record", async () => {
  delete process.env.DESK_LIVE_PRICES;
  const { card } = await (await call("GET", `/api/card/${zzzt.ticker}`)).json();
  assert.equal(card.price.value, zzzt.price.value);
  assert.equal(card.price.source, undefined);
});

test("dial on: the newest pushed close prices the card, labelled by source and close date", async () => {
  process.env.DESK_LIVE_PRICES = "1";
  try {
    const { card } = await (await call("GET", `/api/card/${zzzt.ticker}`)).json();
    assert.equal(card.price.value, 19.0);
    assert.equal(card.price.closeDate, "2026-12-08");
    assert.equal(card.price.source, "yfinance");
    assert.match(card.footer.source, /yfinance/);
    assert.equal(typeof card.price.stale, "boolean");
  } finally {
    delete process.env.DESK_LIVE_PRICES;
  }
});

test("an end-of-day close is fresh until the next session closes", () => {
  // Tue Dec 8 2026, 15:00 ET: Monday's close is the latest closed session.
  assert.equal(gates.lastClosedSessionDate("2026-12-08T20:00:00Z"), "2026-12-07");
  // Tue Dec 8 2026, 16:30 ET: Tuesday has closed.
  assert.equal(gates.lastClosedSessionDate("2026-12-08T21:30:00Z"), "2026-12-08");
  // Saturday: Friday's close.
  assert.equal(gates.lastClosedSessionDate("2026-12-12T15:00:00Z"), "2026-12-11");
  // Day after Thanksgiving closes early at 13:00 ET.
  assert.equal(gates.lastClosedSessionDate("2026-11-27T18:30:00Z"), "2026-11-27");
});
