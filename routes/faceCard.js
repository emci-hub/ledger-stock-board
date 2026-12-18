/**
 * Face-card routes (Stock Desk chunk 1c). Both sit behind the site gate.
 *   GET /stock, /stock/:ticker  the stock page (picker, or events + the card)
 *   GET /api/card/:ticker   the card's data, computed from one stored record
 *
 * Records come from config.recordsDir. Dial FACE_CARD_SHOW_FIXTURES=1 (default
 * off) also serves the locked test fixtures, clearly marked SAMPLE and computed
 * at their pinned time, so the owner can see the card before real records exist.
 */
const fs = require("fs");
const path = require("path");
const express = require("express");

const { RULES, METHOD_VERSION, STATE, LABELS, UNKNOWN } = require("../lib/faceCard/constants");
const { computeCard } = require("../lib/faceCard/card");
const { validateRecord, normalizeTicker } = require("../lib/faceCard/record");
const { roundPct, roundWhole } = require("../lib/faceCard/score");
const { currentSessionDate, lastClosedSessionDate, marketDate, marketParts } = require("../lib/faceCard/gates");
const { getLiveRecord } = require("../services/assessments");
const deskPrices = require("../services/deskPrices");
const PRICE_RULES = require("../config/deskPrices.json");
const BOARD = require("../config/deskBoard.json");
const deskBoard = require("../services/deskBoard");
const deskOptions = require("../services/deskOptions");
const OPT = require("../config/deskOptions.json");
const { rentPerYear } = require("../lib/faceCard/options");

function optionsDialOn() {
  return ON.has(String(process.env[OPT.liveOptionsDialEnv] || "").trim().toLowerCase());
}

const DAYS_PER_YEAR = 365.25;
const isNum = (x) => typeof x === "number" && Number.isFinite(x);

/** An EOD option quote is stamped at its session's close (config deskOptions quoteStampUtcTime). */
const quoteStamp = (ymd) => `${ymd}T${OPT.quoteStampUtcTime}`;

/** The printed facts of one quoted contract (no judgment). */
function quoteFacts(q, price) {
  const spreadPct = isNum(q.bid) && isNum(q.ask) && isNum(q.mid) && q.mid > 0 ? ((q.ask - q.bid) / q.mid) * 100 : null;
  const breakeven = isNum(q.mid) ? (q.type === "C" ? q.strike + q.mid : q.strike - q.mid) : null;
  return {
    contract: { expiry: q.expiry, strike: q.strike, type: q.type },
    quoteDate: q.date,
    source: q.sourceLabel,
    bid: q.bid, ask: q.ask, mid: q.mid,
    premiumPctOfPrice: isNum(q.mid) && isNum(price) && price > 0 ? roundWhole((q.mid / price) * 100 * 10) / 10 : null,
    breakeven,
    spreadPctOfPremium: spreadPct === null ? null : roundWhole(spreadPct * 10) / 10,
    volume: q.volume,
    openInterest: q.openInterest,
    openInterestLabel: OPT.openInterestLabel,
    iv: q.iv,
  };
}

/**
 * Dial DESK_OPTIONS_DATA (default off). A record that names a contract
 * (assessment.optionsUnder1yr.contract / optionsOver1yr.contract = {expiry, strike, type})
 * gets that contract's newest pushed quote: the box becomes priced at the quote's date,
 * and the >1yr premium / years feed the spec's rent arithmetic. The record's IV
 * percentile is replaced by the Desk series percentile when it has enough history.
 * Locked records (fixtures) are never touched. Which contract, P(double), bands and
 * odds stay the record's judgment.
 */
async function applyOptionsData(record, now) {
  const a = record.assessment;
  if (!optionsDialOn() || !a) return { record, live: null };
  const live = { under1yr: null, over1yr: null, iv: null };
  const next = { ...a };
  const price = record.price?.value;
  const today = marketDate(now);

  const under = a.optionsUnder1yr;
  if (under && !under.locked && under.contract) {
    const q = await deskOptions.getContractQuote(record.ticker, under.contract);
    if (q && isNum(q.mid)) {
      next.optionsUnder1yr = { ...under, priced: true, quoteAsOf: quoteStamp(q.date) };
      live.under1yr = quoteFacts(q, price);
    }
  }
  const over = a.optionsOver1yr;
  if (over && !over.locked && over.contract) {
    const q = await deskOptions.getContractQuote(record.ticker, over.contract);
    if (q && isNum(q.mid)) {
      const years = (Date.parse(`${q.expiry}T00:00:00Z`) - Date.parse(`${today}T00:00:00Z`)) / 86400000 / DAYS_PER_YEAR;
      next.optionsOver1yr = { ...over, priced: true, quoteAsOf: quoteStamp(q.date), premium: q.mid, strike: q.strike, yearsToExpiry: years };
      live.over1yr = { ...quoteFacts(q, price), yearsToExpiry: roundWhole(years * 100) / 100, rentPerYear: rentPerYear({ premium: q.mid, price, strike: q.strike, yearsToExpiry: years }) };
    }
  }
  const iv = await deskOptions.getIvView(record.ticker);
  if (iv) {
    live.iv = iv;
    if (under && !under.locked && isNum(iv.percentile)) {
      const base = next.optionsUnder1yr || under;
      next.optionsUnder1yr = { ...base, iv: { ...(base.iv || {}), ivPercentile: iv.percentile } };
    }
  }
  return { record: { ...record, assessment: next }, live };
}

function boardRankDialOn() {
  return ON.has(String(process.env[BOARD.liveRankDialEnv] || "").trim().toLowerCase());
}

function livePricesOn() {
  return ON.has(String(process.env[PRICE_RULES.liveCardPricesDialEnv] || "").trim().toLowerCase());
}

/**
 * Dial (default off): a pushed EOD close newer than the record's price becomes
 * the card's price, stamped with its source and close date. The record itself
 * is never edited. Off = the card prices from the record exactly as before.
 */
function applyPushedClose(record, history, now) {
  const last = history.closes[history.closes.length - 1];
  if (!livePricesOn() || !last) return { record, pushed: null };
  // Keep the record's price only if it was taken at or after that day's close.
  if (record.price?.asOf) {
    const r = marketParts(record.price.asOf);
    const closeStamp = `${last.date} ${PRICE_RULES.sessionCloseTime}`;
    if (`${r.date} ${r.time}` >= closeStamp) return { record, pushed: null };
  }
  const pushed = {
    value: last.close,
    closeDate: last.date,
    source: history.source,
    sourceLabel: history.sourceLabel,
    stale: last.date < lastClosedSessionDate(now, undefined, PRICE_RULES.sessionCloseTime),
  };
  return { record: { ...record, price: { value: last.close, asOf: null, closeDate: last.date, delayed: true } }, pushed };
}

const ROOT = path.join(__dirname, "..");
const ON = new Set(["1", "true", "yes", "on"]);

function showFixtures() {
  return ON.has(String(process.env.FACE_CARD_SHOW_FIXTURES || "").trim().toLowerCase());
}

function readJson(file) {
  try {
    return JSON.parse(fs.readFileSync(file, "utf8"));
  } catch {
    return null;
  }
}

/**
 * Finds the record for a ticker: newest live DB record (Phase 2), else a file
 * in recordsDir, else (dial on) a fixture. Drafts are never read here.
 * Returns { record, sample, meta } or null.
 */
async function loadRecord(ticker) {
  const live = await getLiveRecord(ticker);
  if (live) return { record: live.record, sample: false, meta: live.meta };
  const name = `${ticker}.json`;
  const real = readJson(path.join(ROOT, RULES.recordsDir, name));
  if (real) return { record: real, sample: false, meta: null };
  if (showFixtures()) {
    const fx = readJson(path.join(ROOT, RULES.fixturesDir, name.toLowerCase()));
    if (fx && fx.ticker === ticker) return { record: fx, sample: true, meta: null };
  }
  return null;
}

/** Every ticker with a record: live DB records, record files, and (dial on) fixtures. */
async function listRecordTickers() {
  const { listLiveTickers } = require("../services/assessments");
  const out = new Set(await listLiveTickers());
  const fileTickers = (dir, upper) => {
    try {
      return fs.readdirSync(path.join(ROOT, dir))
        .filter((f) => f.endsWith(".json"))
        .map((f) => normalizeTicker(upper ? f.slice(0, -5).toUpperCase() : f.slice(0, -5)))
        .filter(Boolean);
    } catch {
      return [];
    }
  };
  fileTickers(RULES.recordsDir, false).forEach((t) => out.add(t));
  if (showFixtures()) fileTickers(RULES.fixturesDir, true).forEach((t) => out.add(t));
  return [...out].sort();
}

/** The price block the card and board both print (value, as-of, delay, Stale, pushed-close stamp). */
function priceView(record, pushed, { sample, now }) {
  if (!record.price) return null;
  const asOf = record.price.asOf || null;
  const view = {
    value: record.price.value ?? null,
    asOf,
    delayed: Boolean(record.price.delayed),
    stale: !sample && Boolean(asOf) && marketDate(asOf) < currentSessionDate(now),
  };
  return pushed ? { ...view, ...pushed, asOf: null } : view;
}

function roundRows(rows) {
  if (!rows) return null;
  const out = {};
  for (const [k, v] of Object.entries(rows)) {
    out[k] = v && typeof v === "object" ? Object.fromEntries(Object.entries(v).map(([kk, n]) => [kk, roundWhole(n)])) : v;
  }
  return out;
}

function buildView(record, { sample, now }) {
  const card = computeCard(record, now);
  const priceAsOf = record.price?.asOf || null;
  const priceStale = !sample && Boolean(priceAsOf) && marketDate(priceAsOf) < currentSessionDate(now);
  const view = {
    sample,
    sampleNote: sample ? "SAMPLE — locked test fixture, not a current view" : null,
    computedAt: new Date(now).toISOString(),
    header: { ...card.header, company: record.company || null, story: record.story || null },
    author: record.author || null,
    assessedAt: record.assessedAt || null,
    price: record.price
      ? { value: record.price.value ?? null, asOf: priceAsOf, delayed: Boolean(record.price.delayed), stale: priceStale }
      : null,
    signal: record.signal || null,
    footer: {
      cardVersion: METHOD_VERSION,
      asOf: priceAsOf,
      delayedBadge: record.price?.delayed ? RULES.delayedBadge : null,
      expiry: card.expiry?.label || null,
    },
  };
  if (record.state === STATE.FOUND) return { ...view, found: true };

  const d = record.display || {};
  return {
    ...view,
    found: false,
    total: {
      letter: card.total.letter,
      score: card.total.score,
      casePct: card.total.casePct,
      pricePct: card.total.pricePct,
      flags: card.total.flags,
      notch: card.total.notch,
    },
    modifiers: d.modifiers || [],
    opposition: d.opposition || [],
    chart: {
      note: "Branch chances are the record's stated odds (judgment).",
      anchor: record.assessment?.anchor ?? null,
      trough: record.assessment?.trough ?? null,
      dates: d.chart?.dates || [],
      points: d.chart?.points || [],
      branches: d.chart?.branches || [],
    },
    reversion: card.reversion
      ? { snapbackGapPct: roundPct(card.reversion.snapbackGapPct), fullPath: d.reversionFullPath || null }
      : null,
    pros: d.pros || [],
    cons: d.cons || [],
    timing: d.timing || null,
    boxes: {
      longTerm: { ...card.boxes.longTerm, bands: card.bands, price: record.price?.value ?? null },
      under1yr: { ...card.boxes.under1yr, rows: d.under1yrRows || null, ivGateNote: d.ivGateNote || null },
      over1yr: { ...card.boxes.over1yr, rows: roundRows(card.boxes.over1yr.rows) },
    },
    labels: LABELS,
  };
}

const router = express.Router();

// /stock = the picker tab (stock-page.js); /stock/:ticker = price chart, events and the Desk card.
router.get("/stock", (req, res) => {
  res.sendFile(path.join(ROOT, "public", "stock.html"));
});

router.get("/stock/:ticker", (req, res) => {
  res.sendFile(path.join(ROOT, "public", "stock.html"));
});

router.get("/api/card/:ticker", async (req, res) => {
  const ticker = normalizeTicker(req.params.ticker);
  if (!ticker) return res.status(400).json({ ok: false, error: "Not a ticker." });
  let found;
  try {
    found = await loadRecord(ticker);
  } catch (err) {
    console.error("[GET /api/card]", err.message);
    return res.status(503).json({ ok: false, error: "The record store is unavailable." });
  }
  if (!found) {
    return res.status(404).json({ ok: false, error: `No assessment record for ${ticker} yet.` });
  }
  const problems = validateRecord(found.record);
  if (problems.length) {
    // Refuse to render odds with no valid record behind them.
    return res.status(422).json({ ok: false, error: "The stored record is incomplete.", fields: problems });
  }
  const now = found.sample && found.record._now ? new Date(found.record._now) : new Date();
  try {
    let history = { source: null, closes: [] };
    if (!found.sample) {
      try {
        history = await deskPrices.getHistory(ticker);
      } catch (err) {
        console.warn("[GET /api/card] price history:", err.message);
      }
    }
    const priced = applyPushedClose(found.record, history, now);
    let record = priced.record;
    const pushed = priced.pushed;
    let liveOptions = null;
    if (!found.sample) {
      try {
        ({ record, live: liveOptions } = await applyOptionsData(record, now));
      } catch (err) {
        console.warn("[GET /api/card] options data:", err.message);
      }
    }
    const card = buildView(record, { sample: found.sample, now });
    if (liveOptions && !card.found) {
      card.boxes.under1yr.live = liveOptions.under1yr;
      card.boxes.under1yr.ivSeries = liveOptions.iv;
      card.boxes.over1yr.live = liveOptions.over1yr
        ? { ...liveOptions.over1yr, rentPerYear: liveOptions.over1yr.rentPerYear === null ? null : roundWhole(liveOptions.over1yr.rentPerYear * 100) / 100 }
        : null;
    }
    card.recordMeta = found.meta;
    if (boardRankDialOn() && !found.sample) {
      // Dial (default off): the header rank comes from the live board, not the record.
      let rank = null;
      try {
        rank = await deskBoard.rankOf(ticker);
      } catch (err) {
        console.warn("[GET /api/card] board rank:", err.message);
      }
      card.header.boardRank = rank ?? UNKNOWN;
      card.header.boardRankSource = "board";
    }
    card.history = history;
    if (pushed) {
      card.price = { ...card.price, ...pushed };
      card.footer.asOf = null;
      card.footer.closeDate = pushed.closeDate;
      card.footer.source = pushed.sourceLabel;
    }
    return res.json({ ok: true, card });
  } catch (err) {
    return res.status(422).json({ ok: false, error: err.message });
  }
});

module.exports = router;
module.exports.buildView = buildView;
module.exports.loadRecord = loadRecord;
module.exports.listRecordTickers = listRecordTickers;
module.exports.applyPushedClose = applyPushedClose;
module.exports.priceView = priceView;
module.exports.applyOptionsData = applyOptionsData;
