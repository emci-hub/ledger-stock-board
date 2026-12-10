/**
 * Crowd Signal sync + results ledger. Runs server.js on a random port against a
 * throwaway local SQLite file (never Turso). The example document is SYNTHETIC.
 */
const { test, before, after } = require("node:test");
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const DB_FILE = path.join(os.tmpdir(), `crowd-signals-${process.pid}-${Date.now()}.db`);
process.env.TURSO_DATABASE_URL = `file:${DB_FILE}`;
process.env.TURSO_AUTH_TOKEN = "";

const { hashPassword } = require("../lib/siteGate");
const crowd = require("../services/crowdSignals");
const example = require("../data/crowd-signal-example.json");

const OWNER_PW = crypto.randomBytes(12).toString("hex");
const FAMILY_PW = crypto.randomBytes(12).toString("hex");
const TOKEN = crypto.randomBytes(16).toString("hex");
let server;
let base;

/** The example is marked synthetic so it can never be pushed for real; tests unmark a copy. */
function real(doc) {
  const d = structuredClone(doc);
  delete d.synthetic;
  delete d.note;
  return d;
}

async function login(pw) {
  const res = await fetch(base + "/login", {
    method: "POST", redirect: "manual",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ password: pw, next: "/signals" }).toString(),
  });
  return (res.headers.get("set-cookie") || "").split(";")[0];
}

function push(doc, token = TOKEN) {
  return fetch(base + "/api/signals/sync", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: JSON.stringify(doc),
  });
}

before(async () => {
  process.env.STOCKS_SESSION_SECRET = "s".repeat(48);
  process.env.STOCKS_GATE_PASSWORD_HASH = hashPassword(FAMILY_PW);
  process.env.STOCKS_OWNER_PASSWORD_HASH = hashPassword(OWNER_PW);
  process.env.CROWD_SIGNAL_SYNC_TOKEN = TOKEN;
  const { app } = require("../server");
  await new Promise((resolve) => { server = app.listen(0, "127.0.0.1", resolve); });
  base = `http://127.0.0.1:${server.address().port}`;
});

after(async () => {
  await new Promise((resolve) => server.close(resolve));
  fs.rmSync(DB_FILE, { force: true });
});

test("validation: synthetic docs, missing paper_only and non-open new tickets are refused", () => {
  assert.throws(() => crowd.validateRun(example.run), /synthetic/);
  const d = real(example.open_run);
  d.paper_only = false;
  d.tickets[0].status = "closed";
  d.tickets[1].call = "BUY";
  try {
    crowd.validateRun(d);
    assert.fail("should throw");
  } catch (err) {
    assert.ok(err instanceof crowd.CrowdSignalError);
    assert.ok(err.errors.includes("paper_only must be true"));
    assert.ok(err.errors.some((e) => e.includes("tickets[0].status")));
    assert.ok(err.errors.some((e) => e.includes("tickets[1].call")));
  }
});

test("validation: optional chart.closes must be dated numeric rows", () => {
  const ok = real(example.open_run);
  ok.tickets[0].chart = { closes: [{ date: "2026-12-08", close: 182.4 }] };
  assert.doesNotThrow(() => crowd.validateRun(ok));
  const bad = real(example.open_run);
  bad.tickets[0].chart = { closes: [{ date: "Dec 8", close: "182" }] };
  assert.throws(() => crowd.validateRun(bad), (err) => err.errors.some((e) => e.includes("tickets[0].chart.closes")));
});

test("scoreboard: validated, stored append-only, newest shown in the summary", async () => {
  assert.throws(() => crowd.validateScoreboard({ schema: crowd.SCOREBOARD_SCHEMA, specialists: [] }), /paper_only/);
  const db = new Map();
  const rows = [];
  const exec = async (sql, args = []) => {
    if (/^INSERT INTO crowd_signal_scoreboards/.test(sql.trim())) {
      rows.push({ id: rows.length + 1, body_json: args[2], received_at: args[3] });
      return { lastInsertRowid: rows.length, rowsAffected: 1 };
    }
    if (/FROM crowd_signal_scoreboards/.test(sql)) return { rows: rows.slice().reverse().slice(0, 1) };
    return { rows: [], rowsAffected: 0 };
  };
  void db;
  const doc = (id) => ({ schema: crowd.SCOREBOARD_SCHEMA, paper_only: true, settings_id: id, min_trades: 50,
    specialists: [{ name: "expiry_30_45", job: "x", tickers: ["NVDA"], strategies: [], test: { n: 64, expectancy_pct: 18.6 } }] });
  await crowd.saveScoreboard(doc("a"), { exec });
  const out = await crowd.saveScoreboard(doc("b"), { exec });
  assert.equal(out.kind, "scoreboard");
  assert.equal(rows.length, 2);
  assert.equal((await crowd.latestScoreboard({ exec })).settings_id, "b");
});

test("a failed daily run (no tickets, health.run_failed) is accepted", () => {
  const out = crowd.validateRun({ schema: "crowd-signal-run/1", as_of: "2026-12-09", paper_only: true, origin: "paper",
    tickets: [], updates: [], health: { ok: false, run_failed: { step: "signals", reason: "exit 1", log: "logs/daily_2026-12-09.log" } } });
  assert.equal(out.tickets.length, 0);
});

test("sync: closed without a token env, 401 with a wrong token, 201 with the right one", async () => {
  process.env.CROWD_SIGNAL_SYNC_TOKEN = "";
  assert.equal((await push(real(example.open_run))).status, 503);
  process.env.CROWD_SIGNAL_SYNC_TOKEN = TOKEN;
  assert.equal((await push(real(example.open_run), "nope")).status, 401);
  assert.equal((await push(real(example.open_run), null)).status, 401);
  const bad = await push({ schema: "x" });
  assert.equal(bad.status, 400);
  assert.ok(Array.isArray((await bad.json()).fields));
  const ok = await push(real(example.open_run));
  assert.equal(ok.status, 201);
  const body = await ok.json();
  assert.equal(body.inserted, example.open_run.tickets.length);
  const board = await push({ schema: crowd.SCOREBOARD_SCHEMA, paper_only: true, settings_id: "t1", min_trades: 50,
    specialists: [{ name: "expiry_30_45", job: "j", tickers: ["SPY"], strategies: [], test: { n: 64 } }] });
  assert.equal(board.status, 201);
  assert.equal((await board.json()).kind, "scoreboard");
  assert.equal((await push({ schema: crowd.SCOREBOARD_SCHEMA, specialists: [] }, "nope")).status, 401);
});

test("append-only: a re-sent ticket is ignored, closes apply once, notes only after close", async () => {
  const again = real(example.open_run);
  again.tickets[0].call = again.tickets[0].call === "CALL" ? "PUT" : "CALL";   // a rewrite attempt
  const r1 = await (await push(again)).json();
  assert.equal(r1.inserted, 0);
  assert.equal(r1.duplicates, again.tickets.length);

  const firstId = example.open_run.tickets[0].id;
  const early = real(example.open_run);
  early.tickets = [];
  early.updates = [{ id: firstId, status: "reviewed", note: "too early" }];
  assert.equal((await (await push(early)).json()).reviewed, 0);                // not closed yet: ignored

  const closing = await (await push(real(example.run))).json();
  assert.equal(closing.closed, example.run.updates.length);
  assert.equal((await (await push(real(example.run))).json()).closed, 0);      // closes never re-apply

  early.updates = [{ id: firstId, status: "reviewed", note: "spread was wide" }];
  assert.equal((await (await push(early)).json()).reviewed, 1);

  const tickets = await crowd.listTickets();
  const first = tickets.find((t) => t.id === firstId);
  assert.equal(first.call, example.open_run.tickets[0].call);                 // first write kept
  assert.equal(first.status, "reviewed");
  assert.equal(first.note, "spread was wide");
  assert.ok(first.outcome && first.outcome.result);
});

test("reads are owner-only through the site gate", async () => {
  assert.equal((await fetch(base + "/api/signals")).status, 401);
  const family = await login(FAMILY_PW);
  assert.equal((await fetch(base + "/api/signals", { headers: { Cookie: family } })).status, 403);
  const owner = await login(OWNER_PW);
  const res = await fetch(base + "/api/signals", { headers: { Cookie: owner } });
  assert.equal(res.status, 200);
  const body = await res.json();
  assert.equal(body.paperOnly, true);
  assert.equal(body.run.asOf, example.run.as_of);
  assert.ok(body.tickets.length >= example.open_run.tickets.length);
  const sum = await (await fetch(base + "/api/signals/summary", { headers: { Cookie: owner } })).json();
  const paper = sum.groups.paper;
  assert.ok(paper, "paper group present");
  assert.equal(paper.trades + paper.shadow.trades + paper.open + paper.noTrade >= 1, true);
  assert.equal(sum.scoreboard.settings_id, "t1");                       // newest pushed scoreboard
  process.env.CROWD_SIGNAL_SHOW_SAMPLES = "1";
  const prev = await (await fetch(base + "/api/signals/summary?sample=1", { headers: { Cookie: owner } })).json();
  delete process.env.CROWD_SIGNAL_SHOW_SAMPLES;
  assert.equal(prev.sample, true);
  assert.equal(prev.scoreboard.settings_id, "t1");                      // real scoreboard shows beside samples
  const page = await fetch(base + "/signals", { headers: { Cookie: owner, Accept: "text/html" } });
  assert.equal(page.status, 200);
});

test("track record keeps paper and backtest apart and counts shadows separately", () => {
  const t = (origin, picked, ret, result = "timeout") => ({
    origin, call: "CALL", status: "closed", specialist: "expiry_30_45", judge: { picked },
    outcome: { return_pct: ret, result },
  });
  const g = crowd.trackRecord([t("paper", true, 120, "target"), t("paper", true, -50, "stop"),
    t("paper", false, 30), t("backtest", true, 10), { origin: "paper", call: "NO TRADE" }]);
  assert.equal(g.paper.trades, 2);
  assert.equal(g.paper.wins, 1);
  assert.equal(g.paper.doubled, 1);
  assert.equal(g.paper.avgReturnPct, 35);
  assert.equal(g.paper.worstReturnPct, -50);
  assert.equal(g.paper.shadow.trades, 1);
  assert.equal(g.paper.noTrade, 1);
  assert.equal(g.backtest.trades, 1);
});

test("risk tiers count every tiered bet, picked or shadow, per specialist", () => {
  const t = (picked, ret, tier, result = "timeout") => ({
    origin: "paper", call: "CALL", status: "closed", specialist: "expiry_30_45", judge: { picked }, risk_tier: tier,
    outcome: { return_pct: ret, result },
  });
  const g = crowd.trackRecord([t(true, 100, "High", "target"), t(false, -40, "High"), t(false, 20, "Low"), t(true, 5, null)]);
  const high = g.paper.byTier.expiry_30_45.High;
  assert.deepEqual(high, { trades: 2, wins: 1, doubled: 1, avgReturnPct: 30 });
  assert.equal(g.paper.byTier.expiry_30_45.Low.trades, 1);
  assert.equal(g.paper.trades, 2);                                       // headline record unchanged
  const y = crowd.trackRecord([{ ...t(false, -40, "High"), yolo: true }, { ...t(false, 10, null), yolo: true }]);
  assert.equal(y.paper.byTier.expiry_30_45.YOLO.trades, 2);              // YOLO counts every bet beside its tier
  assert.equal(y.paper.byTier.expiry_30_45.High.trades, 1);
});

test("honesty check bins stated chances against what happened", () => {
  const t = (said, ret, result) => ({ origin: "paper", call: "CALL", status: "closed",
    odds: { double: said, breakeven: 50 }, outcome: { return_pct: ret, result } });
  const c = crowd.calibration([t(31, 120, "target"), t(35, -60, "stop"), t(38, 10, "timeout"), t(95, 150, "target"),
    { origin: "paper", call: "NO TRADE" }, { ...t(30, 0, "x"), status: "open" }]);
  const dbl = c.paper.double;
  assert.deepEqual(dbl.map((r) => r.bin), ["30-40", "90-100"]);
  assert.equal(dbl[0].n, 3);
  assert.equal(dbl[0].actual, 33.3);
  assert.equal(c.paper.breakeven[0].actual, 75);
});

/* ---- preview samples (dial CROWD_SIGNAL_SHOW_SAMPLES, default off) ---- */
const samples = require("../services/crowdSignalSamples");
const sampleFile = require("../data/crowd-signal-samples.json");

test("samples: dial off by default; on shows samples only when no real run, or with ?sample=1", () => {
  assert.equal(samples.samplesOn({}), false);
  assert.equal(samples.wantSamples({}, false, {}), false);
  const on = { CROWD_SIGNAL_SHOW_SAMPLES: "1" };
  assert.equal(samples.wantSamples({}, false, on), true);
  assert.equal(samples.wantSamples({}, true, on), false);
  assert.equal(samples.wantSamples({ sample: "1" }, true, on), true);
});

test("samples: every ticket is marked sample and follows the ticket format; the sync refuses them", () => {
  for (const look of ["normal", "paused"]) {
    const d = samples.sampleData(look);
    assert.equal(d.look, look);
    assert.ok(d.tickets.length > 0);
    for (const t of d.tickets) {
      assert.equal(t.sample, true);
      assert.equal(t.paper_only, true);
      for (const k of ["id", "ticker", "signal_date", "call", "specialist", "odds", "judge"]) assert.ok(k in t, `${k} on ${t.id}`);
      if (t.call !== "NO TRADE") assert.ok(t.contract, `contract on ${t.id}`);
    }
  }
  const paused = samples.sampleData("paused");
  assert.equal(paused.run.health.pause.paused, true);
  assert.equal(paused.tickets.filter((t) => t.signal_date === paused.run.asOf && t.judge.picked).length, 0);
  const doc = { schema: crowd.RUN_SCHEMA, as_of: sampleFile.looks.normal.run.asOf, paper_only: true,
    tickets: sampleFile.looks.normal.today.map((t) => ({ ...t, status: "open" })) };
  assert.throws(() => crowd.validateRun(doc), /sample tickets/);
});

test("samples over HTTP: dial off = real data; on + ?sample=1 = samples with the flag; family still 403", async () => {
  const owner = await login(OWNER_PW);
  delete process.env.CROWD_SIGNAL_SHOW_SAMPLES;
  let body = await (await fetch(base + "/api/signals?sample=1", { headers: { Cookie: owner } })).json();
  assert.equal(body.sample, false);
  process.env.CROWD_SIGNAL_SHOW_SAMPLES = "1";
  try {
    body = await (await fetch(base + "/api/signals", { headers: { Cookie: owner } })).json();
    assert.equal(body.sample, false);                          // real runs exist in this test DB
    assert.equal(body.samplesAvailable, true);
    body = await (await fetch(base + "/api/signals?sample=1&look=paused", { headers: { Cookie: owner } })).json();
    assert.equal(body.sample, true);
    assert.equal(body.look, "paused");
    assert.ok(body.tickets.every((t) => t.sample === true));
    const sum = await (await fetch(base + "/api/signals/summary?sample=1", { headers: { Cookie: owner } })).json();
    assert.equal(sum.sample, true);
    assert.ok(sum.groups.backtest && sum.groups.backtest.trades > 0);
    const family = await login(FAMILY_PW);
    assert.equal((await fetch(base + "/api/signals?sample=1", { headers: { Cookie: family } })).status, 403);
  } finally {
    delete process.env.CROWD_SIGNAL_SHOW_SAMPLES;
  }
});

test("/api/session tells the nav who is signed in, and needs a login", async () => {
  assert.equal((await fetch(base + "/api/session")).status, 401);
  const owner = await login(OWNER_PW);
  assert.equal((await (await fetch(base + "/api/session", { headers: { Cookie: owner } })).json()).role, "owner");
  const family = await login(FAMILY_PW);
  assert.equal((await (await fetch(base + "/api/session", { headers: { Cookie: family } })).json()).role, "family");
});

test("samples: the sample scoreboard carries risk tiers with YOLO, and only shows in sample mode", async () => {
  const sb = samples.sampleScoreboard();
  assert.equal(sb.sample, true);
  for (const sp of sb.specialists) {
    const tiers = sp.risk_tiers.map((r) => r.tier);
    assert.ok(tiers.includes("YOLO"));
    for (const r of sp.risk_tiers) for (const k of ["n", "expectancy_pct", "worst_losing_streak", "max_drawdown_pct", "lose_all_pct", "verdict"]) assert.ok(k in r);
  }
  const owner = await login(OWNER_PW);
  let sum = await (await fetch(base + "/api/signals/summary", { headers: { Cookie: owner } })).json();
  assert.ok(!sum.scoreboard || !sum.scoreboard.sample);                       // dial off: never the sample board
  process.env.CROWD_SIGNAL_SHOW_SAMPLES = "1";
  try {
    sum = await (await fetch(base + "/api/signals/summary?sample=1", { headers: { Cookie: owner } })).json();
    assert.ok(sum.scoreboard);
    assert.ok(sum.groups.paper.byTier.expiry_30_45.YOLO.trades > 0);             // live YOLO counted beside each tier
  } finally {
    delete process.env.CROWD_SIGNAL_SHOW_SAMPLES;
  }
});
