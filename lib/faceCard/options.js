/**
 * OPTIONS < 1 YR and OPTIONS > 1 YR boxes (spec §10.8, Part 3 decision 4, live-quote staleness).
 * Every threshold comes from config/faceCard.json.
 */
const { RULES, UNKNOWN, LABELS } = require("./constants");
const { gradeShares, capLetter, applyNotch } = require("./score");
const { currentSessionDate, marketDate } = require("./gates");

const isNum = (x) => typeof x === "number" && Number.isFinite(x);

/** <1yr grade from the flagship contract's P(double before expiry), %. */
function letterForPDouble(pDoublePct) {
  if (!isNum(pDoublePct)) return UNKNOWN;
  for (const { min, letter } of RULES.pDoubleBands) {
    if (pDoublePct >= min) return letter;
  }
  return RULES.pDoubleFloor;
}

/**
 * Unpriced boxes cap at B, labelled "grade set at quote". A stale quote keeps its
 * letter but the box is flagged Stale (the grade displays as stale).
 */
function finishOptionGrade(letter, { priced, quoteAsOf, locked, notch }, now) {
  const flags = [];
  const notched = applyNotch(letter, notch);
  let out = notched.letter;
  if (!priced) {
    out = capLetter(out, RULES.unpricedCap);
    flags.push(LABELS.unpriced);
  } else if (!locked && isQuoteStale(quoteAsOf, now)) {
    flags.push(LABELS.stale);
  }
  return { letter: out, flags, notch: notched.notch };
}

function shortOptionGrade({ pDoublePct, priced, quoteAsOf, locked, notch } = {}, now) {
  const base = letterForPDouble(pDoublePct);
  const res = finishOptionGrade(base, { priced, quoteAsOf, locked, notch }, now);
  if (base === RULES.pDoubleFloor) res.flags.push(LABELS.moonshot);
  return { baseLetter: base, ...res };
}

/** >1yr: the shares scale on layer (a), then the unpriced cap / worst-field cap. */
function longOptionGrade({ casePct, price, bands, priced, quoteAsOf, locked, worstFieldCap, notch } = {}, now) {
  const shares = gradeShares({ casePct, price, bands });
  let base = shares.letter;
  if (priced && worstFieldCap) base = capLetter(base, worstFieldCap);
  return { baseLetter: shares.letter, score: shares.score, ...finishOptionGrade(base, { priced, quoteAsOf, locked, notch }, now) };
}

/** Rent per year = (premium − max(0, price − strike)) / years to expiry. */
function rentPerYear({ premium, price, strike, yearsToExpiry }) {
  if (![premium, price, strike, yearsToExpiry].every(isNum) || yearsToExpiry <= 0) return null;
  return (premium - Math.max(0, price - strike)) / yearsToExpiry;
}

/** Card rows for >1yr, in dollars at the current price. */
function longOptionRows({ anchor, price }) {
  const rent = RULES.longOptionRentPctOfPrice;
  return {
    breakeven: isNum(anchor)
      ? { greatMax: anchor, goodMax: anchor * (1 + RULES.longOptionBreakevenGoodAboveAnchorPct / 100) }
      : null,
    rentPerYear: isNum(price)
      ? { greatMax: (rent.greatMax / 100) * price, noGoAbove: (rent.noGoAbove / 100) * price }
      : null,
  };
}

/** IV gate (beneath the <1yr box): IV pct > 80 needs a good-news catalyst and EV > 0. */
function ivGate({ ivPercentile, goodNewsCatalyst, evPositive }) {
  if (!isNum(ivPercentile)) return UNKNOWN;
  if (ivPercentile <= RULES.ivGatePercentile) return "clear";
  if (goodNewsCatalyst === true && evPositive === true) return "clear";
  if (goodNewsCatalyst === undefined || evPositive === undefined) return UNKNOWN;
  return LABELS.noTrade;
}

/** A quote older than the current session is stale. */
function isQuoteStale(quoteAsOf, now) {
  if (!quoteAsOf) return true;
  return marketDate(quoteAsOf) < currentSessionDate(now);
}

module.exports = {
  letterForPDouble,
  shortOptionGrade,
  longOptionGrade,
  rentPerYear,
  longOptionRows,
  ivGate,
  isQuoteStale,
};
