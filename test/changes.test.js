const { test } = require("node:test"); const assert = require("node:assert/strict");
const C = require("../public/changes.js"), Hot = require("../public/hot.js"), fs = require("node:fs"), path = require("node:path");
const dbt = (a, b) => Math.round((Date.parse(b) - Date.parse(a)) / 864e5);
function chart(last, jump) { const dates = [], close = []; let d = new Date("2026-09-01T12:00:00Z"), v = 100, i = 0; while (dates.length < 80) { if (d.getUTCDay() % 6) { dates.push(d.toISOString().slice(0, 10)); v *= 1 + (i % 2 ? 0.004 : -0.004); close.push(v); i++; } d = new Date(d.getTime() + 864e5); } close[79] = close[78] * (1 + jump); return { dates, close, anchors: [{ kind: "filing", date: dates[79], title: "8-K" }, { kind: "filing", date: dates[60] }] }; }
const rank = (cards, charts, today) => Hot.rank(cards, charts, today, dbt);
test("big movers and just-landed items come from the snapshot itself", () => {
  const charts = { AAA: chart(0, 0.06), BBB: chart(0, 0.001) }, cards = [{ ticker: "AAA", events: [] }, { ticker: "BBB", events: [] }];
  const r = rank(cards, charts, "2026-12-19"), c = C.compute(r, charts, null, "2026-12-19", charts.AAA.dates[79]);
  assert.deepEqual(c.moved.map((m) => m.ticker), ["AAA"]);
  assert.equal(c.landed.length, 2); assert.equal(c.landed[0].date, charts.AAA.dates[79]);   // older filing (index 60) is not "new"
  assert.equal(c.since, null);
});
test("newly hot and cooled need a remembered earlier day, and never say a direction", () => {
  const charts = { AAA: chart(0, 0.06) }, cards = [{ ticker: "AAA", events: [{ lands: "2026-12-21", label: "Earnings", precision: "day" }] }];
  const r = rank(cards, charts, "2026-12-19"); assert.equal(r.hot.length, 1);
  const prev = { day: "2026-12-18", hot: { AAA: ["date"] } }, c = C.compute(r, charts, prev, "2026-12-19", null);
  assert.deepEqual(c.newlyHot.map((x) => x.ticker), ["AAA"]); assert.equal(c.since, "2026-12-18");
  const c2 = C.compute(r, charts, { day: "2026-12-18", hot: { AAA: ["date", "move"] } }, "2026-12-19", null);
  assert.equal(c2.newlyHot.length, 0);
  const cool = C.compute(rank([{ ticker: "AAA", events: [] }], { AAA: chart(0, 0.001) }, "2026-12-19"), { AAA: chart(0, 0.001) }, { day: "2026-12-18", hot: { AAA: ["date", "move"] } }, "2026-12-19", null);
  assert.deepEqual(cool.cooled.map((x) => x.ticker), ["AAA"]);
});
test("same-day reloads keep comparing against the earlier day; memory failures are harmless", () => {
  const m = {}, st = { getItem: (k) => (k in m ? m[k] : null), setItem: (k, v) => { m[k] = v; } }, r = { list: [{ ticker: "A", signals: [{ id: "move" }] }] };
  C.save(st, C.snapshot(r, "2026-12-18"), null); const p = C.load(st);
  C.save(st, C.snapshot(r, "2026-12-18"), p); assert.equal(C.load(st).day, "2026-12-18");
  C.save(st, C.snapshot(r, "2026-12-19"), p); assert.equal(C.load(st).day, "2026-12-19");
  assert.doesNotThrow(() => C.save({ setItem() { throw new Error("private mode"); } }, C.snapshot(r, "x"), null));
  assert.equal(C.load({ getItem() { return "{bad"; } }), null);
});
test("the strip is wired into the Stock page and uses no arrows or HTML injection", () => {
  const js = fs.readFileSync(path.join(__dirname, "..", "public", "changes.js"), "utf8") + fs.readFileSync(path.join(__dirname, "..", "public", "stock-page.js"), "utf8");
  assert.ok(/What changed since yesterday/.test(js) && !/innerHTML/.test(fs.readFileSync(path.join(__dirname, "..", "public", "changes.js"), "utf8")));
  assert.ok(/id="since"/.test(fs.readFileSync(path.join(__dirname, "..", "public", "stock.html"), "utf8")));
});
