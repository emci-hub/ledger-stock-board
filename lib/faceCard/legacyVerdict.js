/**
 * Part 3 decision 1: the old ignore/watch/add/avoid verdict is a legacy label,
 * mapped once and printed in the record. It never acts as a second state system.
 */
const RULES = require("../../config/assessments.json");

function mapLegacyVerdict(verdict) {
  const key = String(verdict || "").trim().toLowerCase();
  if (!Object.prototype.hasOwnProperty.call(RULES.legacyVerdictMap, key)) return null;
  return { verdict: key, mappedTo: RULES.legacyVerdictMap[key], rule: RULES.legacyVerdictRule };
}

module.exports = { mapLegacyVerdict };
