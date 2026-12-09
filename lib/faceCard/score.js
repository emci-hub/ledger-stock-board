/**
 * TOTAL RANK and LONG-TERM STOCK grade — one function for both (spec §10.2, §10.8).
 * score = Case% + band points; letter from lower-bound cutoffs (F5); ±1 notch only
 * with a printed reason (F4). Missing input → "unknown", never a default number.
 */
const { RULES, ROWS, UNKNOWN, LABELS } = require("./constants");

const isNum = (x) => typeof x === "number" && Number.isFinite(x);

/** F6: printed percentages round half up (away from zero) to a whole percent. */
function roundPct(x) {
  if (!isNum(x)) return null;
  // Small epsilon absorbs float noise like 0.49999999 from a true .5.
  return Math.sign(x) * Math.floor(Math.abs(x) + 0.5 + 1e-9);
}

/** Whole-unit display rounding (dollars use the same half-up rule). */
const roundWhole = roundPct;

/** Price vs the pre-story anchor, % (negative = discount). */
function pctVsAnchor(price, anchor) {
  if (!isNum(price) || !isNum(anchor) || anchor <= 0) return null;
  return ((price - anchor) / anchor) * 100;
}

/** Snapback gap: how far price must rise to reach the anchor, %. */
function snapbackGapPct(price, anchor) {
  if (!isNum(price) || !isNum(anchor) || price <= 0) return null;
  return ((anchor - price) / price) * 100;
}

function letterForScore(score) {
  if (!isNum(score)) return UNKNOWN;
  for (const { min, letter } of RULES.letterCutoffs) {
    if (score >= min) return letter;
  }
  return RULES.letterFloor;
}

/**
 * Contiguous band scoring (Part 3 decision 3):
 *  ≤ GREAT.high → GREAT · ≤ GOOD.high → GOOD · < NO-GO.low → BETWEEN · else NO-GO.
 *  Below GREAT.low keeps GREAT but flags "below zone — re-assessment due".
 */
function bandForPrice(price, bands) {
  const great = bands?.[ROWS.GREAT];
  const good = bands?.[ROWS.GOOD];
  const noGo = bands?.[ROWS.NO_GO];
  if (!isNum(price) || !isNum(great?.high) || !isNum(good?.high) || !isNum(noGo?.low)) {
    return { band: UNKNOWN, points: null, belowZone: false };
  }
  if (!(great.high < good.high && good.high <= noGo.low)) {
    throw new Error("Bands must ascend: GREAT top < GOOD top ≤ NO-GO low.");
  }
  if (price <= great.high) {
    return {
      band: ROWS.GREAT,
      points: RULES.bandPoints.GREAT,
      belowZone: isNum(great.low) && price < great.low,
    };
  }
  if (price <= good.high) return { band: ROWS.GOOD, points: RULES.bandPoints.GOOD, belowZone: false };
  if (price < noGo.low) return { band: "BETWEEN", points: RULES.bandPoints.BETWEEN, belowZone: false };
  return { band: ROWS.NO_GO, points: RULES.bandPoints["NO-GO"], belowZone: false };
}

/** Moves a letter along the notch ladder. Non-zero delta needs a reason (F4). */
function applyNotch(letter, notch) {
  const delta = notch?.delta ?? 0;
  if (delta === 0) return { letter, notch: null };
  if (delta !== 1 && delta !== -1) throw new Error("A notch adjustment is ±1 only.");
  const reason = String(notch?.reason || "").trim();
  if (!reason) throw new Error("A notch adjustment must carry its printed reason.");
  if (letter === UNKNOWN) return { letter, notch: null };
  const ladder = RULES.notchLadder;
  const i = ladder.indexOf(letter);
  if (i === -1) throw new Error(`Unknown letter ${letter}`);
  // Ladder runs best → worst, so +1 notch moves toward index 0.
  const j = Math.min(ladder.length - 1, Math.max(0, i - delta));
  return { letter: ladder[j], notch: { delta, reason } };
}

/** The worse of two letters on the notch ladder. */
function capLetter(letter, cap) {
  if (letter === UNKNOWN) return letter;
  const ladder = RULES.notchLadder;
  return ladder.indexOf(letter) < ladder.indexOf(cap) ? cap : letter;
}

/**
 * The one grade function (TOTAL RANK and LONG-TERM STOCK).
 * @param {{casePct:number, price:number, bands:object, notch?:{delta:number, reason:string}}} input
 */
function gradeShares({ casePct, price, bands, notch } = {}) {
  const placement = bandForPrice(price, bands);
  const flags = placement.belowZone ? [LABELS.belowZone] : [];
  if (!isNum(casePct) || placement.points === null) {
    return { score: null, baseLetter: UNKNOWN, letter: UNKNOWN, band: placement.band, points: placement.points, flags, notch: null };
  }
  const score = casePct + placement.points;
  const baseLetter = letterForScore(score);
  const notched = applyNotch(baseLetter, notch);
  return { score, baseLetter, letter: notched.letter, band: placement.band, points: placement.points, flags, notch: notched.notch };
}

/**
 * Reversion layer (spec §10.5): only when the accounts check verified earnings
 * power intact/raised through the event. Otherwise there is no layer at all.
 */
function reversionLayer({ earningsPowerVerified, price, anchor }) {
  if (earningsPowerVerified !== true) return null;
  const gap = snapbackGapPct(price, anchor);
  return gap === null ? null : { snapbackGapPct: gap };
}

module.exports = {
  roundPct,
  roundWhole,
  reversionLayer,
  pctVsAnchor,
  snapbackGapPct,
  letterForScore,
  bandForPrice,
  applyNotch,
  capLetter,
  gradeShares,
};
