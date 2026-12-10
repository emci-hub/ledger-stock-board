#!/usr/bin/env node
/**
 * Writes data/crowd-signal-samples.json: made-up SAMPLE tickets for the /signals preview
 * (dial CROWD_SIGNAL_SHOW_SAMPLES). They follow the core engine's ticket format
 * (crowd-data/crowd_data/core) so the page can be built and polished before real runs exist.
 *
 * Every ticket is marked sample: true. Origins stay "paper" / "backtest" so the page groups them the
 * same way real ones will be; the API adds sample: true and the page shows a SAMPLE banner.
 * Nothing here is real data. Never push this file to /api/signals/sync (validateRun refuses sample: true).
 *
 * Usage: node scripts/makeCrowdSignalSamples.js   (deterministic: same output every run)
 */
const fs = require("fs");
const path = require("path");

const OUT = path.join(__dirname, "..", "data", "crowd-signal-samples.json");
const AS_OF = "2026-12-08";
const MODEL = "counted-history-v1";
const FEE = 0.65 / 100; // per share, mirrors crowd-data config labels.fee_per_contract / contract_multiplier
const TARGET = 2.0;
const STOP = 0.5;

let seed = 7;
const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
let n = 0;
const id = () => `sample${String(++n).padStart(14, "0")}`;
const r2 = (v) => Math.round(v * 100) / 100;
const r4 = (v) => Math.round(v * 10000) / 10000;

// Trader's view for the preview (same math as crowd_data/core/checker.trader; made-up quotes, so made-up numbers).
const ncdf = (x) => { const t = 1 / (1 + 0.2316419 * Math.abs(x)); const d = 0.3989423 * Math.exp(-x * x / 2);
  const p = d * t * (0.3193815 + t * (-0.3565638 + t * (1.781478 + t * (-1.821256 + t * 1.330274)))); return x > 0 ? 1 - p : p; };
function trader(c, und) {
  const T = c.dte / 365, s = c.iv, d1 = (Math.log(und / c.strike) + s * s * T / 2) / (s * Math.sqrt(T));
  const pdf = Math.exp(-d1 * d1 / 2) / Math.sqrt(2 * Math.PI), em = und * s * Math.sqrt(T);
  const sp = ((c.ask - c.bid) / ((c.ask + c.bid) / 2)) * 100;
  return {
    delta: r4(c.type === "C" ? ncdf(d1) : ncdf(d1) - 1), theta_per_day: r2((-und * pdf * s / (2 * Math.sqrt(T)) / 365) * 100),
    vega_per_point: r2(und * pdf * Math.sqrt(T)), expected_move: r2(em), expected_move_pct: r2((em / und) * 100),
    expected_low: r2(und - em), expected_high: r2(und + em), open_interest: 1200 + Math.round(und * 7) % 900,
    volume: 150 + Math.round(und * 3) % 400, spread_badge: sp <= 5 ? "green" : sp <= 10 ? "amber" : "red",
  };
}

function checker(c, und) {
  const entry = c.ask + FEE;
  const be = c.type === "C" ? c.strike + entry : c.strike - entry;
  const mid = (c.bid + c.ask) / 2;
  const intrinsic = c.type === "C" ? Math.max(und - c.strike, 0) : Math.max(c.strike - und, 0);
  const tax = Math.max(c.ask - intrinsic, 0);
  return {
    entry_per_share: r4(entry), cost_per_contract: r2(entry * 100), max_loss: r2(entry * 100),
    breakeven_price: r4(be), move_needed_pct: r2((be / und - 1) * 100), spread_pct: r2(((c.ask - c.bid) / mid) * 100),
    intrinsic: r4(intrinsic), tax_per_share: r4(tax), tax_pct_of_premium: r2((tax / c.ask) * 100),
    tax_per_day: r4(tax / c.dte), target_value: r4(entry * TARGET), stop_value: r4(entry * STOP),
    trader: c.iv ? trader(c, und) : null,
  };
}

const PERS = {
  NVDA: { label: "Mover", daily_range_pct: 3.4, realized_move_pct: 2.6, implied_move_pct: 2.9, move_gap_pct: 0.3, iv: 0.46, iv_rank_pct: 38 },
  TSLA: { label: "Mover", daily_range_pct: 4.8, realized_move_pct: 3.9, implied_move_pct: 3.6, move_gap_pct: -0.3, iv: 0.58, iv_rank_pct: 61 },
  AAPL: { label: "Calm", daily_range_pct: 1.6, realized_move_pct: 1.1, implied_move_pct: 1.4, move_gap_pct: 0.3, iv: 0.24, iv_rank_pct: 22 },
  SPY: { label: "Calm", daily_range_pct: 0.9, realized_move_pct: 0.7, implied_move_pct: 0.9, move_gap_pct: 0.2, iv: 0.14, iv_rank_pct: 17 },
  QQQ: { label: "Calm", daily_range_pct: 1.2, realized_move_pct: 0.9, implied_move_pct: 1.1, move_gap_pct: 0.2, iv: 0.18, iv_rank_pct: 24 },
};

/* made-up daily closes ending at the sample close (own generator so other sample numbers stay the same) */
function walk(endDate, endClose, days, key) {
  let w = [...key].reduce((a, ch) => a + ch.charCodeAt(0), 11);
  const r = () => ((w = (w * 16807) % 2147483647) / 2147483647);
  const out = [];
  let p = endClose;
  const d = new Date(`${endDate}T12:00:00Z`);
  for (let i = 0; i < days; i++) {
    out.push({ date: d.toISOString().slice(0, 10), close: r2(p) });
    p = p / (1 + (r() - 0.5) * 0.05);
    do d.setUTCDate(d.getUTCDate() - 1); while (d.getUTCDay() === 0 || d.getUTCDay() === 6);
  }
  return { closes: out.reverse() };
}

function ticket(o) {
  const t = {
    schema: "crowd-signal-ticket/1", desk: "Crowd Signal", origin: o.origin || "paper", id: id(), sample: true,
    created_at: `${o.date}T23:05:00+00:00`, signal_date: o.date, ticker: o.ticker, tier: "FULL",
    strategy: o.strategy, direction: o.dir, specialist: o.spec, model_version: MODEL,
    underlying_close: o.und, personality: PERS[o.ticker] || null, paper_only: true,
    chart: o.date === AS_OF ? walk(o.date, o.und, 30, o.ticker) : undefined,
    call: o.contract ? (o.dir === "C" ? "CALL" : "PUT") : "NO TRADE",
    contract: o.contract ? { ...o.contract, quote_date: o.date, source: "sample" } : null,
    checker: o.contract ? checker(o.contract, o.und) : null,
    odds: o.odds, no_trade_reason: o.noTrade || null,
    judge: { picked: Boolean(o.picked), reason: o.reason, conflict: Boolean(o.conflict), conflict_with: [] },
    status: o.status || "open", outcome: o.outcome || null, note: o.note || null,
    closed_at: o.outcome ? `${(o.outcome.exit_date || o.date)}T23:10:00+00:00` : null,
    received_at: `${o.date}T23:12:00+00:00`,
  };
  if (t.origin === "paper" && (t.call === "CALL" || t.call === "PUT")) {
    // Sample risk tiers (cuts 15% / 20% double chance; High = lowest third). Every bet is also a YOLO bet.
    const d = Number(t.odds && t.odds.double);
    t.risk_tier = d >= 20 ? "Low" : d >= 15 ? "Medium" : "High";
    t.yolo = true;
  }
  if (o.origin === "backtest") {          // keep the file small: the page only needs odds + outcome for these
    for (const k of ["schema", "desk", "created_at", "tier", "model_version", "personality", "checker", "received_at", "closed_at", "note", "no_trade_reason"]) delete t[k];
    t.contract = { type: t.contract.type, dte: t.contract.dte };
    t.judge = { picked: t.judge.picked, reason: t.judge.reason, conflict: false };
  }
  return t;
}

const odds = (n, be, dbl, lose, exp, x2, x3, x5, basis = "strategy_direction", minCases = 30) => ({
  basis, n, enough: n >= minCases, breakeven: be, double: dbl, lose_most: lose, expected_profit_pct: exp,
  fire: { n, x2, x3, x5 },
});

const PICK = "highest expected profit after costs";
const SHADOW = "another ticket had higher expected profit (shadow trade)";
const BAR = "expected profit after costs not above the bar (shadow trade)";

/* ---- today's run ---- */
const today = [
  ticket({ date: AS_OF, ticker: "NVDA", und: 182.4, dir: "C", spec: "expiry_30_45", strategy: "cp_volume_breakout", picked: true, reason: PICK,
    contract: { expiry: "2027-01-15", strike: 190, type: "C", dte: 38, bid: 6.1, ask: 6.35, iv: 0.47 },
    odds: odds(142, 47.2, 21.8, 38.0, 8.4, 31.0, 12.7, 3.5) }),
  ticket({ date: AS_OF, ticker: "NVDA", und: 182.4, dir: "C", spec: "expiry_7_14", strategy: "cp_volume_breakout", reason: SHADOW,
    contract: { expiry: "2026-12-18", strike: 187.5, type: "C", dte: 10, bid: 2.05, ask: 2.18, iv: 0.49 },
    odds: odds(96, 38.5, 17.7, 52.1, 2.1, 26.0, 9.4, 2.1) }),
  ticket({ date: AS_OF, ticker: "TSLA", und: 418.5, dir: "P", spec: "expiry_7_14", strategy: "cp_put_call_extreme", picked: true, reason: PICK, conflict: true,
    contract: { expiry: "2026-12-18", strike: 400, type: "P", dte: 10, bid: 7.8, ask: 8.2, iv: 0.61 },
    odds: odds(64, 41.0, 20.3, 46.9, 5.2, 28.1, 10.9, 1.6) }),
  ticket({ date: AS_OF, ticker: "TSLA", und: 418.5, dir: "C", spec: "expiry_30_45", strategy: "cp_near_52w_high", reason: BAR, conflict: true,
    contract: { expiry: "2027-01-15", strike: 450, type: "C", dte: 38, bid: 14.2, ask: 14.9, iv: 0.57 },
    odds: odds(88, 36.4, 12.5, 44.3, -3.8, 19.3, 6.8, 1.1) }),
  ticket({ date: AS_OF, ticker: "AAPL", und: 241.2, dir: "C", spec: "expiry_30_45", strategy: "cp_post_earnings_drift", picked: true, reason: PICK,
    contract: { expiry: "2027-01-15", strike: 245, type: "C", dte: 38, bid: 5.4, ask: 5.55, iv: 0.25 },
    odds: odds(51, 52.9, 15.7, 29.4, 6.1, 23.5, 7.8, 0) }),
  ticket({ date: AS_OF, ticker: "SPY", und: 652.3, dir: "C", spec: "expiry_7_14", strategy: "cp_volume_breakout", reason: "too few past cases (22)",
    contract: { expiry: "2026-12-18", strike: 655, type: "C", dte: 10, bid: 3.1, ask: 3.14, iv: 0.14 },
    odds: odds(22, 45.5, 9.1, 40.9, 1.3, 13.6, 4.5, 0, "strategy") }),
  ticket({ date: AS_OF, ticker: "QQQ", und: 578.1, dir: "P", spec: "expiry_30_45", strategy: "cp_capitulation", reason: "no quoted contract 30-45 days out",
    noTrade: "no quoted contract 30-45 days out", odds: odds(73, 44.0, 13.7, 35.6, 1.9, 20.5, 5.5, 1.4) }),
];
for (const t of today) {
  const other = today.filter((o) => o.ticker === t.ticker && o.id !== t.id && o.call !== t.call && o.call !== "NO TRADE");
  if (t.judge.conflict) t.judge.conflict_with = other.map((o) => o.id);
}

/* ---- earlier paper days (closed, one reviewed) ---- */
const past = [];
const pastDays = ["2026-11-16", "2026-11-18", "2026-11-20", "2026-11-23", "2026-11-25", "2026-11-30", "2026-12-02", "2026-12-04"];
const names = [["NVDA", 176.2], ["TSLA", 402.8], ["AAPL", 236.9], ["SPY", 645.1], ["QQQ", 571.4]];
const strategies = ["cp_volume_breakout", "cp_near_52w_high", "cp_post_earnings_drift", "cp_capitulation", "cp_iv_spread", "cp_put_call_extreme"];
const results = [
  ["target", 98.7, 2.31], ["stop", -51.2, 0.49], ["timeout", 14.6, 1.42], ["target", 97.9, 2.85],
  ["stop", -50.4, 0.62], ["timeout", -22.8, 0.94], ["target", 98.2, 3.4], ["stop", -52.0, 0.51],
];
const notes = { 1: "Spread was wide at the open; next time wait 15 minutes.", 3: "Held it to 2x as planned. Ran to 2.85x after, that's the 🔥 line working." };
pastDays.forEach((d, i) => {
  const [tk, und] = names[i % names.length];
  const dir = i % 3 === 2 ? "P" : "C";
  const strike = Math.round((dir === "C" ? und * 1.03 : und * 0.97) / 5) * 5;
  const ask = r2(und * 0.022), bid = r2(ask * 0.96);
  const [result, ret, maxm] = results[i];
  const exit = new Date(Date.parse(`${d}T00:00:00Z`) + (3 + i) * 86400000).toISOString().slice(0, 10);
  past.push(ticket({ date: d, ticker: tk, und, dir, spec: i % 2 ? "expiry_7_14" : "expiry_30_45", strategy: strategies[i % strategies.length],
    picked: true, reason: PICK, contract: { expiry: "2027-01-15", strike, type: dir, dte: 30 + i, bid, ask, iv: 0.3 },
    odds: odds(60 + i * 9, 40 + i, 15 + (i % 4) * 2, 40 - i, 3 + (i % 3), 25, 9, 2),
    status: notes[i] ? "reviewed" : "closed", note: notes[i],
    outcome: { result, entry_date: d, entry_cost: r4(ask + FEE), exit_date: exit, exit_value: r4((ask + FEE) * (1 + ret / 100)), return_pct: ret, max_multiple_so_far: maxm } }));
  if (i % 2 === 0) {
    past.push(ticket({ date: d, ticker: tk, und, dir, spec: i % 2 ? "expiry_30_45" : "expiry_7_14", strategy: strategies[i % strategies.length],
      reason: SHADOW, contract: { expiry: "2026-12-18", strike, type: dir, dte: 10, bid: r2(bid / 2), ask: r2(ask / 2), iv: 0.32 },
      odds: odds(48 + i, 37, 14, 47, 1.1, 20, 6, 1), status: "closed",
      outcome: { result: i % 4 ? "stop" : "timeout", entry_date: d, return_pct: i % 4 ? -50.8 : 6.3, exit_date: exit, max_multiple_so_far: 1.1 } }));
  }
});
past.push(ticket({ date: "2026-11-27", ticker: "QQQ", und: 569.8, dir: "C", spec: "expiry_30_45", strategy: "cp_near_52w_high",
  reason: "no quoted contract 30-45 days out", noTrade: "no quoted contract 30-45 days out", odds: odds(70, 42, 12, 37, 0.8, 18, 5, 1),
  status: "closed", outcome: { result: "no_trade", underlying_move_pct: 1.8, through: "2026-12-04" } }));

/* ---- extra closed paper bets (shadow trades) so the live tier arena has something to rank ---- */
for (let i = 0; i < 36; i++) {
  const d = pastDays[i % pastDays.length];
  const [tk, und] = names[(i + 2) % names.length];
  const dir = i % 3 ? "C" : "P";
  const dbl = [24, 22, 18, 16, 12, 9][i % 6];
  const roll = rnd();
  const edge = dbl >= 20 ? 0.12 : dbl >= 15 ? 0.04 : -0.08;
  const result = roll < dbl / 100 + edge / 2 ? "target" : roll < 0.45 + edge ? "timeout" : "stop";
  const ret = result === "target" ? r2(96 + rnd() * 3) : result === "timeout" ? r2(-20 + rnd() * 60) : r2(-50 - rnd() * 3 - (rnd() < 0.25 ? 45 : 0));
  past.push(ticket({ date: d, ticker: tk, und, dir, spec: i % 2 ? "expiry_7_14" : "expiry_30_45", strategy: strategies[i % strategies.length],
    reason: SHADOW, contract: { expiry: "2027-01-15", strike: Math.round(und / 5) * 5, type: dir, dte: 20, bid: 3.0, ask: 3.15, iv: 0.3 },
    odds: odds(70, 40, dbl, 40, 1, 20, 6, 1), status: "closed",
    outcome: { result, entry_date: d, return_pct: ret, exit_date: d, max_multiple_so_far: result === "target" ? 2.2 : 0.9 } }));
}

/* ---- backtest history (feeds the track record and the honesty check) ---- */
const backtest = [];
for (let i = 0; i < 120; i++) {
  const be = Math.round(25 + rnd() * 50);           // stated "clears breakeven" chance, 25-75%
  const dbl = Math.round(5 + rnd() * 30);           // stated "doubles" chance, 5-35%
  const roll = rnd();
  const hitDouble = roll < (dbl + (rnd() - 0.5) * 6) / 100;
  const hitBe = hitDouble || roll < (be + (rnd() - 0.5) * 8) / 100;
  const ret = hitDouble ? r2(96 + rnd() * 3) : hitBe ? r2(4 + rnd() * 60) : r2(-50 - rnd() * 3 - (rnd() < 0.2 ? 25 : 0));
  const result = hitDouble ? "target" : hitBe ? "timeout" : "stop";
  const yr = 2019 + (i % 6);
  const d = `${yr}-${String(1 + (i % 12)).padStart(2, "0")}-${String(3 + (i % 24)).padStart(2, "0")}`;
  const [tk, und] = names[i % names.length];
  const dir = rnd() < 0.6 ? "C" : "P";
  backtest.push(ticket({ origin: "backtest", date: d, ticker: tk, und, dir, spec: i % 2 ? "expiry_7_14" : "expiry_30_45",
    strategy: strategies[i % strategies.length], picked: i % 5 !== 0, reason: i % 5 !== 0 ? PICK : SHADOW,
    contract: { expiry: d, strike: Math.round(und / 5) * 5, type: dir, dte: i % 2 ? 10 : 38, bid: 2.0, ask: 2.1, iv: 0.3 },
    odds: odds(80, be, dbl, 100 - be - 5, r2((be - 50) / 4), 25, 9, 2), status: "closed",
    outcome: { result, entry_date: d, return_pct: ret, exit_date: d, max_multiple_so_far: hitDouble ? r2(2 + rnd() * 2) : r2(0.4 + rnd()) } }));
}

/* ---- the "paused" look: same day, every pick turned into a shadow trade ---- */
const pauseReasons = ["5 losing picks in a row"];
const pausedToday = today.map((t) => (t.judge.picked
  ? { ...t, judge: { ...t.judge, picked: false, reason: `auto-paused: ${pauseReasons.join("; ")} (shadow trade until emci reviews)` } }
  : t));

const health = (paused) => ({
  ok: false, tickers_checked: 6,
  data_problems: { AMD: ["no option quotes for 2026-12-08 (sample)"] },
  pause: { paused, reasons: paused ? pauseReasons : [], losing_streak: paused ? 5 : 1, resume_after: null },
});
const run = (paused) => ({
  asOf: AS_OF, origin: "paper", modelVersion: MODEL, receivedAt: `${AS_OF}T23:12:00+00:00`,
  health: health(paused), tickets: today.length, updates: past.length,
});

const tierRow = (tier, n, win, avgWin, avgLoss, exp, t, streak, dd, wipe, verdict) => ({
  tier, n, win_rate: win, avg_win_pct: avgWin, avg_loss_pct: avgLoss, expectancy_pct: exp, std_pct: null, t,
  worst_losing_streak: streak, max_drawdown_pct: dd, lose_all_pct: wipe, verdict });
const spec = (name, job, test, tiers) => ({
  name, job, test, tickers: ["NVDA", "TSLA", "AAPL", "SPY", "QQQ"],
  odds_engine: { name: "counted_shrunk", why: "sample", scores: { ece_pct: 4.2, auc: 0.58, brier: 0.21 } },
  strategies: [{ strategy: "cp_near_52w_high", job: "Rides strength near the high", test: { n: 120, win_rate: 0.47, expectancy_pct: 3.4 } },
    { strategy: "cp_post_earnings_drift", job: "Follows the post-earnings move", test: { n: 64, win_rate: 0.5, expectancy_pct: 5.1 } }],
  risk_tiers: tiers,
});
const scoreboard = {
  schema: "crowd-signal-scoreboard/1", sample: true, settings_id: "sample", created_at: `${AS_OF}T23:00:00+00:00`, min_trades: 30,
  test_period: { from: "2023-12-01", to: "2025-11-30" },
  risk_tier_luck: { rows: 8, tier_rows: 8, prior_rows: 0, alpha: 0.05, t_bar: 2.73, min_trades: 30 },
  specialists: [
    spec("expiry_30_45", "Buys 30–45 day options on setups that tend to drift", { n: 412, win_rate: 0.46, avg_win_pct: 61.2, avg_loss_pct: -44.8, expectancy_pct: 2.6 }, [
      tierRow("Low", 138, 0.53, 58.4, -41.0, 7.8, 2.91, 6, -412.0, 4.3, "passes luck check"),
      tierRow("Medium", 141, 0.47, 60.1, -45.2, 3.1, 1.12, 8, -655.0, 7.8, "positive, could be luck"),
      tierRow("High", 133, 0.38, 72.5, -52.3, -4.2, -1.38, 13, -1420.0, 15.0, "not paying"),
      tierRow("YOLO", 498, 0.41, 64.0, -50.1, -6.5, -3.05, 17, -3210.0, 12.2, "not paying"),
    ]),
    spec("expiry_7_14", "Buys 7–14 day options for quick moves", { n: 286, win_rate: 0.39, avg_win_pct: 74.0, avg_loss_pct: -55.0, expectancy_pct: -1.8 }, [
      tierRow("Low", 91, 0.45, 66.0, -50.2, 1.2, 0.31, 9, -760.0, 9.9, "positive, could be luck"),
      tierRow("Medium", 98, 0.4, 70.3, -52.0, -2.0, -0.44, 11, -1105.0, 13.3, "not paying"),
      tierRow("High", 97, 0.31, 88.0, -60.4, -9.5, -2.02, 19, -2290.0, 24.7, "not paying"),
      tierRow("YOLO", 342, 0.36, 76.5, -57.9, -3.1, -1.12, 21, -2840.0, 18.4, "not paying"),
    ]),
  ],
};

const doc = {
  sample: true,
  note: "SAMPLE tickets for the /signals preview. Made up, not real data, never pushed. Rebuild: node scripts/makeCrowdSignalSamples.js",
  // Two looks for the same day; the earlier history is shared. The API joins today + history.
  looks: {
    normal: { run: run(false), today },
    paused: { run: run(true), today: pausedToday },
  },
  history: [...past, ...backtest],
  scoreboard,
};
fs.writeFileSync(OUT, `${JSON.stringify(doc)}\n`);
console.log(`wrote ${path.relative(process.cwd(), OUT)}: ${today.length} today + ${doc.history.length} history tickets`);
