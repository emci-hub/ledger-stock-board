/**
 * Pick chart view for /signals (docs/plans/signals-chart/PLAN.md). Pure functions over one stored
 * ticket: nothing is fetched, guessed or AI-written. Dial: config/signalsChart.json `enabled` or env
 * CROWD_SIGNAL_CHART (default off). The implied-move wedge has its own sub-dial.
 *
 * - zones: at-expiry contract arithmetic only (strike, breakeven from the ticket's checker, and the
 *   price where the option is worth `doublesMultiple` x the entry at expiry).
 * - scenarios: the counted odds the ticket already carries. Good = double, Bad = lose_most,
 *   Messy = 100 - both. No odds (n = 0) = no scenarios.
 * - cone: close x IV x sqrt(days / 365), the move the options market prices in (sub-dial).
 * - modifiers, pros, cons: rule sentences from ticket fields, thresholds from config.
 * Missing input leaves its piece out (rule 1: never a placeholder number).
 */
"use strict";

const CFG = require("../config/signalsChart.json");
const GLOSSARY = require("../public/glossary.js");   // the one shared glossary: setup descriptions live there

const ON = new Set(["1", "true", "yes", "on"]);
const isNum = (v) => typeof v === "number" && Number.isFinite(v);
const r2 = (v) => Math.round(v * 100) / 100;
const r1 = (v) => Math.round(v * 10) / 10;
const money = (v) => `$${v.toFixed(2)}`;
const pct0 = (v) => `${Math.round(v)}%`;
const envOn = (env, key) => ON.has(String(env[key] || "").trim().toLowerCase());

function chartOn(env = process.env, cfg = CFG) {
  return cfg.enabled === true || envOn(env, cfg.envDial);
}
function coneOn(env = process.env, cfg = CFG) {
  return cfg.impliedCone === true || envOn(env, cfg.impliedConeEnvDial);
}

function fmtDay(ymd) {
  const t = new Date(`${ymd}T12:00:00Z`);
  return Number.isNaN(t.getTime()) ? String(ymd) : t.toLocaleDateString("en-US", { timeZone: "UTC", month: "short", day: "numeric" });
}

/** At-expiry price levels for a long call or put. Null when the contract or checker is missing. */
function zones(t, cfg = CFG) {
  const c = t.contract || {};
  const k = t.checker || {};
  if (!isNum(c.strike) || !isNum(k.entry_per_share) || !isNum(k.breakeven_price) || (c.type !== "C" && c.type !== "P")) return null;
  const call = c.type === "C";
  const m = cfg.doublesMultiple;
  return {
    side: call ? "call" : "put",
    strike: c.strike,
    breakeven: r2(k.breakeven_price),
    doubles: r2(call ? c.strike + m * k.entry_per_share : c.strike - m * k.entry_per_share),
    expiry: c.expiry || null,
  };
}

/** Good / messy / bad from the counted odds. They add to 100. */
function scenarios(odds) {
  const o = odds || {};
  if (!o.n || !isNum(o.double) || !isNum(o.lose_most)) return null;
  return [
    { key: "good", chance: r1(o.double) },
    { key: "messy", chance: r1(Math.max(0, 100 - o.double - o.lose_most)) },
    { key: "bad", chance: r1(o.lose_most) },
  ];
}

/** ±1 sigma move to expiry the options market prices in. */
function cone(t) {
  const c = t.contract || {};
  const iv = isNum(c.iv) ? c.iv : t.personality && isNum(t.personality.iv) ? t.personality.iv : null;
  const close = t.underlying_close;
  if (!isNum(iv) || !isNum(close) || !isNum(c.dte) || c.dte <= 0 || iv <= 0) return null;
  const move = close * iv * Math.sqrt(c.dte / 365);
  return { low: r2(close - move), high: r2(close + move), movePct: r1((move / close) * 100), iv };
}

function closes(t) {
  const cl = t.chart && Array.isArray(t.chart.closes) ? t.chart.closes : [];
  return cl.filter((r) => r && /^\d{4}-\d{2}-\d{2}$/.test(String(r.date)) && isNum(r.close));
}

function modifiers(t, cfg = CFG) {
  const out = [];
  const o = t.odds || {};
  const p = t.personality || {};
  const k = t.checker || {};
  const c = t.contract || {};
  const what = GLOSSARY.setups[t.strategy];
  if (t.strategy) out.push({ sign: "+", tag: "REAL", title: "setup", strategy: t.strategy,
    text: `${what ? what.charAt(0).toLowerCase() + what.slice(1) : "this setup fired"} on ${fmtDay(t.signal_date)}` });
  if (o.n) out.push({ sign: isNum(o.expected_profit_pct) && o.expected_profit_pct > 0 ? "+" : "−", tag: "COUNTED", title: "Track record",
    text: `${o.n} past look-alike cases (${o.basis === "strategy_direction" ? "same setup, same direction" : o.basis === "strategy" ? "same setup, up or down" : "every setup with this end date"})${o.enough ? "" : ", too few to trust"}` });
  else out.push({ sign: "−", tag: "COUNTED", title: "Track record", text: "no past cases yet, so no odds" });
  if (p.label && isNum(p.implied_move_pct) && isNum(p.realized_move_pct)) {
    const dear = p.implied_move_pct > p.realized_move_pct;
    out.push({ sign: dear ? "−" : "+", tag: "MARKET", title: p.label,
      text: `${p.label === "Mover" ? "big daily swings" : "small daily swings"}. Option prices expect ${p.implied_move_pct}% moves a day, it really moves ${p.realized_move_pct}% (${dear ? "so you pay a bit extra" : "so the bet is cheap for its moves"})${isNum(p.iv_rank_pct) ? `. Option prices sit at ${pct0(p.iv_rank_pct)} of their past-year range` : ""}` });
  }
  if (t.risk_tier) out.push({ sign: "•", tag: "COUNTED", title: `${t.risk_tier} risk`, text: "set by how often past look-alikes doubled compared with other setups" });
  if (t.judge && t.judge.conflict) out.push({ sign: "−", tag: "REAL", title: "Conflict", text: "another expiry specialist pointed the other way" });
  if (isNum(k.spread_pct) && k.spread_pct >= cfg.cons.wideSpreadPct)
    out.push({ sign: "−", tag: "DATA", title: "Big buy/sell gap", text: `${k.spread_pct.toFixed(1)}% between the buy and sell price, so the pretend fill may be too kind` });
  if (c.quote_date && t.signal_date) {
    const days = (Date.parse(`${t.signal_date}T00:00:00Z`) - Date.parse(`${c.quote_date}T00:00:00Z`)) / 86400000;
    if (days >= cfg.cons.oldQuoteDays) out.push({ sign: "−", tag: "DATA", title: "Old price", text: `the option price is from ${fmtDay(c.quote_date)}` });
  }
  return out;
}

function prosCons(t, verdict, cfg = CFG) {
  const o = t.odds || {};
  const k = t.checker || {};
  const c = t.contract || {};
  const pros = [];
  const cons = [];
  if (isNum(o.expected_profit_pct) && o.expected_profit_pct > 0 && o.n)
    pros.push({ icon: "📈", text: `Past cases like this made +${o.expected_profit_pct.toFixed(1)}% on average after costs` });
  if (isNum(o.double) && o.n && o.double >= cfg.pros.minDoubleChancePct)
    pros.push({ icon: "🎯", text: `Doubled in ${pct0(o.double)} of ${o.n} past cases` });
  if (isNum(k.spread_pct) && k.spread_pct <= cfg.pros.maxSpreadPct)
    pros.push({ icon: "💧", text: `Small buy/sell gap (${k.spread_pct.toFixed(1)}%), cheap to get in and out` });
  if (isNum(k.cost_per_contract)) pros.push({ icon: "🛑", text: `Most it can lose is the ticket: ${money(k.cost_per_contract)}` });

  if (isNum(k.move_needed_pct) && isNum(k.breakeven_price) && c.expiry)
    cons.push({ icon: "📏", text: `Needs ${t.ticker} ${k.move_needed_pct >= 0 ? "up" : "down"} ${Math.abs(k.move_needed_pct).toFixed(1)}% to ${money(k.breakeven_price)} by ${fmtDay(c.expiry)} just to break even` });
  if (isNum(o.expected_profit_pct) && o.expected_profit_pct <= 0 && o.n)
    cons.push({ icon: "📉", text: `Past cases like this averaged ${o.expected_profit_pct.toFixed(1)}% after costs` });
  if (isNum(o.lose_most) && o.n && o.lose_most >= cfg.cons.minLoseMostPct)
    cons.push({ icon: "💸", text: `Lost most of the bet in ${pct0(o.lose_most)} of past cases` });
  if (o.n && !o.enough) cons.push({ icon: "🫥", text: `Only ${o.n} past cases, too few to trust the odds` });
  if (isNum(k.tax_pct_of_premium) && isNum(k.tax_per_day) && k.tax_pct_of_premium >= cfg.cons.minTimeValuePctOfPremium)
    cons.push({ icon: "⏳", text: `Melts about ${money(k.tax_per_day * 100)} a day while it waits` });
  cons.push(verdict === cfg.passVerdict
    ? { icon: "🧪", text: "Beat luck in practice years, but the live pretend-money test is still running" }
    : { icon: "🧪", text: "Pretend-money test says NOT YET: this isn't proven to work" });
  return { pros, cons };
}

/** Tier verdict for a ticket from the pushed scoreboard (test years). Null when none. */
function verdictFor(t, scoreboard) {
  const sp = ((scoreboard && scoreboard.specialists) || []).find((x) => x && x.name === t.specialist);
  const row = ((sp && sp.risk_tiers) || []).find((r) => r && r.tier === t.risk_tier);
  return (row && row.verdict) || null;
}

/** The view block the page draws. Null for NO TRADE tickets. */
function view(t, { scoreboard = null, env = process.env, cfg = CFG } = {}) {
  if (!t || (t.call !== "CALL" && t.call !== "PUT")) return null;
  const verdict = verdictFor(t, scoreboard);
  return {
    closes: closes(t),
    now: isNum(t.underlying_close) ? { date: t.signal_date, close: t.underlying_close } : null,
    zones: zones(t, cfg),
    scenarios: scenarios(t.odds),
    cone: coneOn(env, cfg) ? cone(t) : null,
    verdict,
    modifiers: modifiers(t, cfg),
    ...prosCons(t, verdict, cfg),
  };
}

module.exports = { chartOn, coneOn, zones, scenarios, cone, closes, modifiers, prosCons, verdictFor, view, CFG };
