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

const crFull = Object.assign({}, cr, { range: { pct: 8.9, lo: 195, hi: 235, ref_price: 215, odds_word: "about 2 in 3" }, spot: 200.12, earnings: { known: true, date: "2027-04-01", expires_before: true } });

test("contract facts are dollars first: total cost, most you can lose, dollar break-even, then percent", () => {
  const c = IC.legFacts(cr.call.near, "C", crFull, "NVDA"), p = IC.legFacts(cr.put.near, "P", crFull, "NVDA");
  assert.equal(c.cost, 980); assert.equal(c.beDollar, 224.8); assert.equal(p.beDollar, 201.1);
  assert.match(c.maxLossText, /^\$980 \u2014 worth \$0 if NVDA ends at or below \$215 on Mar 19$/);
  assert.match(p.maxLossText, /at or above \$210/);
  assert.equal(c.bePct, 7.0); assert.equal(p.wide, true); assert.equal(p.thin, true); assert.equal(c.wide, false);
  assert.equal(c.gap, "Trading fee gap: 3%"); assert.equal(c.open, "Open contracts: 4,210");
  assert.equal(IC.legFacts(null, "C", crFull), null);
});

test("expiry scenario table: intrinsic value at expiry, profit = worth minus cost, sorted by price", () => {
  const c = IC.legFacts(cr.call.near, "C", crFull, "NVDA");
  assert.deepEqual(c.rows.map((r) => r.price), [195, 215, 224.8, 235]);
  assert.deepEqual(c.rows.map((r) => r.worth), [0, 0, 980, 2000]);
  assert.deepEqual(c.rows.map((r) => r.pl), [-980, -980, 0, 1020]);
  assert.equal(IC.worthAt("P", 210, 195), 1500); assert.equal(IC.worthAt("P", 210, 230), 0);
  const noRange = IC.legFacts(cr.call.near, "C", cr, "NVDA");           // no shared range stored: only strike and break-even rows
  assert.equal(noRange.rows.length, 2);
});

test("range, both prices, and the earnings warning are plain and never invented", () => {
  assert.match(IC.rangeLine(crFull), /\$195 to \$235 \(\u00B18\.9%\)\. The stock ends inside it about 2 in 3 times/);
  assert.equal(IC.rangeLine(cr), null);
  assert.match(IC.priceLine(crFull, { close: 201.5, date: "2026-12-22" }), /Reference price \$200\.12 .* Last close \$201\.50 \(Dec 22\)/);
  assert.match(IC.priceLine(crFull, null), /Last close: unknown/);
  assert.match(IC.earningsWarning(crFull, "NVDA").text, /Expires before estimated earnings \(Apr 1\) \u2014 no earnings-day cover/);
  assert.match(IC.earningsWarning({ earnings: { known: false } }, "TSM").text, /Earnings date unknown for TSM/);
  assert.equal(IC.earningsWarning(cr, "X"), null);
  assert.match(IC.headline(cr), /monthly expiry 23 days after the 2027-02-25 date/);
  assert.match(IC.headline({ available: false, note: "No monthly expiry in the window yet, so there is no contract to show." }), /No monthly expiry/);
});

test("no word 'edge', no lean, limit-order line present in the shipped copy", () => {
  const js = fs.readFileSync(path.join(__dirname, "..", "public", "iv-coupon.js"), "utf8");
  assert.doesNotMatch(js, /\bedge\b/i);
  assert.doesNotMatch(js, /buy now|go long|go short|will rise|will fall/i);
  assert.match(js, /limit order near the Mid price\. No market orders/);
});
