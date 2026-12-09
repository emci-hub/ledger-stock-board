/**
 * Derived face-card values from one stored record (no judgment computed here).
 * Judgment inputs (case %, bands, P(double), odds) are read from the record;
 * this file only runs the arithmetic the spec defines. A FOUND record renders
 * no grades and no bands.
 */
const { STATE, STATES, UNKNOWN } = require("./constants");
const score = require("./score");
const options = require("./options");
const gates = require("./gates");

function computeCard(record, now) {
  if (!record || !STATES.includes(record.state)) {
    throw new Error("Record needs a canonical state.");
  }
  const nextGate = gates.nextGate(record.gates, now);
  const header = {
    ticker: record.ticker,
    state: record.state,
    tier: record.tier ?? null,
    boardRank: record.boardRank ?? UNKNOWN,
    nextGate: nextGate ? { ...nextGate, daysLeft: gates.daysUntil(nextGate.date, now) } : null,
  };
  if (record.state === STATE.FOUND) return { header, grades: null, bands: null, reversion: null };

  const a = record.assessment || {};
  const price = record.price?.value;
  const anchor = a.anchor;
  const bands = a.longTermBands;
  const total = score.gradeShares({ casePct: a.casePct, price, bands, notch: a.totalNotch });
  const longTerm = score.gradeShares({ casePct: a.casePct, price, bands, notch: a.longTermNotch });
  const shortOpt = options.shortOptionGrade(a.optionsUnder1yr || {}, now);
  const longOpt = options.longOptionGrade({ casePct: a.casePct, price, bands, ...(a.optionsOver1yr || {}) }, now);

  return {
    header,
    total: {
      ...total,
      casePct: a.casePct ?? null,
      pricePct: score.roundPct(score.pctVsAnchor(price, anchor)),
    },
    boxes: {
      longTerm: { ...longTerm, matchesTotal: longTerm.letter === total.letter || Boolean(longTerm.notch) },
      under1yr: { ...shortOpt, ivGate: options.ivGate(a.optionsUnder1yr?.iv || {}) },
      over1yr: { ...longOpt, rows: options.longOptionRows({ anchor, price }) },
    },
    bands,
    reversion: score.reversionLayer({ earningsPowerVerified: a.earningsPowerVerified, price, anchor }),
    expiry: gates.gradeExpiry({ issuedAt: record.assessedAt, gates: record.gates }, now),
  };
}

module.exports = { computeCard };
