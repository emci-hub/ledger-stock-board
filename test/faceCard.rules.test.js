/**
 * Stock Desk chunk 1b — rule tests on the ZZZT synthetic merger and edge cases.
 */
const { test } = require("node:test");
const assert = require("node:assert/strict");

const { RULES, LABELS } = require("../lib/faceCard/constants");
const score = require("../lib/faceCard/score");
const options = require("../lib/faceCard/options");
const gates = require("../lib/faceCard/gates");
const { computeCard } = require("../lib/faceCard/card");
const zzzt = require("./fixtures/zzzt.json");

const now = new Date(zzzt._now);
const bands = zzzt.assessment.longTermBands;
const casePct = zzzt.assessment.casePct;
const P = RULES.bandPoints;

test("letter cutoffs are lower bounds, so a non-integer score always lands (F5)", () => {
  for (const { min, letter } of RULES.letterCutoffs) {
    assert.equal(score.letterForScore(min), letter);
    assert.equal(score.letterForScore(min + 0.5), score.letterForScore(min));
  }
  const lowest = RULES.letterCutoffs[RULES.letterCutoffs.length - 1].min;
  assert.equal(score.letterForScore(lowest - 0.01), RULES.letterFloor);
});

test("below GREAT's low end keeps GREAT points and flags re-assessment", () => {
  const g = score.gradeShares({ casePct, price: bands.GREAT.low - 2, bands });
  assert.equal(g.band, "GREAT");
  assert.equal(g.points, P.GREAT);
  assert.deepEqual(g.flags, [LABELS.belowZone]);
});

test("contiguous bands: gap between GREAT and GOOD scores GOOD; above GOOD scores 0; NO-GO −15", () => {
  const gap = (bands.GREAT.high + bands.GOOD.low) / 2;
  assert.equal(score.bandForPrice(gap, bands).band, "GOOD");
  assert.equal(score.bandForPrice(bands.GREAT.high, bands).band, "GREAT");
  const between = (bands.GOOD.high + bands["NO-GO"].low) / 2;
  const b = score.gradeShares({ casePct, price: between, bands });
  assert.equal(b.points, P.BETWEEN);
  assert.equal(b.letter, score.letterForScore(casePct + P.BETWEEN));
  const n = score.gradeShares({ casePct, price: bands["NO-GO"].low, bands });
  assert.equal(n.band, "NO-GO");
  assert.equal(n.score, casePct + P["NO-GO"]);
});

test("±1 notch moves one step on the ladder and needs a reason (F4)", () => {
  const card = computeCard(zzzt, now);
  const base = score.letterForScore(casePct + P.GREAT);
  const ladder = RULES.notchLadder;
  assert.equal(card.total.baseLetter, base);
  assert.equal(card.total.letter, ladder[ladder.indexOf(base) - 1]);
  assert.equal(card.total.notch.reason, zzzt.assessment.totalNotch.reason);
  assert.throws(() => score.applyNotch(base, { delta: 1 }), /reason/);
  assert.throws(() => score.applyNotch(base, { delta: 2, reason: "x" }), /±1/);
});

test("missing judgment input renders unknown, never a default", () => {
  assert.equal(score.gradeShares({ casePct: null, price: 1, bands }).letter, "unknown");
  assert.equal(score.gradeShares({ casePct, price: null, bands }).letter, "unknown");
  assert.equal(options.letterForPDouble(undefined), "unknown");
});

test("<1yr grade from P(double) bands; below the last band is flagged moonshot", () => {
  for (const { min, letter } of RULES.pDoubleBands) assert.equal(options.letterForPDouble(min), letter);
  const card = computeCard(zzzt, now);
  assert.equal(card.boxes.under1yr.baseLetter, RULES.pDoubleFloor);
  assert.ok(card.boxes.under1yr.flags.includes(LABELS.moonshot));
});

test("a quote older than the current session flags the box Stale", () => {
  const card = computeCard(zzzt, now);
  assert.ok(card.boxes.under1yr.flags.includes(LABELS.stale));
  assert.ok(!card.boxes.over1yr.flags.includes(LABELS.stale));
});

test("locked fixture quotes are exempt from staleness", () => {
  const g = options.shortOptionGrade({ pDoublePct: 50, priced: true, locked: true, quoteAsOf: "2020-01-02T20:00:00Z" }, now);
  assert.deepEqual(g.flags, []);
});

test("unpriced options boxes cap at B with 'grade set at quote'", () => {
  const g = options.shortOptionGrade({ pDoublePct: 90, priced: false }, now);
  assert.equal(g.letter, RULES.unpricedCap);
  assert.deepEqual(g.flags, [LABELS.unpriced]);
});

test("priced >1yr uses the shares scale and rent per year from the formula", () => {
  const a = zzzt.assessment;
  const o = a.optionsOver1yr;
  const card = computeCard(zzzt, now);
  assert.equal(card.boxes.over1yr.letter, score.letterForScore(casePct + P.GREAT));
  const price = zzzt.price.value;
  const expected = (o.premium - Math.max(0, price - o.strike)) / o.yearsToExpiry;
  assert.equal(options.rentPerYear({ premium: o.premium, price, strike: o.strike, yearsToExpiry: o.yearsToExpiry }), expected);
});

test("IV gate: above the percentile with no good-news catalyst is NO TRADE", () => {
  const card = computeCard(zzzt, now);
  assert.equal(card.boxes.under1yr.ivGate, LABELS.noTrade);
  assert.equal(options.ivGate({ ivPercentile: RULES.ivGatePercentile }), "clear");
});

test("no reversion layer when earnings power is not verified", () => {
  assert.equal(computeCard(zzzt, now).reversion, null);
});

test("a grade is never carried across its gate", () => {
  const gate = zzzt.gates[0];
  const before = gates.gradeExpiry({ issuedAt: zzzt.assessedAt, gates: zzzt.gates }, now);
  assert.equal(before.expired, false);
  const after = gates.gradeExpiry({ issuedAt: zzzt.assessedAt, gates: zzzt.gates }, new Date(`${gate.date}T12:00:00Z`).getTime() + 86400000);
  assert.equal(after.expired, true);
});

test("sessions and day counts use the market time zone and holiday list (F7)", () => {
  const holidays = require("../data/marketHolidays.json");
  const holiday = holidays.closed[0];
  assert.equal(gates.isTradingDay(holiday), false);
  // Late evening in New York is already the next UTC day; the market date must not roll.
  assert.equal(gates.marketDate("2026-12-08T03:00:00Z"), "2026-12-07");
  // Before the open on a Monday, the current session is the previous Friday.
  assert.equal(gates.currentSessionDate("2026-12-07T13:00:00Z"), "2026-12-04");
  // The day after a holiday Thursday looks back past the holiday.
  assert.equal(gates.currentSessionDate("2026-11-27T13:00:00Z"), "2026-11-25");
});

test("display rounding is half up to a whole percent (F6)", () => {
  assert.equal(score.roundPct(49.5), 50);
  assert.equal(score.roundPct(-33.5), -34);
  assert.equal(score.roundPct(null), null);
});
