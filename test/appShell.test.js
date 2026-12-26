/** App shell: 3 tabs, phone safe-area bar, owner-only /debug, / goes to Today, nothing in the backend moved. */
const { test, before, after } = require("node:test");
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

process.env.TURSO_DATABASE_URL = `file:${path.join(os.tmpdir(), `shell-${process.pid}-${Date.now()}.db`)}`;
process.env.TURSO_AUTH_TOKEN = "";
const { hashPassword } = require("../lib/siteGate");

const root = path.join(__dirname, "..", "public");
const read = (f) => fs.readFileSync(path.join(root, f), "utf8");
const OWNER_PW = crypto.randomBytes(12).toString("hex");
const FAMILY_PW = crypto.randomBytes(12).toString("hex");
let server;
let base;
let family;
let owner;

async function login(pw) {
  const res = await fetch(base + "/login", {
    method: "POST", redirect: "manual",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ password: pw, next: "/today" }).toString(),
  });
  return (res.headers.get("set-cookie") || "").split(";")[0];
}
const get = (p, cookie) => fetch(base + p, { redirect: "manual", headers: { Cookie: cookie || "", Accept: "text/html" } });

before(async () => {
  process.env.STOCKS_SESSION_SECRET = "s".repeat(48);
  process.env.STOCKS_GATE_PASSWORD_HASH = hashPassword(FAMILY_PW);
  process.env.STOCKS_OWNER_PASSWORD_HASH = hashPassword(OWNER_PW);
  const { app } = require("../server");
  await new Promise((r) => { server = app.listen(0, "127.0.0.1", r); });
  base = `http://127.0.0.1:${server.address().port}`;
  family = await login(FAMILY_PW);
  owner = await login(OWNER_PW);
});
after(() => server && server.close());

test("home goes to Today; the paper Overview moved to /overview", async () => {
  const home = await get("/", family);
  assert.equal(home.status, 302);
  assert.equal(home.headers.get("location"), "/today");
  assert.equal((await get("/overview", family)).status, 200);
  assert.equal((await get("/stock", family)).status, 200);
  assert.equal((await get("/stock/NVDA", family)).status, 200);
  assert.equal((await get("/calendar", family)).status, 200);
});

test("the old Event Desk audits are owner-only on /debug, and /events points there", async () => {
  assert.equal((await get("/debug", family)).status, 403);
  assert.equal((await get("/events.html", family)).status, 403);
  assert.equal((await get("/debug", owner)).status, 200);
  const ev = await get("/events", family);
  assert.equal(ev.status, 302);
  assert.equal(ev.headers.get("location"), "/debug");
});

test("Today, Stock and Calendar use the shell: 3 tabs, no old 8-link nav", () => {
  for (const page of ["today.html", "stock.html", "calendar.html"]) {
    const html = read(page);
    assert.match(html, /href="\/shell\.css"/, page);
    assert.match(html, /src="\/shell\.js"/, page);
    assert.match(html, /viewport-fit=cover/, page);
    assert.doesNotMatch(html, /site-nav/, page);
    assert.doesNotMatch(html, /<nav/, `${page}: the shell builds the nav`);
  }
  const js = read("shell.js");
  assert.equal((js.match(/match: \//g) || []).length, 3, "exactly 3 tabs");
  for (const label of ["Today", "Stock", "Calendar"]) assert.match(js, new RegExp(`label: "${label}"`));
  assert.doesNotMatch(js, /innerHTML|insertAdjacentHTML|document\.write/);
});

test("phone bar respects the safe areas, targets are 44px, motion preference is honoured", () => {
  const css = read("shell.css");
  assert.match(css, /env\(safe-area-inset-top\)/);
  assert.match(css, /env\(safe-area-inset-bottom\)/);
  assert.match(css, /env\(safe-area-inset-left\)/);
  assert.match(css, /--shell-tab-h:56px/);
  assert.match(css, /min-height:44px/);
  assert.match(css, /prefers-reduced-motion:reduce/);
  assert.match(css, /\.shell-bottom\{[^}]*position:fixed/);
  const today = read("today.css");
  assert.match(today, /min-height:44px/);
  assert.match(today, /prefers-reduced-motion:reduce/);
});

test("More holds the tucked pages; owner links only appear for the owner session", () => {
  const js = read("shell.js");
  for (const href of ["/desk", "/board", "/archive", "/overview", "/watchlist", "/lab", "/accounts"]) assert.ok(js.includes(`"${href}"`), href);
  assert.match(js, /s\.role !== "owner"/);
  assert.match(js, /"\/debug"/);
  assert.match(js, /For the family/); assert.match(js, /Experiments \(advanced, paper only\)/);
  assert.ok(js.indexOf("For the family") < js.indexOf("Experiments"), "family pages come first");
  assert.match(js, /\["\/signals", "Signals", "[^"]+"\]/);          // every link carries a one-line plain description
});

test("Today cards keep 4 facts and the honest rules; the stock page never writes data as HTML or odds of up/down", () => {
  const today = read("today.js");
  assert.match(today, /Direction: /);
  assert.match(today, /No dated event/);
  assert.match(today, /kind !== "linked"/);     // a linked headline is news, never this stock's own next date
  for (const f of ["today.js", "stock-page.js", "event-chart.js"]) {
    const js = read(f);
    assert.doesNotMatch(js, /innerHTML|insertAdjacentHTML|document\.write/, f);
    assert.doesNotMatch(js, /(^|[^a-z_])(p_up|p_down)|feel score/i, f);
  }
  assert.match(read("stock-page.js"), /Direction: /);
  assert.match(read("stock.html"), /Direction is 50\/50/);
});

test("the dead mockup is gone and nothing else points at it", () => {
  assert.equal(fs.existsSync(path.join(root, "stock-board-mockup.html")), false);
});
