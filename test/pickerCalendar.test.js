"use strict";
const test = require("node:test");
const assert = require("node:assert");
const fs = require("fs");
const read = (f) => fs.readFileSync(require("path").join(__dirname, "..", "public", f), "utf8");

test("the Stock picker and Calendar load the shared Hot helper before their scripts", () => {
  for (const [page, js] of [["stock.html", "stock-page.js"], ["calendar.html", "calendar.js"]]) {
    const h = read(page);
    assert.ok(h.indexOf("/hot.js") > h.indexOf("/anchors.js") && h.indexOf("/hot.js") < h.indexOf("/" + js), page);
  }
});

test("Calendar recomputes days-away in the browser, hides passed dates, and defaults to every stock", () => {
  const js = read("calendar.js"), h = read("calendar.html");
  assert.match(js, /function live\(cal\)/);
  assert.match(js, /live\(cal\);/);
  assert.match(js, /i\.days_away >= 0/);
  assert.doesNotMatch(h, /id="only-watch" checked/);
});

test("a policy swing says what it is priced to, so it is not read as the date's own move", () => {
  assert.match(read("calendar.js"), /"priced to " \+ A\.short\(i\.implied_to\)/);
});

test("picker and map never state a direction or a trade", () => {
  for (const f of ["hot.js", "stock-page.js", "calendar.js"]) {
    const src = read(f).replace(/\/\*[\s\S]*?\*\//g, "");
    assert.doesNotMatch(src, /\b(bullish|bearish|will rise|will fall|buy now|sell now)\b/i, f);
  }
  assert.match(read("stock-page.js"), /never which way/);
});
