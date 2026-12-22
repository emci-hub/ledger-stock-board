/** Instant-open copy and Add to Home Screen: what the service worker may save, and what stays open on the gate. */
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const root = path.join(__dirname, "..");
const read = (f) => fs.readFileSync(path.join(root, f), "utf8");

test("the manifest names the app, opens on /today and has real icon files", () => {
  const m = JSON.parse(read("public/manifest.webmanifest"));
  assert.equal(m.start_url, "/today");
  assert.equal(m.display, "standalone");
  m.icons.forEach((i) => assert.ok(fs.existsSync(path.join(root, "public", i.src)), i.src));
});

test("only the manifest and icons are added to the open paths, no pages or data", () => {
  const open = JSON.parse(read("config/siteGate.json")).openPaths;
  assert.deepEqual(open.slice().sort(), ["/healthz", "/icons/icon-180.png", "/icons/icon-192.png", "/icons/icon-512.png", "/login", "/logout", "/manifest.webmanifest"]);
});

test("the service worker saves only Today/Stock/Calendar, their files and the snapshot, and clears on logout", () => {
  const sw = read("public/sw.js");
  assert.match(sw, /\(today\|calendar\|stock\)/);
  assert.match(sw, /\/api\/events/);
  assert.match(sw, /p === "\/logout"/);
  assert.match(sw, /X-Ledger-Cache/);
  assert.doesNotMatch(sw, /\/api\/(paper|signals|dev|admin)/);
  assert.match(sw, /method !== "GET"/);
  assert.ok(sw.indexOf("/logout") < sw.indexOf("method !== \"GET\""), "the logout check runs before the GET-only rule, because logout is a POST");
});

test("the snapshot loader reloads at most once a minute and never writes HTML", () => {
  const s = read("public/snapshot.js");
  assert.match(s, /60000/);
  assert.doesNotMatch(s, /innerHTML|insertAdjacentHTML/);
});

test("Today, Stock and Calendar all load the snapshot through the loader", () => {
  ["today", "calendar", "stock"].forEach((p) => assert.match(read(`public/${p}.html`), /snapshot\.js/, p));
  ["today.js", "calendar.js", "stock-page.js"].forEach((f) => assert.match(read(`public/${f}`), /Snapshot\.fetch\(\)/, f));
});

test("the new Today styling respects reduced motion by adding no motion at all", () => {
  const css = read("public/ai-stack.css");
  assert.doesNotMatch(css.slice(css.indexOf("Today cards: what the company does")), /animation|transition/);
});
