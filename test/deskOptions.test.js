/**
 * Stock Desk Phase 6 — option quotes pushed from the PC, Desk IV series kept from
 * day 1, chains pruned, and the DESK_OPTIONS_DATA dial (default off) on the card.
 */
const { test, before, after } = require("node:test");
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const os = require("node:os");
const path = require("node:path");
const fs = require("node:fs");

const { hashPassword } = require("../lib/siteGate");
const { marketDate } = require("../lib/faceCard/gates");
const OPT = require("../config/deskOptions.json");
const zzzt = require("./fixtures/zzzt.json");

const PW = crypto.randomBytes(10).toString("hex");
const PRICE_TOKEN = crypto.randomBytes(16).toString("hex");
const OWNER_TOKEN = crypto.randomBytes(16).toString("hex");
const ENV = ["STOCKS_SESSION_SECRET", "STOCKS_GATE_PASSWORD_HASH", "DESK_PRICE_TOKEN", "ASSESSMENT_OWNER_TOKEN", "DESK_OPTIONS_DATA", "DESK_LIVE_PRICES", "TURSO_DATABASE_URL"];
const saved = {};
let server;
let base;
let cookie;

const today = marketDate(new Date());
const shift = (ymd, n) => new Date(Date.parse(`${ymd}T00:00:00Z`) + n * 86400000).toISOString().slice(0, 10);
const UNDER = { expiry: shift(today, 45), strike: 18, type: "C" };
const OVER = { expiry: shift(today, 600), strike: 15, type: "C" };

function chainFor(ticker, date, ivNear = 0.4) {
  const rows = [];
  for (const [dte, iv] of [[20, ivNear], [40, ivNear + 0.1]]) {
    for (const strike of [16, 18, 20]) {
      for (const type of ["C", "P"]) rows.push({ ticker, date, expiry: shift(date, dte), strike, type, bid: 1, ask: 1.2, iv, open_interest: 500, volume: 10, underlying_close: 18 });
    }
  }
  rows.push({ ticker, date, ...UNDER, bid: 0.9, ask: 1.1, iv: 0.5, open_interest: 1200, volume: 40, underlying_close: 18 });
  rows.push({ ticker, date, ...OVER, bid: 5.8, ask: 6.2, iv: 0.45, open_interest: 300, volume: 3, underlying_close: 18 });
  return rows;
}

function call(method, p, { token, body } = {}) {
  const headers = { Accept: "application/json" };
  if (token) headers.Authorization = `Bearer ${token}`;
  else headers.Cookie = cookie;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  return fetch(base + p, { method, headers, redirect: "manual", body: body === undefined ? undefined : JSON.stringify(body) });
}

before(async () => {
  for (const k of ENV) saved[k] = process.env[k];
  process.env.TURSO_DATABASE_URL = `file:${path.join(fs.mkdtempSync(path.join(os.tmpdir(), "ledger-opts-")), "t.db")}`;
  process.env.STOCKS_SESSION_SECRET = "o".repeat(48);
  process.env.STOCKS_GATE_PASSWORD_HASH = hashPassword(PW);
  process.env.DESK_PRICE_TOKEN = PRICE_TOKEN;
  process.env.ASSESSMENT_OWNER_TOKEN = OWNER_TOKEN;
  delete process.env.DESK_OPTIONS_DATA;
  delete process.env.DESK_LIVE_PRICES;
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

  // A live record that names its contracts; both boxes unpriced in the record itself.
  const rec = JSON.parse(JSON.stringify(zzzt));
  delete rec.author;
  rec.ticker = "OPTX";
  rec.price = { value: 18, asOf: new Date().toISOString(), delayed: true };
  rec.assessment.optionsUnder1yr = { ...rec.assessment.optionsUnder1yr, priced: false, quoteAsOf: null, contract: UNDER, iv: { ivPercentile: null, goodNewsCatalyst: true, evPositive: true } };
  rec.assessment.optionsOver1yr = { priced: false, contract: OVER };
  const w = await call("POST", "/api/assessments", { token: OWNER_TOKEN, body: { record: rec, reason: "options test" } });
  assert.equal(w.status, 201);
});

after(async () => {
  for (const k of ENV) {
    if (saved[k] === undefined) delete process.env[k];
    else process.env[k] = saved[k];
  }
  await new Promise((r) => server.close(r));
});

test("push needs the price token and a valid shape", async () => {
  const body = { source: "yfinance", rows: chainFor("OPTX", today) };
  assert.equal((await call("POST", "/api/desk/options", { body })).status, 401, "a login is not the token");
  assert.equal((await call("POST", "/api/desk/options", { token: "nope", body })).status, 401);
  const bad = await call("POST", "/api/desk/options", { token: PRICE_TOKEN, body: { source: "made-up", rows: [{ ticker: "x" }] } });
  assert.equal(bad.status, 400);
  assert.ok((await bad.json()).fields.length >= 2);
});

test("a push stores the chain and adds that day's 30-day ATM IV point", async () => {
  const r = await call("POST", "/api/desk/options", { token: PRICE_TOKEN, body: { source: "yfinance", rows: chainFor("OPTX", today) } });
  assert.equal(r.status, 201);
  const j = await r.json();
  assert.equal(j.iv.length, 1);
  assert.ok(j.iv[0].iv30 > 0.4 && j.iv[0].iv30 < 0.5);
});

test("chains are pruned to the newest sessions; the IV series is kept", async () => {
  const n = OPT.chainRetentionSessions + 2;
  for (let i = n; i >= 1; i -= 1) {
    const r = await call("POST", "/api/desk/options", { token: PRICE_TOKEN, body: { source: "yfinance", rows: chainFor("PRUNE", shift(today, -i)) } });
    assert.equal(r.status, 201);
  }
  const { dbAll } = require("../db/schema");
  const dates = await dbAll(`SELECT DISTINCT date FROM options_quotes WHERE ticker = 'PRUNE'`);
  const iv = await dbAll(`SELECT date FROM iv_series WHERE ticker = 'PRUNE'`);
  assert.equal(dates.length, OPT.chainRetentionSessions);
  assert.equal(iv.length, n);
});

test("dial off: the card ignores pushed quotes", async () => {
  const c = (await (await call("GET", "/api/card/OPTX")).json()).card;
  assert.ok(c.boxes.over1yr.flags.includes("grade set at quote"));
  assert.equal(c.boxes.over1yr.live, undefined);
  assert.equal(c.boxes.under1yr.ivSeries, undefined);
});

test("dial on: named contracts price the boxes; rent uses the spec arithmetic; OI is labelled prior session", async () => {
  process.env.DESK_OPTIONS_DATA = "1";
  try {
    const c = (await (await call("GET", "/api/card/OPTX")).json()).card;
    const o = c.boxes.over1yr;
    assert.equal(o.flags.includes("grade set at quote"), false);
    assert.equal(o.live.mid, 6);
    const years = (Date.parse(`${OVER.expiry}T00:00:00Z`) - Date.parse(`${today}T00:00:00Z`)) / 86400000 / 365.25;
    const rent = (6 - Math.max(0, 18 - OVER.strike)) / years;
    assert.ok(Math.abs(o.live.rentPerYear - Math.round(rent * 100) / 100) < 0.011);
    const u = c.boxes.under1yr;
    assert.equal(u.live.mid, 1);
    assert.equal(u.live.breakeven, UNDER.strike + 1);
    assert.equal(u.live.openInterest, 1200);
    assert.equal(u.live.openInterestLabel, OPT.openInterestLabel);
    assert.equal(u.ivSeries.percentile, null, "one day of history is not a percentile");
    assert.match(u.ivSeries.reason, /prior observations/);
    assert.equal(u.ivGate, "unknown");
  } finally {
    delete process.env.DESK_OPTIONS_DATA;
  }
});

test("dial on with enough IV history: the Desk percentile feeds the IV gate", async () => {
  const { dbExecute } = require("../db/schema");
  for (let i = 1; i <= OPT.ivSeries.minHistoryObs; i += 1) {
    await dbExecute(
      `INSERT OR REPLACE INTO iv_series (ticker, date, iv30, near_expiry, far_expiry, underlying, source, series_name, computed_at) VALUES ('OPTX', ?, ?, NULL, NULL, 18, 'yfinance', ?, ?)`,
      [shift(today, -i), 0.1, OPT.ivSeries.name, new Date().toISOString()]
    );
  }
  process.env.DESK_OPTIONS_DATA = "1";
  try {
    const c = (await (await call("GET", "/api/card/OPTX")).json()).card;
    assert.equal(c.boxes.under1yr.ivSeries.percentile, 100);
    // Above the gate with a good-news catalyst and EV > 0 in the record → clear.
    assert.equal(c.boxes.under1yr.ivGate, "clear");
  } finally {
    delete process.env.DESK_OPTIONS_DATA;
  }
});
