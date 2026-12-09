/**
 * Stock Desk chunk 1b — locked golden tests (docs/stock-desk-handoff.md Part 2 §5).
 * Expected values live in the fixtures; thresholds come from config/faceCard.json.
 */
const { test } = require("node:test");
const assert = require("node:assert/strict");

const { computeCard } = require("../lib/faceCard/card");
const { roundPct, roundWhole } = require("../lib/faceCard/score");
const nvda = require("./fixtures/nvda.json");
const tsla = require("./fixtures/tsla.json");

const now = new Date(nvda._now);
const card = computeCard(nvda, now);
const ex = nvda.expect;

test("NVDA TOTAL RANK: A− from Case 80 + GOOD band 3", () => {
  assert.equal(card.total.score, ex.score);
  assert.equal(card.total.band, ex.band);
  assert.equal(card.total.letter, ex.totalLetter);
  assert.equal(card.total.casePct, nvda.assessment.casePct);
});

test("NVDA price vs pre-story anchor prints −34%", () => {
  assert.equal(card.total.pricePct, ex.pricePct);
});

test("NVDA snapback gap prints +50% (reversion layer earned)", () => {
  assert.ok(card.reversion);
  assert.equal(roundPct(card.reversion.snapbackGapPct), ex.snapbackGapPct);
});

test("NVDA LONG-TERM STOCK matches TOTAL RANK (same function, no notch)", () => {
  assert.equal(card.boxes.longTerm.letter, ex.longTermLetter);
  assert.equal(card.boxes.longTerm.matchesTotal, true);
});

test("NVDA OPTIONS > 1 YR: unpriced, capped at B, labelled grade set at quote", () => {
  assert.equal(card.boxes.over1yr.letter, ex.over1yrLetter);
  assert.deepEqual(card.boxes.over1yr.flags, ex.over1yrFlags);
});

test("NVDA OPTIONS > 1 YR rows: breakeven GOOD ≤ $287, rent ~$6 / ~$13 per year", () => {
  const rows = card.boxes.over1yr.rows;
  assert.equal(rows.breakeven.greatMax, nvda.assessment.anchor);
  assert.equal(roundWhole(rows.breakeven.goodMax), ex.breakevenGoodMaxDollars);
  assert.equal(roundWhole(rows.rentPerYear.greatMax), ex.rentGreatMaxDollars);
  assert.equal(roundWhole(rows.rentPerYear.noGoAbove), ex.rentNoGoAboveDollars);
});

test("NVDA header: #1 · WATCHING · YELLOW · next gate 10-Q in 3 days", () => {
  assert.equal(card.header.boardRank, nvda.boardRank);
  assert.equal(card.header.state, nvda.state);
  assert.equal(card.header.tier, nvda.tier);
  assert.equal(card.header.nextGate.name, ex.nextGate);
  assert.equal(card.header.nextGate.daysLeft, ex.daysToGate);
});

test("NVDA grades expire at the 10-Q gate", () => {
  assert.equal(card.expiry.label, `expires at the ${ex.nextGate} gate`);
  assert.equal(card.expiry.expired, false);
});

const f2Open = nvda.assessment.optionsUnder1yr.pDoublePct === null;
test(
  "NVDA OPTIONS < 1 YR: B+ from the flagship contract's P(double)",
  { todo: f2Open ? "F2 open — owner has not supplied the flagship contract's P(double before expiry); never invented" : false },
  () => {
    assert.equal(card.boxes.under1yr.letter, ex.under1yrLetter);
  }
);

test("NVDA OPTIONS < 1 YR prints unknown while P(double) is missing (never a default)", { skip: !f2Open }, () => {
  assert.equal(card.boxes.under1yr.letter, "unknown");
});

test("TSLA in FOUND renders no grades and no bands", () => {
  const t = computeCard(tsla, new Date(tsla._now));
  assert.equal(t.header.state, "FOUND");
  assert.equal(t.grades, null);
  assert.equal(t.bands, null);
  assert.equal(t.total, undefined);
  assert.equal(t.boxes, undefined);
});
