/**
 * Stock Desk Phase 4 — /desk and /api/desk-board behind the gate; re-sort log
 * stamps only on change; DESK_BOARD_RANK dial (default off) for the card header.
 */
const { test, before, after } = require("node:test");
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const os = require("node:os");
const path = require("node:path");
const fs = require("node:fs");

const { hashPassword } = require("../lib/siteGate");
const zzzt = require("./fixtures/zzzt.json");

const PW = crypto.randomBytes(10).toString("hex");
const OWNER_TOKEN = crypto.randomBytes(16).toString("hex");
const ENV = ["STOCKS_SESSION_SECRET", "STOCKS_GATE_PASSWORD_HASH", "ASSESSMENT_OWNER_TOKEN", "FACE_CARD_SHOW_FIXTURES", "DESK_BOARD_RANK", "TURSO_DATABASE_URL"];
const saved = {};
let server;
let base;
let cookie;

const get = (p, withCookie = true) =>
  fetch(base + p, { redirect: "manual", headers: { Accept: "application/json", ...(withCookie ? { Cookie: cookie } : {}) } });

before(async () => {
  for (const k of ENV) saved[k] = process.env[k];
  process.env.TURSO_DATABASE_URL = `file:${path.join(fs.mkdtempSync(path.join(os.tmpdir(), "ledger-board-")), "t.db")}`;
  process.env.STOCKS_SESSION_SECRET = "b".repeat(48);
  process.env.STOCKS_GATE_PASSWORD_HASH = hashPassword(PW);
  process.env.ASSESSMENT_OWNER_TOKEN = OWNER_TOKEN;
  delete process.env.FACE_CARD_SHOW_FIXTURES;
  delete process.env.DESK_BOARD_RANK;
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
});

after(async () => {
  for (const k of ENV) {
    if (saved[k] === undefined) delete process.env[k];
    else process.env[k] = saved[k];
  }
  await new Promise((r) => server.close(r));
});

test("board page and API need the site login", async () => {
  assert.notEqual((await get("/api/desk-board", false)).status, 200);
  assert.notEqual((await get("/desk", false)).status, 200);
  assert.equal((await get("/desk")).status, 200);
});

test("empty store: an empty board, not an error", async () => {
  const res = await get("/api/desk-board");
  assert.equal(res.status, 200);
  const { board } = await res.json();
  assert.equal(board.hot.length, 0);
  assert.equal(board.drivers.length, 4);
  assert.ok(board.sortRule);
});

test("fixtures dial: samples rank, and a re-sort is stamped once", async () => {
  process.env.FACE_CARD_SHOW_FIXTURES = "1";
  try {
    const first = (await (await get("/api/desk-board")).json()).board;
    const tickers = first.hot.map((c) => c.ticker);
    assert.equal(tickers.indexOf("NVDA"), 0);
    assert.ok(tickers.indexOf("TSLA") > 0);
    assert.ok(first.hot.every((c) => c.sample));
    assert.ok(first.lastResort.at);
    const second = (await (await get("/api/desk-board")).json()).board;
    assert.equal(second.lastResort.at, first.lastResort.at, "no change → no new stamp");
  } finally {
    delete process.env.FACE_CARD_SHOW_FIXTURES;
  }
});

test("DESK_BOARD_RANK dial: off reads the record's rank, on reads the board", async () => {
  const rec = JSON.parse(JSON.stringify(zzzt));
  delete rec.author;
  rec.boardRank = 9;
  const w = await fetch(`${base}/api/assessments`, {
    method: "POST",
    headers: { Authorization: `Bearer ${OWNER_TOKEN}`, "Content-Type": "application/json" },
    body: JSON.stringify({ record: rec, reason: "board rank test" }),
  });
  assert.equal(w.status, 201);
  const off = (await (await get(`/api/card/${rec.ticker}`)).json()).card;
  assert.equal(off.header.boardRank, 9);
  await get("/api/desk-board"); // re-sort with the live record on the board
  process.env.DESK_BOARD_RANK = "1";
  try {
    const on = (await (await get(`/api/card/${rec.ticker}`)).json()).card;
    assert.equal(on.header.boardRank, 1);
    assert.equal(on.header.boardRankSource, "board");
  } finally {
    delete process.env.DESK_BOARD_RANK;
  }
});
