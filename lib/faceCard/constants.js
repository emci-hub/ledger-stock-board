/**
 * Stock Desk canonical names (handoff ground rule 1) and the face-card rules.
 * Names are copied character-for-character from docs/stock-desk-handoff.md.
 * Numbers live in config/faceCard.json; this file only freezes and re-exports them.
 */
const RULES = require("../../config/faceCard.json");

function deepFreeze(o) {
  if (o && typeof o === "object") {
    Object.values(o).forEach(deepFreeze);
    Object.freeze(o);
  }
  return o;
}

const STATE = deepFreeze({ FOUND: "FOUND", ASSESSING: "ASSESSING", WATCHING: "WATCHING", RESOLVED: "RESOLVED" });
const STATES = deepFreeze(Object.values(STATE));
const TIERS = deepFreeze(["STRONG PASS", "PASS", "YELLOW", "SOFT FAIL", "HARD FAIL"]);
const PLAY_TYPES = deepFreeze(["LONG HOLD", "SWING", "LEAP", "PASS"]);
const BOXES = deepFreeze({
  LONG_TERM_STOCK: "LONG-TERM STOCK",
  OPTIONS_UNDER_1YR: "OPTIONS < 1 YR",
  OPTIONS_OVER_1YR: "OPTIONS > 1 YR",
});
const ROWS = deepFreeze({ GREAT: "GREAT", GOOD: "GOOD", NO_GO: "NO-GO" });
const BASIS = deepFreeze({ REAL: "REAL", PROJECTED: "PROJECTED" });
const UNKNOWN = "unknown";
const UNVERIFIED = "UNVERIFIED";

const LABELS = deepFreeze({
  belowZone: "below zone — re-assessment due",
  unpriced: "grade set at quote",
  stale: "Stale",
  moonshot: "moonshot",
  noTrade: "NO TRADE",
});

/** Rule R7: the method version is stored once, here (via config), never typed by hand. */
const METHOD_VERSION = RULES.methodVersion;

module.exports = {
  RULES: deepFreeze(RULES),
  STATE,
  STATES,
  TIERS,
  PLAY_TYPES,
  BOXES,
  ROWS,
  BASIS,
  UNKNOWN,
  UNVERIFIED,
  LABELS,
  METHOD_VERSION,
};
