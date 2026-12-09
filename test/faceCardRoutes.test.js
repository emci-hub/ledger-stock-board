/**
 * Stock Desk chunk 1c — card routes behind the gate, record validation, FOUND card.
 */
const { test, before, after } = require("node:test");
const assert = require("node:assert/strict");
const crypto = require("node:crypto");

const { hashPassword } = require("../lib/siteGate");
const { validateRecord } = require("../lib/faceCard/record");
const nvda = require("./fixtures/nvda.json");

const PW = crypto.randomBytes(12).toString("hex");
const ENV = ["STOCKS_SESSION_SECRET", "STOCKS_GATE_PASSWORD_HASH", "STOCKS_OWNER_PASSWORD_HASH", "FACE_CARD_SHOW_FIXTURES"];
const saved = {};
let server;
let base;
let cookie;

before(async () => {
  for (const k of ENV) saved[k] = process.env[k];
  const os = require("node:os");
  const path = require("node:path");
  const fs = require("node:fs");
  process.env.TURSO_DATABASE_URL = `file:${path.join(fs.mkdtempSync(path.join(os.tmpdir(), "ledger-card-")), "t.db")}`;
  process.env.STOCKS_SESSION_SECRET = "c".repeat(48);
  process.env.STOCKS_GATE_PASSWORD_HASH = hashPassword(PW);
  process.env.STOCKS_OWNER_PASSWORD_HASH = "";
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

const get = (p, withCookie = true) =>
  fetch(base + p, { redirect: "manual", headers: { Accept: "application/json", ...(withCookie ? { Cookie: cookie } : {}) } });

test("card page and API sit behind the gate", async () => {
  assert.equal((await get("/api/card/NVDA", false)).status, 401);
  assert.equal((await get("/stock/NVDA", false)).status, 401);
  assert.equal((await get("/stock/NVDA")).status, 200);
});

test("no record → 404, fixtures stay hidden while the dial is off", async () => {
  delete process.env.FACE_CARD_SHOW_FIXTURES;
  const res = await get("/api/card/NVDA");
  assert.equal(res.status, 404);
});

test("a bad ticker is refused before any file read", async () => {
  assert.equal((await get("/api/card/..%2F..%2Fpackage")).status, 400);
});

test("dial on: NVDA sample card carries every §5 value", async () => {
  process.env.FACE_CARD_SHOW_FIXTURES = "1";
  const body = await (await get("/api/card/nvda")).json();
  assert.equal(body.ok, true);
  const c = body.card;
  const ex = nvda.expect;
  assert.equal(c.sample, true);
  assert.match(c.sampleNote, /SAMPLE/);
  assert.equal(c.total.letter, ex.totalLetter);
  assert.equal(c.total.pricePct, ex.pricePct);
  assert.equal(c.reversion.snapbackGapPct, ex.snapbackGapPct);
  assert.equal(c.header.nextGate.daysLeft, ex.daysToGate);
  assert.equal(c.boxes.over1yr.rows.breakeven.goodMax, ex.breakevenGoodMaxDollars);
  assert.equal(c.boxes.over1yr.rows.rentPerYear.greatMax, ex.rentGreatMaxDollars);
  assert.equal(c.boxes.over1yr.rows.rentPerYear.noGoAbove, ex.rentNoGoAboveDollars);
  assert.equal(c.boxes.over1yr.letter, ex.over1yrLetter);
  assert.match(c.chart.note, /judgment/);
  assert.equal(c.chart.anchor, nvda.assessment.anchor);
  assert.ok(c.chart.branches.every((b) => typeof b.low === "number" && typeof b.high === "number"));
  assert.equal(c.footer.delayedBadge, "Delayed 15 min");
  assert.equal(c.footer.expiry, `expires at the ${ex.nextGate} gate`);
  assert.equal(c.author, nvda.author);
});

test("dial on: TSLA in FOUND renders no grades and no bands", async () => {
  process.env.FACE_CARD_SHOW_FIXTURES = "1";
  const { card } = await (await get("/api/card/TSLA")).json();
  assert.equal(card.found, true);
  for (const k of ["total", "boxes", "modifiers", "pros", "cons", "reversion"]) assert.equal(card[k], undefined, k);
});

test("past FOUND, a record with no author or time is refused (no odds without a record)", () => {
  const broken = { ...nvda, author: undefined, assessedAt: undefined };
  const problems = validateRecord(broken);
  assert.ok(problems.some((p) => /author/.test(p)));
  assert.ok(problems.some((p) => /assessedAt/.test(p)));
  assert.ok(validateRecord({ ...nvda, author: "agent:x" }).length > 0);
  assert.deepEqual(validateRecord({ ...nvda, author: "agent:desk@method-v2.9" }), []);
});

test("cons must carry both a chance and a price dip", () => {
  const rec = JSON.parse(JSON.stringify(nvda));
  rec.display.cons[0].dip = undefined;
  assert.ok(validateRecord(rec).some((p) => /price dip/.test(p)));
});
