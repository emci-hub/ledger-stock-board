/** Today board: page needs the site login; the page and its CSS keep the Phase 3 rules (no HTML injection, 44px targets, reduced motion, no up/down odds). */
const { test, before, after } = require("node:test");
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

process.env.TURSO_DATABASE_URL = `file:${path.join(os.tmpdir(), `today-${process.pid}-${Date.now()}.db`)}`;
process.env.TURSO_AUTH_TOKEN = "";
const { hashPassword } = require("../lib/siteGate");

const root = path.join(__dirname, "..", "public");
const read = (f) => fs.readFileSync(path.join(root, f), "utf8");
let server;
let base;

before(async () => {
  process.env.STOCKS_SESSION_SECRET = "s".repeat(48);
  process.env.STOCKS_GATE_PASSWORD_HASH = hashPassword(crypto.randomBytes(8).toString("hex"));
  const { app } = require("../server");
  await new Promise((r) => { server = app.listen(0, "127.0.0.1", r); });
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server && server.close());

test("the Today page needs the site login", async () => {
  assert.notEqual((await fetch(base + "/today", { redirect: "manual" })).status, 200);
});

test("data is never written as HTML, and no up/down odds or combined feel score appear", () => {
  const js = read("today.js");
  assert.doesNotMatch(js, /innerHTML|insertAdjacentHTML|document\.write/);
  assert.doesNotMatch(js, /(^|[^a-z])p_up|up odds|down odds|feel score|spillover/i);
  assert.match(js, /Direction: /);
});

test("tap targets are 44px, motion respects the preference, and the weather is labelled context", () => {
  const css = read("today.css");
  assert.match(css, /min-height:44px/);
  assert.match(css, /prefers-reduced-motion:reduce/);
  assert.match(css, /prefers-reduced-motion:no-preference/);
  assert.match(read("today.js"), /not a forecast/);
  assert.match(read("today.html"), /viewport-fit=cover/);
  assert.match(read("today.html"), /Direction is 50\/50/);
});

test("the nav links to Today", () => {
  assert.match(read("site-nav.js"), /addLink\("\/today", "Today"\)/);
});
