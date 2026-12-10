/**
 * Every stock we watch on /signals (lib/signalTickers.js, dial CROWD_SIGNAL_TICKERS).
 * Pure joins of what the PC pushed + stored paper outcomes; server test on a throwaway local SQLite file.
 */
const { test, before, after } = require("node:test");
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const DB_FILE = path.join(os.tmpdir(), `signal-tickers-${process.pid}-${Date.now()}.db`);
process.env.TURSO_DATABASE_URL = `file:${DB_FILE}`;
process.env.TURSO_AUTH_TOKEN = "";

const { hashPassword } = require("../lib/siteGate");
const crowd = require("../services/crowdSignals");
const st = require("../lib/signalTickers");
const example = require("../data/crowd-signal-example.json");

const OWNER_PW = crypto.randomBytes(12).toString("hex");
const TOKEN = crypto.randomBytes(16).toString("hex");
let server;
let base;

function real(doc) {
  const d = structuredClone(doc);
  delete d.synthetic;
  delete d.note;
  return d;
}

const reading = (setup, extra = {}) => ({ setup, fired: false, trial: false, value: null, trigger: null, unit: null,
  better: "higher", off: null, ...extra });

function runWithChecked() {
  const d = real(example.open_run);
  d.health = { ...d.health, data_problems: { TSM: ["no option quotes for 2024-03-26 (last None)"] },
    checked: {
      SPY: { status: "signal", picked: { call: "PUT", strategy: "cp_volume_breakout", specialist: "expiry_30_45", id: "x" },
        setups: [reading("cp_volume_breakout", { fired: true }), reading("cp_iv_spread", { value: 0.9, trigger: 2 })] },
      NVDA: { status: "sat_out", setups: [reading("cp_iv_spread", { value: 0.92, trigger: 2 }),
        reading("cp_capitulation", { off: "not in an uptrend (below its 200-day average)" })] },
      TSM: { status: "data_problem", problems: ["no option quotes"], setups: [] },
    } };
  return d;
}

const STATS = {
  until: "2025-12-01", min_cases: 10,
  rows: [{ ticker: "NVDA", strategy: "cp_iv_spread", bucket: "dte_30_45", cases: 28, closed: 20, doubled_pct: 15,
    win_pct: 40, avg_return_pct: 1.93, first: "2019-05-01", last: "2025-10-01", trial: false },
  { ticker: "NVDA", strategy: "cp_near_52w_low", bucket: "dte_30_45", cases: 4, closed: 3, doubled_pct: 0,
    win_pct: 33.3, avg_return_pct: -20, first: "2022-06-13", last: "2025-01-01", trial: true }],
  totals: { NVDA: { cases: 28, closed: 20, doubled_pct: 15, win_pct: 40, avg_return_pct: 1.93 } },
};

test("dial: off unless config enabled or env CROWD_SIGNAL_TICKERS", () => {
  assert.equal(st.CFG.enabled, false);
  assert.equal(st.tickersOn({}), false);
  assert.equal(st.tickersOn({ CROWD_SIGNAL_TICKERS: "1" }), true);
});

test("board: every checked stock gets a status; a sat-out stock is never shown as a pick", () => {
  const d = runWithChecked();
  const run = { asOf: d.as_of, origin: "paper", health: d.health };
  const b = st.board({ run, tickets: d.tickets, scoreboard: { ticker_stats: STATS } });
  const by = Object.fromEntries(b.rows.map((r) => [r.ticker, r]));
  assert.deepEqual(Object.keys(by).sort(), ["NVDA", "SPY", "TSM"]);
  assert.equal(by.NVDA.status, "sat_out");
  assert.equal(by.NVDA.picked, null);
  assert.equal(by.NVDA.past.avgReturnPct, 1.93);                      // pushed number, shown as is
  assert.equal(by.SPY.status, "signal");
  assert.equal(by.SPY.picked.call, "PUT");
  assert.equal(by.TSM.status, "data_problem");
  assert.equal(by.TSM.past, null);                                    // no stats: null, never a default
  assert.deepEqual(b.counts, { data_problem: 1, sat_out: 1, signal: 1 });
});

test("board: an old run without checked says unknown, never sat out", () => {
  const d = real(example.open_run);
  const b = st.board({ run: { asOf: d.as_of, health: d.health }, tickets: d.tickets, scoreboard: { ticker_stats: STATS } });
  const by = Object.fromEntries(b.rows.map((r) => [r.ticker, r]));
  assert.equal(by.NVDA.status, "unknown");
  assert.equal(by.SPY.status, "signal");
  assert.equal(b.hasChecked, false);
});

test("detail: readings beside backtest rows, trial flagged, thin rows marked, paper counted from outcomes", () => {
  const d = runWithChecked();
  const run = { asOf: d.as_of, origin: "paper", health: d.health };
  const closed = { ...d.tickets[3], ticker: "NVDA", strategy: "cp_iv_spread", id: "n1", signal_date: "2024-03-01",
    status: "closed", outcome: { result: "target", return_pct: 100 } };
  const x = st.detail("nvda", { run, tickets: [...d.tickets, closed], scoreboard: { ticker_stats: STATS } });
  assert.equal(x.ticker, "NVDA");
  assert.equal(x.status, "sat_out");
  const iv = x.setups.find((s) => s.setup === "cp_iv_spread");
  assert.equal(iv.reading.value, 0.92);
  assert.equal(iv.backtest[0].enough, true);
  assert.deepEqual([iv.paper.picks, iv.paper.closed, iv.paper.doubled, iv.paper.avgReturnPct], [1, 1, 1, 100]);
  const low = x.setups.find((s) => s.setup === "cp_near_52w_low");
  assert.equal(low.trial, true);
  assert.equal(low.backtest[0].enough, false);
  assert.equal(x.latestPick.id, "n1");
  assert.equal(st.detail("ZZZZ", { run, tickets: [], scoreboard: { ticker_stats: STATS } }).known, false);
});

test("validation: health.checked and ticker_stats shapes", () => {
  assert.doesNotThrow(() => crowd.validateRun(runWithChecked()));
  const bad = runWithChecked();
  bad.health.checked.NVDA.status = "maybe";
  bad.health.checked.SPY.setups = [{ setup: "x", value: "1.2" }];
  assert.throws(() => crowd.validateRun(bad), (e) => e.errors.some((m) => m.includes("NVDA.status"))
    && e.errors.some((m) => m.includes("SPY.setups")));
  const sb = { schema: crowd.SCOREBOARD_SCHEMA, paper_only: true, specialists: [], ticker_stats: STATS };
  assert.doesNotThrow(() => crowd.validateScoreboard(sb));
  assert.throws(() => crowd.validateScoreboard({ ...sb, ticker_stats: { rows: [{ ticker: "NVDA" }], totals: {} } }),
    /ticker_stats rows/);
});

test("sample inputs: made-up rows are tagged sample", () => {
  const x = st.sampleInputs({ asOf: "2026-12-08", health: { data_problems: { AMD: ["x"] } } },
    [{ ticker: "NVDA", signal_date: "2026-12-08", call: "CALL", strategy: "cp_iv_spread", judge: { picked: true } }], null);
  assert.equal(x.scoreboard.sample, true);
  assert.equal(x.run.health.checked.NVDA.status, "signal");
  assert.equal(x.run.health.checked.AMD.status, "data_problem");
  assert.ok(Object.values(x.run.health.checked).some((c) => c.status === "sat_out"));
});

before(async () => {
  process.env.STOCKS_SESSION_SECRET = "s".repeat(48);
  process.env.STOCKS_GATE_PASSWORD_HASH = hashPassword(crypto.randomBytes(8).toString("hex"));
  process.env.STOCKS_OWNER_PASSWORD_HASH = hashPassword(OWNER_PW);
  process.env.CROWD_SIGNAL_SYNC_TOKEN = TOKEN;
  const { app } = require("../server");
  await new Promise((resolve) => { server = app.listen(0, "127.0.0.1", resolve); });
  base = `http://127.0.0.1:${server.address().port}`;
});

after(async () => {
  await new Promise((resolve) => server.close(resolve));
  fs.rmSync(DB_FILE, { force: true });
  delete process.env.CROWD_SIGNAL_TICKERS;
});

test("server: list + detail behind the dial; /api/signals stays lean", async () => {
  const res = await fetch(base + "/login", { method: "POST", redirect: "manual",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ password: OWNER_PW, next: "/signals" }).toString() });
  const cookie = (res.headers.get("set-cookie") || "").split(";")[0];
  const get = (p) => fetch(base + p, { headers: { Cookie: cookie, Accept: "application/json" } });
  const sync = await fetch(base + "/api/signals/sync", { method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${TOKEN}` }, body: JSON.stringify(runWithChecked()) });
  assert.equal(sync.status, 201);
  delete process.env.CROWD_SIGNAL_TICKERS;
  assert.equal((await get("/api/signals/tickers")).status, 404);
  process.env.CROWD_SIGNAL_TICKERS = "1";
  const list = await (await get("/api/signals/tickers")).json();
  assert.equal(list.sample, false);
  assert.equal(list.rows.find((r) => r.ticker === "NVDA").status, "sat_out");
  const one = await get("/api/signals/tickers/NVDA");
  assert.equal(one.status, 200);
  assert.equal((await one.json()).setups.find((s) => s.setup === "cp_iv_spread").reading.value, 0.92);
  assert.equal((await get("/api/signals/tickers/QQQQ")).status, 404);
  assert.equal((await get("/api/signals/tickers/%3Cx%3E")).status, 400);
  const main = await (await get("/api/signals")).json();
  assert.equal(main.run.health.checked, undefined);
});
