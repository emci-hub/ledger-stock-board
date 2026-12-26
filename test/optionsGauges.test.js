const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs");
const path = require("path");
const OG = require("../public/options-gauges.js");

const full = {
  iv_rank: { available: true, flag: "full", window_days: 130, rank: 17.5, percentile: 48.8, words: "Cheap", low: 0.28, high: 0.62, iv: 0.34, n_days: 130, bands: "Cheap (<30) / Fair (30\u201350) / Expensive (>50)" },
  moves: { available: true, implied_1d_pct: 2.1, implied_asof: "2026-12-18", earnings: { n: 8, typical_pct: 6.2, small: true }, cpi: { n: 24, typical_pct: 1.4, small: true }, fomc: { n: 3, too_few: true } },
  spread: { available: true, spread_pct: 18.4, wide: true, warning: "Wide buy/sell gap: the gap is about 18% of the option\u2019s price, so getting in and out costs a lot." },
  tfsa: [{ structure: "Long call or put", tag: "TFSA OK: long call/put" }, { structure: "Covered call", tag: "Needs 100 shares" }, { structure: "Cash-secured put", tag: "Needs cash for 100 shares" }, { structure: "Iron condor", tag: "Not allowed in TFSA" }],
};

test("rank, percentile, priced move, event moves, wide gap and TFSA tags read in plain words with n", () => {
  const L = OG.lines(full);
  assert.equal(L.rank.words, "Cheap");
  assert.equal(L.meter, "Option price meter: Cheap (18/100)");
  assert.match(L.rank.text, /6m IV Rank 18 \(past 130 sessions: options priced 28%\u201362% a year, now 34%\)/);
  assert.match(L.pct, /IV Percentile 49: options were cheaper than today on 49% of the past days\. A different measure from Rank/);
  assert.match(L.bands, /Cheap \(<30\) \/ Fair \(30\u201350\) \/ Expensive \(>50\) \u00B7 130 days/);
  assert.match(L.priced, /about \u00B12\.1% \(reading from 2026-12-18\)/);
  assert.deepEqual(L.events.map((e) => e.label), ["Past earnings days", "Past CPI days", "Past FOMC days"]);
  assert.match(L.events[0].text, /typically \u00B16\.2% \u00B7 Based on 8 past times \(small sample\)/);
  assert.equal(L.events[0].small, true);
  assert.match(L.events[2].text, /too few past times to judge \(only 3\)/);
  assert.equal(L.gapWide, true);
  assert.match(L.gap, /^Wide trading fee gap/);
  assert.deepEqual(L.tfsa, ["Long call or put: TFSA OK: long call/put", "Covered call: Needs 100 shares", "Cash-secured put: Needs cash for 100 shares", "Iron condor: Not allowed in TFSA"]);
});

test("a narrow gap is stated plainly and a missing past-year read says why, never a number", () => {
  const L = OG.lines({ iv_rank: { available: false, n_days: 3, note: "Only 3 days of stored option prices so far; needs 60 before the past-year gauge shows." }, moves: { available: false }, spread: { available: true, spread_pct: 4, wide: false, warning: null }, tfsa: [] });
  assert.equal(L.rank, null);
  assert.match(L.rankNote, /Only 3 days/);
  assert.equal(L.gapWide, false);
  assert.match(L.gap, /Trading fee gap: about 4% of the option.s price, which is not wide/);
  assert.equal(L.priced, null);
  assert.equal(OG.lines(null), null);
  assert.equal(OG.lines({ error: "boom" }), null);
});

test("wording: no edge, no buy or sell advice, direction 50/50, set with textContent; page and CSS are wired", () => {
  const js = fs.readFileSync(path.join(__dirname, "..", "public", "options-gauges.js"), "utf8");
  assert.doesNotMatch(js, /\bedge\b/i);
  assert.doesNotMatch(js, /you should|we recommend|best time/i);
  assert.doesNotMatch(js, /innerHTML|insertAdjacentHTML/);
  assert.match(js, /Direction: 50\/50/);
  const html = fs.readFileSync(path.join(__dirname, "..", "public", "stock.html"), "utf8");
  assert.match(html, /options-gauges\.js/);
  assert.match(html, /id="optgauges"/);
  assert.match(fs.readFileSync(path.join(__dirname, "..", "public", "stock-page.js"), "utf8"), /OptionsGauges\.mount/);
  assert.match(fs.readFileSync(path.join(__dirname, "..", "public", "signals.js"), "utf8"), /TFSA OK: long call\/put/);
});
