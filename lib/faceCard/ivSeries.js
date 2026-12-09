/**
 * Desk-owned IV series (spec §8 "IV discipline", Phase 6). One series
 * definition, printed wherever it's shown: config/deskOptions.json ivSeries.
 * Pure arithmetic on quoted data, never a judgment. Missing data → null.
 */
const CFG = require("../../config/deskOptions.json").ivSeries;

const DAY_MS = 86400000;
const isNum = (x) => typeof x === "number" && Number.isFinite(x);
const days = (fromYmd, toYmd) => Math.round((Date.parse(`${toYmd}T00:00:00Z`) - Date.parse(`${fromYmd}T00:00:00Z`)) / DAY_MS);

/** ATM IV per expiry for one quote date. rows: [{expiry, strike, type "C"|"P", iv}] */
function atmByExpiry(rows, underlying, quoteDate) {
  if (!isNum(underlying) || underlying <= 0) return [];
  const byExp = new Map();
  for (const r of rows) {
    if (!isNum(r.strike) || !isNum(r.iv) || r.iv <= 0 || !r.expiry) continue;
    if (!byExp.has(r.expiry)) byExp.set(r.expiry, []);
    byExp.get(r.expiry).push(r);
  }
  const out = [];
  for (const [expiry, list] of byExp) {
    const dte = days(quoteDate, expiry);
    if (dte <= 0) continue;
    let best = null;
    for (const r of list) {
      const gap = Math.abs(r.strike - underlying);
      if (best === null || gap < best) best = gap;
    }
    const atm = list.filter((r) => Math.abs(r.strike - underlying) === best);
    const ivs = ["C", "P"].map((t) => atm.find((r) => r.type === t)?.iv).filter(isNum);
    if (!ivs.length) continue;
    out.push({ expiry, dte, strike: atm[0].strike, iv: ivs.reduce((a, b) => a + b, 0) / ivs.length });
  }
  return out.sort((a, b) => a.dte - b.dte);
}

/** The day's target-days ATM IV (config ivSeries.targetDays), or null with the reason. */
function atmIv30(rows, underlying, quoteDate) {
  const target = CFG.targetDays;
  const atm = atmByExpiry(rows, underlying, quoteDate);
  const exact = atm.find((x) => x.dte === target);
  if (exact) return { iv: exact.iv, near: exact, far: exact, reason: null };
  const near = [...atm].reverse().find((x) => x.dte < target);
  const far = atm.find((x) => x.dte > target);
  if (!near || !far) return { iv: null, near: near || null, far: far || null, reason: "no expiries bracket the target days" };
  const w1 = near.iv * near.iv * near.dte;
  const w2 = far.iv * far.iv * far.dte;
  const w = w1 + ((w2 - w1) * (target - near.dte)) / (far.dte - near.dte);
  if (!(w > 0)) return { iv: null, near, far, reason: "interpolated variance not positive" };
  return { iv: Math.sqrt(w / target), near, far, reason: null };
}

/**
 * IV percentile of the observation on `date` against the prior observations.
 * series: [{date, iv}] (any order). Returns { pct, obs, reason }.
 */
function ivPercentile(series, date) {
  const sorted = series.filter((s) => isNum(s.iv) && s.date <= date).sort((a, b) => a.date.localeCompare(b.date));
  const today = sorted[sorted.length - 1];
  if (!today || today.date !== date) return { pct: null, obs: 0, reason: "no IV observation for that date" };
  const prior = sorted.slice(0, -1).slice(-CFG.percentileLookbackObs);
  if (prior.length < CFG.minHistoryObs) {
    return { pct: null, obs: prior.length, reason: `only ${prior.length} prior observations (needs ${CFG.minHistoryObs})` };
  }
  const below = prior.filter((s) => s.iv < today.iv).length;
  return { pct: (below / prior.length) * 100, obs: prior.length, reason: null };
}

module.exports = { atmByExpiry, atmIv30, ivPercentile, IV_SERIES: CFG };
