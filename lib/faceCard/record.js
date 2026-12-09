/**
 * Assessment record (Phase 1: JSON files only, no tables).
 * The card refuses to render odds with no record behind them: any state past
 * FOUND needs an author and an assessedAt time (spec §10, judgment provenance).
 */
const { STATES, STATE, TIERS, ROWS, BASIS } = require("./constants");

const TICKER_RE = /^[A-Z][A-Z0-9.-]{0,9}$/;
const AUTHOR_RE = /^(owner|agent:[A-Za-z0-9_-]+@method-v[0-9.]+)$/;

const isNum = (x) => typeof x === "number" && Number.isFinite(x);
const isIso = (x) => typeof x === "string" && !Number.isNaN(Date.parse(x));
const isYmd = (x) => typeof x === "string" && /^\d{4}-\d{2}-\d{2}$/.test(x);

function normalizeTicker(raw) {
  const t = String(raw || "").trim().toUpperCase();
  return TICKER_RE.test(t) ? t : null;
}

/** Returns a list of problems; empty list = valid. */
function validateRecord(rec) {
  const errors = [];
  const need = (cond, msg) => {
    if (!cond) errors.push(msg);
  };
  if (!rec || typeof rec !== "object") return ["record must be an object"];

  need(normalizeTicker(rec.ticker) === rec.ticker, "ticker must be upper-case letters/digits");
  need(STATES.includes(rec.state), `state must be one of ${STATES.join(" / ")}`);
  if (rec.tier != null) need(TIERS.includes(rec.tier), `tier must be one of ${TIERS.join(" / ")}`);
  for (const g of rec.gates || []) {
    need(typeof g?.name === "string" && g.name, "every gate needs a name");
    need(g?.date === null || isYmd(g?.date), `gate ${g?.name || "?"} date must be YYYY-MM-DD or null`);
  }

  if (rec.state === STATE.FOUND) return errors;

  // Past FOUND: odds are on the card, so the record behind them must exist.
  need(AUTHOR_RE.test(String(rec.author || "")), "author must be 'owner' or 'agent:<name>@method-<version>'");
  need(isIso(rec.assessedAt), "assessedAt must be an ISO time");
  need(rec.price && (rec.price.value === null || isNum(rec.price.value)), "price.value must be a number or null");
  if (rec.price?.value != null) need(isIso(rec.price.asOf), "price.asOf must be an ISO time");

  const a = rec.assessment;
  need(a && typeof a === "object", "assessment is required past FOUND");
  if (a) {
    need(a.casePct === null || isNum(a.casePct), "assessment.casePct must be a number or null");
    need(a.anchor === null || isNum(a.anchor), "assessment.anchor must be a number or null");
    const b = a.longTermBands;
    if (b != null) {
      need(isNum(b?.[ROWS.GREAT]?.high) && isNum(b?.[ROWS.GOOD]?.high) && isNum(b?.[ROWS.NO_GO]?.low),
        "longTermBands needs GREAT.high, GOOD.high and NO-GO.low");
    }
  }

  const basisOk = (x) => x == null || Object.values(BASIS).includes(x) || /UNVERIFIED/.test(String(x));
  for (const p of rec.display?.pros || []) need(basisOk(p.basis), `pro "${p.text}" needs a REAL / PROJECTED basis`);
  for (const c of rec.display?.cons || []) {
    need(typeof c.chance === "string" && typeof c.dip === "string", `con "${c.text}" needs a chance and a price dip`);
  }
  return errors;
}

module.exports = { validateRecord, normalizeTicker };
