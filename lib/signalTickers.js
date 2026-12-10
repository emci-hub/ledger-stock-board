/**
 * Crowd Signal "Every stock we watch" (dial CROWD_SIGNAL_TICKERS, config/signalsTickers.json, default off).
 *
 * Joins what the research PC pushed: the run's health.checked (status + how close each setup came) and the
 * scoreboard's ticker_stats (backtest per ticker x setup x expiry). Paper results are counted from stored
 * outcomes only, the same way as the track record. Nothing here estimates or fills a number: a missing input
 * stays null and the page prints "unknown".
 */
const CFG = require("../config/signalsTickers.json");

const ON = new Set(["1", "true", "yes", "on"]);
const envOn = (env, name) => Boolean(name) && ON.has(String(env[name] || "").trim().toLowerCase());
function tickersOn(env = process.env, cfg = CFG) {
  return cfg.enabled === true || envOn(env, cfg.envDial);
}

const round2 = (x) => Math.round(x * 100) / 100;
const isBet = (t) => t && (t.call === "CALL" || t.call === "PUT");
const retOf = (t) => (t && t.outcome && Number.isFinite(t.outcome.return_pct) ? t.outcome.return_pct : null);

/** Paper results from stored outcomes: picked bets and every bet (shadow included), kept apart. */
function paper(tickets) {
  const out = { picks: 0, open: 0, closed: 0, wins: 0, doubled: 0, avgReturnPct: null, shadowClosed: 0, shadowAvgReturnPct: null };
  const main = [];
  const shadow = [];
  for (const t of tickets) {
    if (!isBet(t)) continue;
    const picked = Boolean(t.judge && t.judge.picked);
    const r = retOf(t);
    if (picked) {
      out.picks += 1;
      if (t.status === "open") out.open += 1;
    }
    if (r == null) continue;
    if (picked) {
      out.closed += 1; main.push(r);
      if (r > 0) out.wins += 1;
      if (t.outcome.result === "target") out.doubled += 1;
    } else {
      out.shadowClosed += 1; shadow.push(r);
    }
  }
  const avg = (a) => (a.length ? round2(a.reduce((x, y) => x + y, 0) / a.length) : null);
  out.avgReturnPct = avg(main);
  out.shadowAvgReturnPct = avg(shadow);
  return out;
}

function groupBy(list, key) {
  const m = new Map();
  for (const x of list) {
    const k = key(x);
    if (!m.has(k)) m.set(k, []);
    m.get(k).push(x);
  }
  return m;
}

/** Status of one ticker in the latest run. checked wins; else what the run's other fields prove. */
function statusOf(ticker, run, todays) {
  const h = (run && run.health) || {};
  const c = h.checked && h.checked[ticker];
  if (c) return { status: c.status, problems: c.problems || null, picked: c.picked || null, readings: c.setups || [] };
  const probs = h.data_problems && h.data_problems[ticker];
  if (probs) return { status: "data_problem", problems: [].concat(probs), picked: null, readings: [] };
  const ts = todays.filter((t) => t.ticker === ticker);
  if (ts.length) {
    const p = ts.find((t) => t.judge && t.judge.picked);
    return { status: "signal", problems: null, readings: [],
      picked: p ? { call: p.call, strategy: p.strategy, specialist: p.specialist, id: p.id } : null };
  }
  // Older runs (dial off on the PC) don't list every stock they checked: say so, never guess "sat out".
  return { status: h.checked ? "not_checked" : "unknown", problems: null, picked: null, readings: [] };
}

/** The list: one row per ticker seen in the run, the backtest stats or stored tickets. */
function board({ run, tickets = [], scoreboard = null, cfg = CFG }) {
  const asOf = run && run.asOf;
  const origin = (run && run.origin) || "paper";
  const todays = asOf ? tickets.filter((t) => t.signal_date === asOf && (t.origin || "paper") === origin) : [];
  const stats = (scoreboard && scoreboard.ticker_stats) || null;
  const h = (run && run.health) || {};
  const names = new Set([...Object.keys(h.checked || {}), ...Object.keys(h.data_problems || {}),
    ...Object.keys((stats && stats.totals) || {}), ...tickets.map((t) => t.ticker)]);
  const byTicker = groupBy(tickets.filter((t) => (t.origin || "paper") === "paper"), (t) => t.ticker);
  const rows = [...names].sort().map((tk) => {
    const s = statusOf(tk, run, todays);
    const past = (stats && stats.totals && stats.totals[tk]) || null;
    return { ticker: tk, status: s.status, problems: s.problems, picked: s.picked,
      signals: todays.filter((t) => t.ticker === tk && isBet(t)).length,
      past: past ? { cases: past.cases, closed: past.closed, doubledPct: past.doubled_pct, winPct: past.win_pct,
        avgReturnPct: past.avg_return_pct } : null,
      paper: paper(byTicker.get(tk) || []) };
  });
  const counts = rows.reduce((a, r) => ({ ...a, [r.status]: (a[r.status] || 0) + 1 }), {});
  return { asOf: asOf || null, minCases: stats ? stats.min_cases : cfg.minCases, statsUntil: stats ? stats.until : null,
    hasChecked: Boolean(h.checked), hasStats: Boolean(stats), counts, rows };
}

/** One ticker: status, each setup's reading beside its backtest rows and live paper, recent tickets, latest pick. */
function detail(ticker, { run, tickets = [], scoreboard = null, cfg = CFG }) {
  const tk = String(ticker || "").toUpperCase();
  const all = tickets.filter((t) => t.ticker === tk);
  const asOf = run && run.asOf;
  const todays = asOf ? tickets.filter((t) => t.signal_date === asOf) : [];
  const s = statusOf(tk, run, todays);
  const stats = (scoreboard && scoreboard.ticker_stats) || null;
  const rows = stats ? stats.rows.filter((r) => r.ticker === tk) : [];
  const live = groupBy(all.filter((t) => (t.origin || "paper") === "paper"), (t) => t.strategy || "unknown");
  const names = new Set([...s.readings.map((r) => r.setup), ...rows.map((r) => r.strategy), ...live.keys()]);
  const readingOf = new Map(s.readings.map((r) => [r.setup, r]));
  const setups = [...names].map((name) => ({
    setup: name,
    reading: readingOf.get(name) || null,
    trial: Boolean((readingOf.get(name) || {}).trial || rows.some((r) => r.strategy === name && r.trial)),
    backtest: rows.filter((r) => r.strategy === name).map((r) => ({ bucket: r.bucket, cases: r.cases, closed: r.closed,
      doubledPct: r.doubled_pct, winPct: r.win_pct, avgReturnPct: r.avg_return_pct, first: r.first, last: r.last,
      enough: r.closed >= ((stats && stats.min_cases) || cfg.minCases) })),
    paper: paper(live.get(name) || []),
  }));
  const picks = all.filter((t) => isBet(t) && t.judge && t.judge.picked)
    .sort((a, b) => String(b.signal_date).localeCompare(String(a.signal_date)));
  const recent = [...all].sort((a, b) => String(b.signal_date).localeCompare(String(a.signal_date)))
    .slice(0, cfg.recentTickets)
    .map((t) => ({ id: t.id, date: t.signal_date, call: t.call, strategy: t.strategy, specialist: t.specialist,
      picked: Boolean(t.judge && t.judge.picked), trial: Boolean(t.trial), status: t.status,
      result: t.outcome ? t.outcome.result || null : null, returnPct: retOf(t) }));
  const past = stats && stats.totals && stats.totals[tk];
  return { ticker: tk, asOf: asOf || null, status: s.status, problems: s.problems, picked: s.picked,
    minCases: stats ? stats.min_cases : cfg.minCases, statsUntil: stats ? stats.until : null,
    past: past ? { cases: past.cases, closed: past.closed, doubledPct: past.doubled_pct, winPct: past.win_pct,
      avgReturnPct: past.avg_return_pct } : null,
    paper: paper(all.filter((t) => (t.origin || "paper") === "paper")),
    setups, recent, latestPick: picks[0] || null, known: names.size > 0 || all.length > 0 || ["signal", "sat_out", "data_problem"].includes(s.status) };
}

/* ---------- SAMPLE preview only (dial CROWD_SIGNAL_SHOW_SAMPLES): made-up rows, tagged sample ---------- */
function hash(str) {
  let h = 2166136261;
  for (const ch of str) { h ^= ch.charCodeAt(0); h = Math.imul(h, 16777619); }
  return (h >>> 0) / 4294967295;
}
const SAMPLE_SAT_OUT = ["MSFT", "AMZN", "META", "AVGO", "MU"];
const SAMPLE_SETUPS = ["cp_near_52w_high", "cp_capitulation", "cp_post_earnings_drift", "cp_pre_earnings_runup",
  "cp_iv_spread", "cp_put_call_extreme"];

function sampleReadings(tk, fired) {
  const r = (k) => hash(tk + k);
  return SAMPLE_SETUPS.map((name) => {
    if (name === "cp_put_call_extreme") return { setup: name, fired: false, trial: false, value: null, trigger: null, unit: null,
      better: "higher", off: "no option volume in the data (free data has it for SPY/QQQ/IWM only)" };
    if (name === "cp_capitulation" && r(name) < 0.5) return { setup: name, fired: false, trial: false, value: null, trigger: null,
      unit: null, better: "higher", off: "not in an uptrend (below its 200-day average)" };
    if (name === "cp_capitulation") return { setup: name, fired: fired.has(name), trial: false,
      value: Math.round(r(name) * 250) / 100, trigger: 3, unit: "x a normal day's range, dropped in 3 days", better: "higher", off: null };
    if (name === "cp_near_52w_high") return { setup: name, fired: fired.has(name), trial: false,
      value: Math.round(r(name) * 400) / 10, trigger: 2, unit: "% below the year's high", better: "lower", off: null };
    if (name === "cp_iv_spread") return { setup: name, fired: fired.has(name), trial: false,
      value: fired.has(name) ? 2.3 : Math.round(r(name) * 190) / 100, trigger: 2, unit: "how unusual (z), either way", better: "higher", off: null };
    return { setup: name, fired: fired.has(name), trial: false, value: null, trigger: null, unit: null, better: "higher",
      off: name.includes("earnings") ? "no upcoming report date in the data" : null };
  });
}

/** Adds a made-up checked block and ticker_stats to the sample run/scoreboard. Never stored. */
function sampleInputs(run, tickets, scoreboard) {
  const r2 = { ...run, health: { ...(run && run.health) } };
  const todays = tickets.filter((t) => run && t.signal_date === run.asOf);
  const checked = {};
  const names = new Set([...tickets.map((t) => t.ticker), ...SAMPLE_SAT_OUT]);
  for (const tk of names) {
    const mine = todays.filter((t) => t.ticker === tk);
    if (r2.health.data_problems && r2.health.data_problems[tk]) continue;
    const p = mine.find((t) => t.judge && t.judge.picked);
    checked[tk] = { status: mine.length ? "signal" : "sat_out", setups: sampleReadings(tk, new Set(mine.map((t) => t.strategy))),
      ...(p ? { picked: { call: p.call, strategy: p.strategy, specialist: p.specialist, id: p.id } } : {}) };
  }
  for (const tk of Object.keys(r2.health.data_problems || {})) checked[tk] = { status: "data_problem",
    problems: [].concat(r2.health.data_problems[tk]), setups: [] };
  r2.health.checked = checked;
  r2.health.tickers_checked = Object.keys(checked).length;
  const rows = [];
  const totals = {};
  for (const tk of [...names, ...Object.keys(r2.health.data_problems || {})]) {
    if (r2.health.data_problems && r2.health.data_problems[tk]) continue;
    let cases = 0; let closed = 0; let dbl = 0; let wins = 0; let sum = 0;
    for (const s of SAMPLE_SETUPS.slice(0, 5)) {
      for (const b of ["dte_7_14", "dte_30_45"]) {
        const x = hash(tk + s + b);
        const n = Math.round(x * 40);
        if (!n) continue;
        const c = Math.max(0, n - Math.round(x * 6));
        const d = Math.round(c * x * 0.3);
        const w = Math.round(c * (0.3 + x * 0.25));
        const avg = Math.round((x - 0.55) * 4000) / 100;
        rows.push({ ticker: tk, strategy: s, bucket: b, cases: n, closed: c, doubled_pct: c ? Math.round((d / c) * 1000) / 10 : null,
          win_pct: c ? Math.round((w / c) * 1000) / 10 : null, avg_return_pct: c ? avg : null, first: "2019-03-01", last: "2025-11-20", trial: false });
        cases += n; closed += c; dbl += d; wins += w; sum += avg * c;
      }
    }
    totals[tk] = { cases, closed, doubled_pct: closed ? Math.round((dbl / closed) * 1000) / 10 : null,
      win_pct: closed ? Math.round((wins / closed) * 1000) / 10 : null, avg_return_pct: closed ? Math.round((sum / closed) * 100) / 100 : null };
  }
  const sb = { ...(scoreboard || {}), sample: true, ticker_stats: { until: "2025-12-01", min_cases: CFG.minCases, rows, totals } };
  return { run: r2, scoreboard: sb };
}

module.exports = { CFG, tickersOn, board, detail, paper, sampleInputs };
