const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs");
const path = require("path");
const IC = require("../public/iv-coupon.js");

const full = { iv_rank: { available: true, flag: "full", rank: 19.2, words: "Cheap", n_days: 130, window_days: 130, joined: "2026-12-18" } };
const warming = { iv_rank: { available: true, flag: "warming", rank: 41, words: "Fair", n_days: 122, window_days: 130 } };
const swings = { iv_rank: { available: false, flag: "fallback", n_days: 3, swings: { available: true, words: "Fair", text: "Options price 41% a year; the stock really swung 33% over the last 30 days." } } };

test("full rank reads as a coupon word, 6m IV Rank, and the marker position", () => {
  const r = IC.read(full);
  assert.equal(r.pill, "Cheap coupon"); assert.equal(r.cls, "cheap"); assert.match(r.sub, /6m IV Rank 19 \u00B7 past 6 months/);
  assert.equal(IC.markerPct(r), 19.2);
});

test("MRVL-style warming shows its exact day count; the fallback says options vs real swings with a question mark, never a rank", () => {
  const w = IC.read(warming);
  assert.equal(w.kind, "warming"); assert.match(w.sub, /warming up: 122 of 130 days/);
  const s = IC.read(swings);
  assert.equal(s.pill, "Fair?"); assert.equal(s.rank, undefined); assert.match(s.sub, /Options vs real swings \(3 of 60 days so far\)/);
  assert.equal(IC.markerPct(s), null);
  assert.equal(IC.read(null).pill, "No IV yet");
  assert.equal(IC.read({ error: "boom", iv_rank: full.iv_rank }).kind, "none");
});

const cr = {
  available: true, asof: "2026-12-22", rule: "after_anchor", anchor: "2027-02-25", days_after_anchor: 23, expiry: "2027-03-19", dte: 87,
  call: { near: { strike: 215, ask: 9.8, mid: 9.65, spread_pct: 3, open_interest: 4210, breakeven_pct: 7.0, priced_pct: 8.9, flags: [] }, further: null },
  put: { near: { strike: 210, ask: 8.9, mid: 8.75, spread_pct: 9.4, open_interest: 60, breakeven_pct: -7.4, priced_pct: 8.9, flags: ["wide_gap", "thin_open_interest"] }, further: null },
};

test("contract reference lines: signed break-even, priced move as a plus-or-minus, wide and thin guardrails", () => {
  const c = IC.legLines(cr.call.near), p = IC.legLines(cr.put.near);
  assert.equal(c.be, "+7.0%"); assert.equal(p.be, "\u22127.4%"); assert.equal(c.priced, "\u00B18.9%");
  assert.match(c.pay, /\$9\.80 \(mid \$9\.65\)/); assert.equal(c.wide, false); assert.equal(p.wide, true); assert.equal(p.thin, true);
  assert.match(IC.headline(cr), /monthly expiry 23 days after the 2027-02-25 date/);
  assert.match(IC.headline({ available: false, note: "No monthly expiry in the window yet, so there is no contract to show." }), /No monthly expiry/);
  assert.equal(IC.legLines(null), null);
});

test("no word 'edge', no lean, limit-order line present in the shipped copy", () => {
  const js = fs.readFileSync(path.join(__dirname, "..", "public", "iv-coupon.js"), "utf8");
  assert.doesNotMatch(js, /\bedge\b/i);
  assert.doesNotMatch(js, /buy now|go long|go short|will rise|will fall/i);
  assert.match(js, /limit order near the Mid price\. No market orders/);
});
