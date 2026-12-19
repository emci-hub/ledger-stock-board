/** Critical-dates page: slot exists, route serves it, the renderer never prints a trade call or hides a door, python writes the board the page reads. */
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const root = path.join(__dirname, "..");
const html = fs.readFileSync(path.join(root, "public", "calendar.html"), "utf8");
const js = fs.readFileSync(path.join(root, "public", "calendar.js"), "utf8") + fs.readFileSync(path.join(root, "public", "anchors.js"), "utf8");
const server = fs.readFileSync(path.join(root, "server.js"), "utf8");

test("page, route and data path exist", () => {
  assert.match(html, /id="cal"/);
  assert.match(server, /app\.get\("\/calendar"/);
  assert.match(js, /doc\.structure\.calendar/);
});

test("manual dates are labelled and both doors always show", () => {
  assert.match(js, /cal-chip manual/);
  assert.match(js, /Both doors: up/);
  assert.match(js, /too few past cases, no percentage stated/);
  assert.match(js, /the other door is not hidden/);
  assert.doesNotMatch(js, /\b(buy|sell)\b/i);
});

test("python puts the calendar into the structure document", () => {
  const py = fs.readFileSync(path.join(root, "crowd-data", "crowd_data", "league_morning.py"), "utf8");
  assert.match(py, /"calendar": calendar/);
});
