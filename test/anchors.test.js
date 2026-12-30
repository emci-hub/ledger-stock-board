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

test("the date types, company news, plus a neutral one", () => {
  assert.deepEqual(Object.keys(A.KINDS), ["earnings", "macro", "opex", "speaker", "filing", "policy", "news", "other"]);
  assert.equal(A.kindOf("Earnings report"), "earnings");
  assert.equal(A.kindOf("Fed rate decision"), "macro");
  assert.equal(A.kindOf("Monthly options expiry"), "opex");
  assert.equal(A.kindOf("Keynote talk"), "speaker");
  assert.equal(A.kindOf("8-K filing"), "filing");
  assert.equal(A.kindOf("SEC response due"), "policy");
  assert.equal(A.kindOf("Warren chairs Banking Committee"), "policy");
});

test("big-move chance is shown as a multiple of usual, never as a bare 'big move likely'", () => {
  assert.equal(A.ratioInfo({ p_big: 0.555, base_rate: 0.25 }).text, "About 2.2× more jumpy than normal");
  assert.equal(A.ratioText(1.9), "Nearly 2\u00D7 more jumpy than normal");
  assert.equal(A.ratioText(1.0), "About as jumpy as normal");
  assert.equal(A.ratioText(0.6), "About 0.6\u00D7 as jumpy as normal");
  assert.equal(A.ratioInfo({ p_big: 0.555, base_rate: 0.25 }).word, "Above usual");
  assert.equal(A.ratioInfo({ p_big: 0.301, base_rate: 0.25 }).word, "Near usual");
  assert.equal(A.ratioInfo({ p_big: 0.1, base_rate: 0.25 }).word, "Below usual");
  assert.equal(A.ratioInfo({ p_big: null, base_rate: 0.25 }), null);
});

test("a stale guess says so and a fresh one says so", () => {
  assert.equal(A.freshStamp({ stale: true, feature_date: "2026-12-11" }).cls, "stale");
  assert.equal(A.freshStamp({ stale: false, feature_date: "2026-12-17" }).cls, "fresh");
  assert.equal(A.freshStamp(null), null);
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

test("numbers show their final value at once (no count-up animation at all), and a sparkline needs 5 closes", () => {
  const node = { textContent: "" };
  const w2 = {}; vm.runInNewContext(read("anchors.js"), { window: w2, document: {}, Intl, Date, requestAnimationFrame: () => { throw new Error("must not animate"); } });
  w2.matchMedia = () => ({ matches: true }); w2.Anchors.countUp(node, 42.4, (v) => Math.round(v) + "%");
  assert.equal(node.textContent, "42%");
  assert.equal(win.Anchors.sparkline([1, 2, 3], 200, 34), null);
  assert.doesNotMatch(read("anchors.js"), /requestAnimationFrame/);
  w2.matchMedia = () => ({ matches: false }); w2.Anchors.countUp(node, 77.6, (v) => Math.round(v) + "%");
  assert.equal(node.textContent, "78%");
});

test("each date type has its own marker shape on the chart and its own tag shape", () => {
  const js = read("event-chart.js"), css = read("anchors.css");
  for (const k of ["macro", "opex", "speaker", "policy", "filing"]) assert.match(js, new RegExp('kind === "' + k + '"'));
  for (const c of ["k-macro", "k-opex", "k-spk", "k-file", "k-policy"]) assert.match(css, new RegExp("\\.an-tag\\." + c + "::before"));
  assert.match(js, /Data as of:/);
});

test("dollar range and repeat collapsing: macro and pillar rows show once, a stock's own earnings never merge", () => {
  assert.equal(A.dollarRange(100, 10).text, "$90.00 to $110");
  assert.equal(A.dollarRange(140.81, 19.7).text, "$113 to $169");
  assert.equal(A.dollarRange(null, 5), null); assert.equal(A.dollarRange(100, null), null);
  const rows = [
    { ticker: "NVDA", label: "NVDA earnings (pillar event)", lands: "2027-02-24" }, { ticker: "AVGO", label: "NVDA earnings (pillar event)", lands: "2027-02-24" }, { ticker: "MU", label: "NVDA earnings (pillar event)", lands: "2027-02-24" },
    { ticker: "AVGO", label: "earnings", lands: "2027-03-02" }, { ticker: "MU", label: "earnings", lands: "2027-03-02" },
    { ticker: "NVDA", label: "CPI report", lands: "2027-01-13" }, { ticker: "MU", label: "CPI report", lands: "2027-01-13" },
  ];
  const out = A.collapseRepeats(rows);
  assert.equal(out.length, 4);
  assert.deepEqual(Array.from(out[0].also), ["AVGO", "MU"]);
  assert.deepEqual(Array.from(out[3].also), ["MU"]);
  assert.equal(out.filter((o) => o.label === "earnings").length, 2);
  assert.equal(rows[0].also, undefined);
});
