/** Past Results receipts UI helpers: which clicks open which receipts, plain wording, reduced motion, footer. */
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const RC = require("../public/receipts.js");

test("dollars next to percent: moves from a stored base close, and contracts as ask to bid with profit or loss on one contract", () => {
  assert.match(RC.moveLine({ date: "2026-12-01", called: "Earnings", expected_pct: 4, actual_pct: 5, base_close: 100, hit: 1 }), /expected \u2265 \$4\.00 \(4\.0%\) \u00B7 real \$5\.00 \(5\.0%\)/);
  assert.equal(RC.moveSize(null, 100), "n/a");
  const g = RC.gradeCell({ entry_ask: 4.4, grades: { 5: { status: "graded", bid: 3.1, ret_pct: -29.5 } } }, "5");
  assert.equal(g.text, "\u2212$130 (\u221230%)"); assert.equal(g.detail, "Ask $4.40 \u2192 Bid $3.10"); assert.equal(g.cls, "dn");
});

test("event labels map to their own receipts; other labels and news have none", () => {
  assert.equal(RC.topicForEvent("NVDA Q3 earnings"), "earnings");
  assert.equal(RC.topicForEvent("CPI (inflation) release"), "cpi");
  assert.equal(RC.topicForEvent("FOMC rate decision"), "fomc");
  assert.equal(RC.topicForEvent("Options expiry"), null);
  assert.equal(RC.topicForEvent("News: earnings beat"), null);
});

test("Big move likely vs Quiet day likely follows above / not above the usual chance", () => {
  assert.equal(RC.topicForBig({ p_big: 0.4, base_rate: 0.3 }), "big");
  assert.equal(RC.topicForBig({ p_big: 0.2, base_rate: 0.3 }), "quiet");
  assert.equal(RC.topicForBig({ p_big: null }), null);
});

test("rows are worded plainly and a missing grade says waiting or no quote, never a number", () => {
  assert.match(RC.moveLine({ date: "2026-12-01", called: "Big move likely", expected_pct: 4, actual_pct: 6.2, hit: 1 }), /expected \u2265 4\.0% \(\$ unknown until the next update\) \u00B7 real 6\.2% \(\$ unknown until the next update\) \u00B7 Hit/);
  assert.match(RC.moveLine({ date: "2026-12-01", called: "Mid IV", expected_pct: 4, actual_pct: 3, hit: null }), /No call/);
  assert.deepEqual(RC.gradeCell({ grades: {} }, "5"), { text: "waiting", cls: "wait" });
  assert.deepEqual(RC.gradeCell({ grades: { 5: { status: "missed" } } }, "5"), { text: "no quote", cls: "wait" });
  assert.equal(RC.gradeCell({ grades: { 5: { status: "graded", ret_pct: -40 } } }, "5").text, "\u221240%");
  assert.equal(RC.url({ ticker: "NVDA", topic: "options", type: "C", horizon: "50d" }), "/api/receipts?ticker=NVDA&topic=options&type=C&horizon=50d");
  assert.match(RC.FOOTER, /Paper receipts only \u2014 not advice/);
});

test("the drawer slide only runs when motion is allowed, and Today, Stock and Calendar all load it", () => {
  const css = fs.readFileSync(path.join(__dirname, "../public/receipts.css"), "utf8");
  assert.match(css, /prefers-reduced-motion:no-preference\)\{\s*\.rc-drawer\[open\]\{animation/);
  assert.match(css, /prefers-reduced-motion:reduce\)\{\.rc-drawer,\.rc-drawer\[open\]\{animation:none!important/);
  assert.ok(!/\.rc-drawer\{[^}]*animation/.test(css), "no animation outside the no-preference block");
  for (const p of ["today", "stock", "calendar"]) {
    const h = fs.readFileSync(path.join(__dirname, `../public/${p}.html`), "utf8");
    assert.match(h, /\/receipts\.css/, p); assert.match(h, /\/receipts\.js/, p);
  }
  assert.match(fs.readFileSync(path.join(__dirname, "../public/stock.html"), "utf8"), /id="past-results"/);
});

test("no user-facing file of the receipts work says edge", () => {
  for (const f of ["public/receipts.js", "public/receipts.css", "config/receipts.json", "services/receipts.js", "crowd-data/crowd_data/receipts.py", "crowd-data/receipts_run.py"]) {
    assert.ok(!/\bedge\b/i.test(fs.readFileSync(path.join(__dirname, "..", f), "utf8")), f);
  }
});
