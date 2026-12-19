/** Shared anchor language (Today, Stock, Calendar): the five date types, OPEX rule, honest wording, no HTML injection. */
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const pub = path.join(__dirname, "..", "public");
const read = (f) => fs.readFileSync(path.join(pub, f), "utf8");
const win = {};
vm.runInNewContext(read("anchors.js"), { window: win, document: {}, Intl, Date });
const A = win.Anchors;

test("the five date types plus a neutral one", () => {
  assert.deepEqual(Object.keys(A.KINDS), ["earnings", "macro", "opex", "speaker", "filing", "other"]);
  assert.equal(A.kindOf("Earnings report"), "earnings");
  assert.equal(A.kindOf("Fed rate decision"), "macro");
  assert.equal(A.kindOf("Monthly options expiry"), "opex");
  assert.equal(A.kindOf("Keynote talk"), "speaker");
  assert.equal(A.kindOf("8-K filing"), "filing");
});

test("OPEX is the third Friday of the month, a calendar rule", () => {
  assert.deepEqual(Array.from(A.thirdFridays("2026-12-01", "2027-02-28")), ["2026-12-18", "2027-01-15", "2027-02-19"]);
});

test("both doors wording keeps the honest rules", () => {
  assert.match(A.doorsText({ kind: "binary", thin: true }), /too few past cases, no percentage stated/);
  assert.match(A.doorsText({ kind: "one", state: "good" }), /the other door is not hidden/);
  assert.equal(A.doorsBars({ kind: "binary", thin: true }), null);
});

test("plain words replace the developer jargon on the three pages", () => {
  for (const f of ["today.js", "stock-page.js", "calendar.js", "anchors.js", "event-chart.js"]) {
    const js = read(f);
    assert.doesNotMatch(js, /innerHTML|insertAdjacentHTML|document\.write/, f);
    assert.doesNotMatch(js, /Day 0 move|power " \+ s\.power|reader-labelled|similar past events|reader-validated/, f);
    assert.doesNotMatch(js, /(^|[^a-z_])(p_up|p_down)|feel score/i, f);
  }
});

test("the chart has a date axis and tappable markers (not hover-only)", () => {
  const js = read("event-chart.js");
  assert.match(js, /date axis/);
  assert.match(js, /addEventListener\("click"/);
  assert.match(js, /role: "button"/);
  assert.match(read("anchors.css"), /min-height:52px/);
  assert.match(read("anchors.css"), /prefers-reduced-motion:reduce/);
});
