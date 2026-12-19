const { test } = require("node:test"); const assert = require("node:assert/strict"); const fs = require("node:fs"), path = require("node:path");
const js = fs.readFileSync(path.join(__dirname, "..", "public", "today.js"), "utf8");
test("a pillar's headline on another stock's card is labelled Linked, never plain News", () => {
  assert.ok(js.includes('"Linked: "') && js.includes("not \" + c.ticker + \"\\u2019s own news") || js.includes("own news)"));
  assert.ok(js.includes("is-linked"));
});
test("every card carries the 5-day range line from the same band code as the chart", () => {
  assert.ok(js.includes("EventChart.rangeFor") && js.includes("5-day range to"));
  assert.ok(fs.readFileSync(path.join(__dirname, "..", "public", "today.html"), "utf8").includes("/event-chart.js"));
});
test("the page says so when the newest close is older than the last weekday", () => {
  const w = {}; require("node:vm").runInNewContext(fs.readFileSync(path.join(__dirname, "..", "public", "anchors.js"), "utf8"), { window: w, document: {}, Math, Date, Intl });
  const f = w.Anchors.closeBehind;
  assert.deepEqual(JSON.parse(JSON.stringify(f("2026-12-17", "2026-12-19"))), { have: "2026-12-17", want: "2026-12-18" });   // Saturday: Friday's close should exist
  assert.equal(f("2026-12-18", "2026-12-19"), null);
  assert.equal(f("2026-12-18", "2026-12-21"), null);                      // Monday morning: Friday is the newest possible
  assert.equal(f(null, "2026-12-19"), null);
  assert.ok(js.includes("has not loaded yet"));
});
