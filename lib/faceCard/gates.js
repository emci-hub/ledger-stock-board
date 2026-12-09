/**
 * Dated gates, countdowns, sessions (spec §10.2, F7, F10).
 * Every function takes `now` (a Date or ms) — nothing reads the system clock.
 * Day counts and sessions use the market time zone and data/marketHolidays.json.
 */
const { RULES } = require("./constants");
const HOLIDAYS = require("../../data/marketHolidays.json");

const DAY_MS = 86400000;

function toDate(now) {
  const d = now instanceof Date ? now : new Date(now);
  if (Number.isNaN(d.getTime())) throw new Error("`now` must be a valid time.");
  return d;
}

/** YYYY-MM-DD and HH:MM of an instant, in the market time zone. */
function marketParts(now) {
  const fmt = new Intl.DateTimeFormat("en-CA", {
    timeZone: RULES.marketTimeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });
  const p = Object.fromEntries(fmt.formatToParts(toDate(now)).map((x) => [x.type, x.value]));
  return { date: `${p.year}-${p.month}-${p.day}`, time: `${p.hour}:${p.minute}` };
}

function marketDate(now) {
  return marketParts(now).date;
}

/** Whole calendar days between two YYYY-MM-DD dates. */
function dayDiff(fromYmd, toYmd) {
  return Math.round((Date.parse(`${toYmd}T00:00:00Z`) - Date.parse(`${fromYmd}T00:00:00Z`)) / DAY_MS);
}

function shiftYmd(ymd, days) {
  return new Date(Date.parse(`${ymd}T00:00:00Z`) + days * DAY_MS).toISOString().slice(0, 10);
}

function isTradingDay(ymd, holidays = HOLIDAYS) {
  const dow = new Date(`${ymd}T00:00:00Z`).getUTCDay();
  if (dow === 0 || dow === 6) return false;
  return !holidays.closed.includes(ymd);
}

/** The latest trading day whose open has passed at `now` (market time). */
function currentSessionDate(now, holidays = HOLIDAYS) {
  const { date, time } = marketParts(now);
  let d = time >= holidays.sessionOpen ? date : shiftYmd(date, -1);
  // Bounded walk back: weekends plus every listed holiday is the most it can skip.
  const maxSteps = holidays.closed.length + 7;
  for (let i = 0; i < maxSteps && !isTradingDay(d, holidays); i += 1) d = shiftYmd(d, -1);
  return d;
}

/**
 * The latest trading day whose close has passed at `now` (market time).
 * An end-of-day close is fresh until the next session closes.
 */
function lastClosedSessionDate(now, holidays = HOLIDAYS, closeTime = "16:00") {
  const { date, time } = marketParts(now);
  const todayClose = holidays.earlyClose13.includes(date) ? "13:00" : closeTime;
  let d = isTradingDay(date, holidays) && time >= todayClose ? date : shiftYmd(date, -1);
  const maxSteps = holidays.closed.length + 7;
  for (let i = 0; i < maxSteps && !isTradingDay(d, holidays); i += 1) d = shiftYmd(d, -1);
  return d;
}

/** Calendar-day countdown from `now` (market date) to a gate date. */
function daysUntil(gateYmd, now) {
  return dayDiff(marketDate(now), gateYmd);
}

/** First dated, not-yet-passed gate on or after today's market date. */
function nextGate(gates, now) {
  const today = marketDate(now);
  return (
    [...(gates || [])]
      .filter((g) => typeof g?.date === "string" && g.date >= today && g.passed !== true)
      .sort((a, b) => a.date.localeCompare(b.date))[0] || null
  );
}

/**
 * A grade expires at the next gate after it was issued; it is never carried across.
 * Returns { gate, daysLeft, expired, label }.
 */
function gradeExpiry({ issuedAt, gates }, now) {
  const issued = marketDate(issuedAt);
  const gate = nextGate(gates, issuedAt);
  if (!gate) return { gate: null, daysLeft: null, expired: false, label: null };
  const today = marketDate(now);
  return {
    gate,
    daysLeft: dayDiff(today, gate.date),
    expired: today > gate.date && issued <= gate.date,
    label: `expires at the ${gate.name} gate`,
  };
}

module.exports = {
  marketParts,
  marketDate,
  isTradingDay,
  currentSessionDate,
  lastClosedSessionDate,
  daysUntil,
  nextGate,
  gradeExpiry,
};
