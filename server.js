require("dotenv").config();

const path = require("path");
const crypto = require("crypto");
const express = require("express");
const cors = require("cors");
const { createSiteGate } = require("./lib/siteGate");
const signalChart = require("./lib/signalChart");
const signalTickers = require("./lib/signalTickers");
const crowdSignals = require("./services/crowdSignals");
const receipts = require("./services/receipts");
const eventDesk = require("./services/eventDesk");
const bandLog = require("./services/bandLog");
const crowdSignalSamples = require("./services/crowdSignalSamples");
const cron = require("node-cron");

const { initSchema, dbGet, dbAll, dbRun } = require("./db/schema");
const { getStockReport, buildReport } = require("./services/getStockReport");
const {
  getStockCacheEntry,
  getCachedSummary,
  isFullyFresh,
  isPriceFresh,
} = require("./services/cache");
const {
  refreshBoard,
  cleanupStaleCache,
  resolveOldRecommendations,
  getTrackRecord,
} = require("./jobs/refreshBoard");
const {
  forceRefreshAll,
  getForceRefreshState,
  previewSmartRefresh,
} = require("./jobs/forceRefreshAll");
const { invalidateBoardStaleCaches } = require("./jobs/invalidateBoardCache");
const { getAdminActionLock } = require("./services/adminActionLock");
const {
  getApiUsageToday,
  getUsageToday,
  nextMidnightPacificIso,
  getSetting,
  setSetting,
  PROVIDERS,
} = require("./services/usage");
const { AlphaVantageError } = require("./services/dataFetch");
const {
  DATA_SOURCES,
  hasSourceKey,
  sourcesLegend,
  sourcesRegistryRows,
  sourceRole,
  smartRefreshReserve,
} = require("./lib/dataSources");
const { getLastCapabilityProbe } = require("./jobs/capabilityProbe");
const { discoverHotStocks, previewDiscovery, computePromotionBudget } = require("./jobs/discoverHotStocks");
const {
  listArchivedBoardPicks,
  listArchiveBrowse,
  listLiveBoardPicks,
  listBoardDisplayPicks,
  BOARD_MAX_SIZE,
  countLiveBoard,
  countCandidates,
  getActiveBoardTickers,
  CANDIDATE_POOL_CAP,
  getPick,
} = require("./lib/boardPicks");
const {
  getAnalyzeAvailability,
  analyzeTickers,
  analyzeNext,
  analyzeAllRemaining,
} = require("./jobs/manualAnalyze");
const { retryMorningFailures } = require("./jobs/retryMorningFailures");
const { LIVE_BOARD_STATUSES } = require("./lib/boardTickers");
const {
  assessBoardPlacement,
  BOARD_SECTIONS,
  partitionBoardBySection,
  buildSectionPayload,
} = require("./lib/rankingStability");
const { getMarketMood, loadMood } = require("./services/marketMood");
const { getTodaysTidbit } = require("./services/didYouKnow");
const {
  getDeeperLook,
  requestDeeperLook,
  ensureDeeperLookTable,
  isDeeperLookEnabled,
  getDeeperLookSetting,
  setDeeperLookEnabled,
  clearFailedDeeperLooks,
} = require("./services/deeperLook");
const { resolveProviderId, listProviders } = require("./lib/aiProvider");
const {
  isAiEnabled,
  isAiPaused,
  logPausedOnce,
  aiPausedBody,
  aiPausedReason,
  AI_PAUSED_CODE,
  AI_PAUSED_LABEL,
  AI_PAUSED_MESSAGE,
} = require("./lib/aiEnabled");
const {
  ensureApiCallLogTable,
  getRecentApiCalls,
  getLastCallByProvider,
} = require("./services/apiCallLog");
const { listJobStatuses, recordJobRun } = require("./services/jobRuns");
const { runPriceRefresh } = require("./jobs/priceRefresh");
const {
  PaperSnapshotError,
  ensurePaperRunTables,
  savePaperSnapshot,
  getLatestPaperSnapshot,
  listPaperSnapshots,
  seedPaperRunIfEmpty,
} = require("./services/paperRun");
const {
  getBoardSectionHealth,
  validateBoardSectionIntegrity,
  reclassifyLiveBoard,
  syncBoardSectionsAfterJob,
} = require("./services/boardSectionService");

const app = express();
const PORT = Number(process.env.PORT) || 3000;
const DAILY_AV_LIMIT = DATA_SOURCES.alpha_vantage.rateLimit.limit;
/** Alpha Vantage is mostly reserved for NEWS_SENTIMENT (~1 call / search when news is stale). */
const AV_CALLS_PER_SEARCH_NEWS = 1;
const DAILY_TWELVE_LIMIT = DATA_SOURCES.twelve_data.rateLimit.limit;
const DAILY_MARKETAUX_LIMIT = DATA_SOURCES.marketaux.rateLimit.limit;
/** Typical Twelve Data cost per search: time_series only (target is Alpha Vantage OVERVIEW). */
const TWELVE_CALLS_PER_SEARCH = 1;

/*
 * Site login gate (Stock Desk chunk 1a) — see lib/siteGate.js.
 * Mounted BEFORE express.static so it also protects files in public/.
 * The old hard-coded dev-status password is gone: /dev-status, /api/dev/* and
 * /api/admin/* now need the owner login (config/siteGate.json ownerPathPrefixes).
 */
const siteGate = createSiteGate();

/** Owner check kept on the dev/admin handlers as a second layer behind the gate. */
function devAuthOk(req) {
  return siteGate.isOwner(req);
}

function rejectDevUnauthorized(res) {
  return res.status(401).json({ error: "unauthorized" });
}

// Render terminates TLS one proxy hop in front of us; needed for req.secure / req.ip.
app.set("trust proxy", 1);
app.use(cors({ origin: siteGate.config.allowedOrigins }));
// 2mb matches the paper-run snapshot ceiling in services/paperRun.js — a full
// 10-day Practice Run document (curves, trades, picks, scorecards) outgrows the
// 100kb express default.
const jsonSmall = express.json({ limit: "2mb" });
const jsonEvents = express.json({ limit: "8mb" });   // the Event Desk snapshot carries the per-ticker charts
app.use((req, res, next) => (req.path === "/api/events/sync" || req.path === "/api/receipts/sync" ? jsonEvents : jsonSmall)(req, res, next));

app.get("/login", (req, res) => {
  res.sendFile(path.join(__dirname, "public", "login.html"));
});
app.post("/login", express.urlencoded({ extended: false, limit: "4kb" }), siteGate.handleLogin);
app.post("/logout", siteGate.handleLogout);

app.use(siteGate.gate);
// Home is Today. The paper-run Overview moved to /overview (kept, tucked under "More").
app.get("/", (req, res) => res.redirect(302, "/today"));
app.get("/overview", (req, res) => {
  res.sendFile(path.join(__dirname, "public", "index.html"));
});
app.use(express.static(path.join(__dirname, "public")));
app.use(require("./routes/stars")); // starred stocks per "who's looking" name (behind the gate above)
app.use(require("./routes/faceCard")); // Stock Desk face card (behind the gate above)
app.use(require("./routes/assessments")); // Stock Desk Phase 2: token-auth records, drafts, approval
app.use(require("./routes/deskPrices")); // Stock Desk Phase 3: EOD closes pushed from the owner's PC
app.use(require("./routes/deskBoard")); // Stock Desk Phase 4: the board (/desk)
app.use(require("./routes/deskApprove")); // Stock Desk Phase 5: owner approve screen (/desk/approve)

function parseJsonSafe(text) {
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

async function reportFromCache(ticker, mode) {
  const entry = await getStockCacheEntry(ticker, mode);
  const analysis = await getCachedSummary(ticker, mode);
  if (!entry || !entry.data?.quote) return null;

  return {
    ...buildReport(
      ticker,
      mode,
      entry.data,
      analysis,
      entry.data?.freshness?.priceUpdatedAt || entry.lastUpdated
    ),
    trackRecord: await getTrackRecord(ticker),
  };
}

function normalizeMode(mode) {
  return mode === "short" ? "short" : "long";
}

function searchPasswordOk(provided) {
  const expected = process.env.SEARCH_PASSWORD;
  if (!expected) return false;
  return String(provided || "") === expected;
}

async function buildStatusPayload() {
  const alphaUsed = await getUsageToday(PROVIDERS.ALPHA);
  const twelveUsed = await getUsageToday(PROVIDERS.TWELVE);
  const finnhubUsed = await getUsageToday(PROVIDERS.FINNHUB);
  const finnhubDelayTriggered = await getUsageToday(PROVIDERS.FINNHUB_DELAY);
  const marketauxUsed = await getUsageToday(PROVIDERS.MARKETAUX);
  const geminiUsed = await getUsageToday(PROVIDERS.GEMINI);
  const fmpUsed = await getUsageToday(PROVIDERS.FMP);
  const alphaRemaining = Math.max(0, DAILY_AV_LIMIT - alphaUsed);
  const twelveRemaining = Math.max(0, DAILY_TWELVE_LIMIT - twelveUsed);
  const twelveAvailable = hasSourceKey("twelve_data");

  const twelveBudgetSearches = twelveAvailable
    ? Math.floor(twelveRemaining / TWELVE_CALLS_PER_SEARCH)
    : 0;
  const avNewsBudgetSearches = Math.floor(
    alphaRemaining / AV_CALLS_PER_SEARCH_NEWS
  );
  const newSearchesAvailableToday = twelveAvailable
    ? twelveBudgetSearches
    : avNewsBudgetSearches;

  // Registry-driven usage rows — footer legend + header usage stay automatic.
  const sourcesUsage = [];
  for (const row of sourcesRegistryRows()) {
    const used = await getUsageToday(row.id);
    sourcesUsage.push({
      ...row,
      used,
      remaining:
        row.limit == null ? null : Math.max(0, Number(row.limit) - Number(used || 0)),
    });
  }

  return {
    alphaVantageUsedToday: alphaUsed,
    alphaVantageLimit: DAILY_AV_LIMIT,
    alphaVantageRole:
      sourceRole("alpha_vantage") || "analyst_target_and_parallel_news",
    twelveDataUsedToday: twelveUsed,
    twelveDataLimit: DAILY_TWELVE_LIMIT,
    twelveDataRole: sourceRole("twelve_data") || "price_indicators_primary",
    twelveDataConfigured: twelveAvailable,
    fmpUsedToday: fmpUsed,
    fmpLimit: DATA_SOURCES.fmp.rateLimit.limit,
    fmpRole: sourceRole("fmp") || "discovery_primary",
    fmpConfigured: hasSourceKey("fmp"),
    finnhubUsedToday: finnhubUsed,
    finnhubLimitPerMinute: DATA_SOURCES.finnhub.rateLimit.limit,
    finnhubSoftCapPerMinute: DATA_SOURCES.finnhub.rateLimit.softCap,
    finnhubRateDelayTriggeredToday: finnhubDelayTriggered,
    finnhubRole: sourceRole("finnhub") || "peers_and_earnings_primary",
    marketauxUsedToday: marketauxUsed,
    marketauxLimit: DAILY_MARKETAUX_LIMIT,
    marketauxRole: sourceRole("marketaux") || "news_primary",
    marketauxConfigured: hasSourceKey("marketaux"),
    geminiUsedToday: geminiUsed,
    geminiLimit: null,
    geminiRole: sourceRole("gemini") || "synthesis_default",
    geminiLimitNote:
      "Free-tier daily limit unclear externally — tracked empirically via api_usage",
    claudeUsedToday: await getUsageToday(PROVIDERS.CLAUDE),
    claudeConfigured: hasSourceKey("claude"),
    claudeRole: sourceRole("claude") || "manual_deeper_look_only",
    deeperLookEnabled: await isDeeperLookEnabled(),
    aiProviderDefault: resolveProviderId(),
    aiProviders: listProviders(),
    newSearchesAvailableToday,
    sourcesLegend: sourcesLegend(),
    sourcesUsage,
    lastBoardRefresh: await getSetting("lastBoardRefresh"),
    boardRefreshStatus: await getSetting("lastBoardRefreshStatus"),
    lastCapabilityProbe: await getLastCapabilityProbe(),
    lastCapabilityProbeAt: await getSetting("lastCapabilityProbeAt"),
    boardMaxSize: BOARD_MAX_SIZE,
    boardLiveCount: await countLiveBoard(),
    boardCandidateCount: await countCandidates(),
    candidatePoolCap: CANDIDATE_POOL_CAP,
    lastHotStockDiscoveryAt: await getSetting("lastHotStockDiscoveryAt"),
    lastHotStockDiscoveryStatus: await getSetting("lastHotStockDiscoveryStatus"),
    // Cached only — never spend Gemini on status polls
    marketMood: await loadMood(),
    didYouKnow: await getTodaysTidbit().catch(() => null),
    aiEnabled: isAiEnabled(),
    aiPaused: isAiPaused(),
    aiPausedLabel: isAiPaused() ? AI_PAUSED_LABEL : null,
    aiPausedMessage: isAiPaused() ? AI_PAUSED_MESSAGE : null,
    resetsAt: nextMidnightPacificIso(),
  };
}

app.get("/healthz", (req, res) => {
  res.json({ status: "ok", time: new Date().toISOString() });
});

/* ---------------------------------------------------------------------------
 * Practice Run (paper trading) — see services/paperRun.js.
 * GET  /api/paper          public read of the latest synced snapshot
 * GET  /api/paper/history  public read of snapshot metadata (no documents)
 * POST /api/paper/sync     authenticated push from the machine that runs the
 *                          paper accounts (bearer PAPER_SYNC_TOKEN)
 * ------------------------------------------------------------------------- */

/** Timing-safe bearer check. Unset PAPER_SYNC_TOKEN = the endpoint is closed. */
function paperSyncAuth(req) {
  return bearerAuth(req, "PAPER_SYNC_TOKEN");
}

/** Timing-safe bearer check against the token in env var `envName`. Unset = closed (503). */
function bearerAuth(req, envName) {
  const expected = process.env[envName] || "";
  if (!expected) return { ok: false, status: 503, error: `${envName} is not configured.` };

  const header = String(req.headers.authorization || "");
  const match = /^Bearer\s+(.+)$/i.exec(header.trim());
  const provided = match ? match[1].trim() : "";
  if (!provided) return { ok: false, status: 401, error: "Missing bearer token." };

  // Hash both sides first so timingSafeEqual always compares equal lengths and
  // the token length itself doesn't leak.
  const a = crypto.createHash("sha256").update(provided).digest();
  const b = crypto.createHash("sha256").update(expected).digest();
  if (!crypto.timingSafeEqual(a, b)) {
    return { ok: false, status: 401, error: "Invalid bearer token." };
  }
  return { ok: true };
}

app.post("/api/paper/sync", async (req, res) => {
  const auth = paperSyncAuth(req);
  if (!auth.ok) {
    return res.status(auth.status).json({ ok: false, error: auth.error });
  }
  try {
    const result = await savePaperSnapshot(req.body, { source: "sync" });
    return res.status(201).json(result);
  } catch (err) {
    if (err instanceof PaperSnapshotError) {
      return res.status(400).json({ ok: false, error: err.message, fields: err.errors });
    }
    console.error("[POST /api/paper/sync]", err.message);
    return res.status(500).json({ ok: false, error: "Failed to store the snapshot." });
  }
});

app.get("/api/paper", async (req, res) => {
  try {
    const snapshot = await getLatestPaperSnapshot();
    if (!snapshot) {
      return res.status(404).json({ error: "No paper run snapshot has been synced yet." });
    }
    return res.json(snapshot);
  } catch (err) {
    console.error("[GET /api/paper]", err.message);
    return res.status(500).json({ error: "Failed to load the paper run snapshot." });
  }
});

app.get("/api/paper/history", async (req, res) => {
  try {
    return res.json({ snapshots: await listPaperSnapshots(req.query.limit) });
  } catch (err) {
    console.error("[GET /api/paper/history]", err.message);
    return res.status(500).json({ error: "Failed to load the paper run history." });
  }
});

app.get("/api/usage", async (req, res) => {
  try {
    return res.json({
      used: await getApiUsageToday(),
      limit: DAILY_AV_LIMIT,
      resetsAt: nextMidnightPacificIso(),
    });
  } catch (err) {
    console.error("[GET /api/usage]", err.message);
    return res.status(500).json({ error: "Failed to load usage." });
  }
});

app.get("/api/status", async (req, res) => {
  try {
    return res.json(await buildStatusPayload());
  } catch (err) {
    console.error("[GET /api/status]", err.message);
    return res.status(500).json({ error: "Failed to load status." });
  }
});

app.get("/api/search", async (req, res) => {
  try {
    const ticker = String(req.query.ticker || "")
      .trim()
      .toUpperCase();
    const mode = normalizeMode(req.query.mode);

    if (!ticker) {
      return res.status(400).json({ error: "Query param 'ticker' is required." });
    }

    const entry = await getStockCacheEntry(ticker, mode);
    const cachedSummary = await getCachedSummary(ticker, mode);
    if (entry && isFullyFresh(entry.data) && cachedSummary) {
      return res.json({
        ...buildReport(
          ticker,
          mode,
          entry.data,
          cachedSummary,
          entry.data?.freshness?.priceUpdatedAt || entry.lastUpdated
        ),
        trackRecord: await getTrackRecord(ticker),
      });
    }

    // Password gate for live pulls; allow without password if we already have a fresh price cache.
    if (
      !(entry && isPriceFresh(entry.data)) &&
      !searchPasswordOk(req.query.password)
    ) {
      return res.status(401).json({ error: "locked" });
    }

    const report = await getStockReport(ticker, mode);
    if (!report) {
      return res.status(404).json({ error: "invalid_ticker" });
    }

    return res.json({
      ...report,
      trackRecord: await getTrackRecord(ticker),
    });
  } catch (err) {
    if (err instanceof AlphaVantageError) {
      if (err.code === "rate_limit") {
        return res.status(429).json({
          error: "rate_limit",
          resetsAt: err.resetsAt || nextMidnightPacificIso(),
          used: await getApiUsageToday(),
          limit: DAILY_AV_LIMIT,
        });
      }
      if (err.code === "invalid_ticker") {
        return res.status(404).json({ error: "invalid_ticker" });
      }
    }
    console.error("[GET /api/search]", err.message);
    return res.status(500).json({ error: "Failed to search stock." });
  }
});

/**
 * Attach boardSection placement onto a live pick + report.
 * Category-local sectionRank only — never cross-wire ranks between sections.
 */
function applyPlacementToBoardRow(pick, report, mode) {
  const placement = assessBoardPlacement(pick, report || {});
  if (report) {
    report.discoveryBlurb = pick.discovery_blurb || null;
    report.source = pick.source || null;
    report.exchange = pick.exchange || report.exchange || null;
    report.boardSection = placement.boardSection;
    report.sectionRank = placement.sectionRank;
    report.longTermRankRaw = placement.longTermRankRaw;
    report.longTermRank = placement.longTermRankAdjusted;
    report.shortTermRank =
      report.shortTermRank != null
        ? Number(report.shortTermRank)
        : placement.shortTermRank;
    report.pennyVolatileRank = placement.pennyVolatileRank;
    report.longTermEligible = placement.longTermEligible;
    report.momentumSection = placement.momentumSection;
    report.stabilityWarnings = placement.warnings;
    report.trackedSince = placement.trackedSince;
    report.trackedDays = placement.trackedDays;
    report.longTermPenalties = placement.penalties;
    // Display rankScore is always this row's own sectionRank (never another category's).
    report.rankScore = placement.sectionRank;

    // Long-term screen (stock-alert-spec.md) — ignore/watch/add/avoid verdict,
    // computed by jobs/refreshBoard.js (services/longTermScreen.js) and read
    // here from board_picks, never computed live in this request path.
    if (placement.boardSection === BOARD_SECTIONS.LONG) {
      report.longTermVerdict = pick.long_term_verdict || null;
      report.primaryTicker = pick.primary_ticker || pick.ticker;
      report.primaryExchange = pick.primary_exchange || null;
      report.longTermDetail = null;
      if (pick.long_term_detail_json) {
        try {
          report.longTermDetail = JSON.parse(pick.long_term_detail_json);
        } catch {
          report.longTermDetail = null;
        }
      }
    }
  }
  return {
    ...pick,
    tracked_since: pick.tracked_since || pick.added_at || null,
    boardSection: placement.boardSection,
    sectionRank: placement.sectionRank,
    longTermEligible: placement.longTermEligible,
    momentumSection: placement.momentumSection,
    stabilityWarnings: placement.warnings,
    report,
  };
}

/**
 * Long-term screen sort key (stock-alert-spec.md): largest qualifying drop
 * first, replacing the retired AI-generated longTermRank. Uses whichever
 * drop measure is larger in magnitude (63-day-high vs. T-1→T+5 event window)
 * — the one stock-pipeline.md's ASSESS stage ranks Long candidates by.
 */
function longTermDropRankValue(detail) {
  const eventPct = detail?.dropSignals?.eventWindow?.pctChange;
  const highPct = detail?.dropSignals?.high63?.pctBelowHigh;
  const magnitudes = [eventPct, highPct]
    .filter((n) => Number.isFinite(n))
    .map((n) => Math.abs(n));
  return magnitudes.length ? Math.max(...magnitudes) : 0;
}

/** Re-sort a buildSectionPayload() result's fresh items by drop size — Long only. */
function resortLongSectionByDrop(section) {
  const sorted = [...section.items].sort(
    (a, b) =>
      longTermDropRankValue(b.report?.longTermDetail) -
      longTermDropRankValue(a.report?.longTermDetail)
  );
  return {
    ...section,
    items: sorted,
    spotlight: sorted.slice(0, 3),
    rest: sorted.slice(3),
  };
}

app.get("/api/board", async (req, res) => {
  try {
    const mode = normalizeMode(req.query.mode);
    // Display universe = live + archived (boardSection organizes). Not candidates.
    const picks = await listBoardDisplayPicks();
    const deeperEnabled = await isDeeperLookEnabled();

    // PERFORMANCE FIX (2026-08-17): was a sequential for-loop, doing 3 DB
    // round-trips per ticker one at a time. Raising ARCHIVE_MAX_SIZE to 200
    // earlier tonight meant this could become 600+ sequential round-trips
    // per page load. Parallelized with Promise.all — each ticker's fetch is
    // fully independent (no shared state between iterations), so this is
    // safe: same per-ticker logic, same final order (Promise.all preserves
    // array index order regardless of which fetch finishes first).
    const boardRows = await Promise.all(
      picks.map(async (pick) => {
        const report = await reportFromCache(pick.ticker, mode);
        // Skip rows with no cached report — candidates shouldn't appear;
        // archived without cache would only create empty/unclassifiable
        // placeholders.
        if (!report) return null;
        if (deeperEnabled) {
          const deeper = await getDeeperLook(pick.ticker);
          report.deeperLook = deeper
            ? {
                provider: deeper.provider,
                generatedAt: deeper.generatedAt,
                analysis: deeper.long || deeper.short,
              }
            : null;
        } else {
          report.deeperLook = null;
        }
        return applyPlacementToBoardRow(pick, report, mode);
      })
    );
    const board = boardRows.filter(Boolean);

    const partitioned = partitionBoardBySection(board);
    const sections = {
      long: resortLongSectionByDrop(
        buildSectionPayload(partitioned[BOARD_SECTIONS.LONG])
      ),
      short: buildSectionPayload(partitioned[BOARD_SECTIONS.SHORT]),
      penny: buildSectionPayload(partitioned[BOARD_SECTIONS.PENNY]),
    };

    // Unclassified (needs backfill) stay off the three display buckets.
    const displayBoard = board.filter(
      (row) =>
        row.boardSection === BOARD_SECTIONS.LONG ||
        row.boardSection === BOARD_SECTIONS.SHORT ||
        row.boardSection === BOARD_SECTIONS.PENNY
    );

    return res.json({
      mode,
      sections,
      /** Flat list kept for diagnostics; UI must render from sections only. */
      board: displayBoard,
      unclassified: (partitioned[BOARD_SECTIONS.UNCLASSIFIED] || []).map(
        (row) => row.ticker
      ),
    });
  } catch (err) {
    console.error("[GET /api/board]", err.message);
    return res.status(500).json({ error: "Failed to load board picks." });
  }
});

app.post("/api/stock/:ticker/deeper-look", async (req, res) => {
  try {
    const ticker = String(req.params.ticker || "")
      .trim()
      .toUpperCase();
    if (!ticker) {
      return res.status(400).json({ error: "Ticker is required." });
    }
    const mode = normalizeMode(req.body?.mode || req.query.mode);
    if (isAiPaused()) {
      logPausedOnce("POST /api/stock/:ticker/deeper-look");
      return res.status(503).json(aiPausedBody({ ticker }));
    }
    const result = await requestDeeperLook(ticker, { mode });
    return res.json(result);
  } catch (err) {
    if (err.code === AI_PAUSED_CODE || err.aiPaused) {
      return res.status(503).json(aiPausedBody({ ticker: req.params.ticker }));
    }
    console.error("[POST deeper-look]", err.message);
    if (err.code === "disabled") {
      return res.status(403).json({ error: err.message, code: err.code });
    }
    if (err.code === "not_configured") {
      return res.status(503).json({ error: err.message, code: err.code });
    }
    if (err.code === "no_data") {
      return res.status(404).json({ error: err.message, code: err.code });
    }
    return res.status(500).json({
      error: "Deeper look failed.",
      detail: err.message,
      code: err.code || "claude_failed",
      kind: err.claudeKind || null,
      permanent: Boolean(err.claudePermanent),
    });
  }
});

app.get("/api/stock/:ticker/deeper-look", async (req, res) => {
  try {
    const ticker = String(req.params.ticker || "")
      .trim()
      .toUpperCase();
    // Stored Deeper Looks stay readable while AI is paused; new ones cannot be requested.
    if (isAiPaused()) {
      const stored = await getDeeperLook(ticker);
      if (stored) return res.json({ ...stored, aiPaused: true });
      return res.status(200).json(aiPausedBody({ ticker }));
    }
    if (!(await isDeeperLookEnabled())) {
      return res.status(404).json({ error: "Deeper Look is disabled." });
    }
    const deeper = await getDeeperLook(ticker);
    if (!deeper) return res.status(404).json({ error: "No deeper look yet." });
    return res.json(deeper);
  } catch (err) {
    console.error("[GET deeper-look]", err.message);
    return res.status(500).json({ error: "Failed to load deeper look." });
  }
});

app.get("/api/archive", async (req, res) => {
  try {
    // Cheap-signal browse: candidates + archived (zero live API cost).
    // Legacy ?legacy=1 returns the old archived+report shape.
    if (req.query.legacy === "1") {
      const mode = normalizeMode(req.query.mode);
      const picks = await listArchivedBoardPicks();
      const archive = [];
      for (const pick of picks) {
        archive.push({
          ...pick,
          report: await reportFromCache(pick.ticker, mode),
        });
      }
      return res.json(archive);
    }
    const browse = await listArchiveBrowse();
    let availability = null;
    try {
      availability = await getAnalyzeAvailability();
    } catch (err) {
      console.warn("[GET /api/archive] availability:", err.message);
    }
    return res.json({ ...browse, availability });
  } catch (err) {
    console.error("[GET /api/archive]", err.message);
    return res.status(500).json({ error: "Failed to load archive." });
  }
});

app.get("/api/analyze/availability", async (req, res) => {
  try {
    if (isAiPaused()) {
      return res.json({
        ...aiPausedBody(),
        available: 0,
        message: AI_PAUSED_MESSAGE,
      });
    }
    return res.json(await getAnalyzeAvailability());
  } catch (err) {
    console.error("[GET /api/analyze/availability]", err.message);
    return res.status(500).json({ error: "Failed to load analyze availability." });
  }
});

/**
 * Manual / bulk Analyze — spends remaining promotion budget.
 * Auth: SEARCH_PASSWORD (same gate as live search pulls).
 * Body: { password, tickers?: string[], count?: number, allRemaining?: boolean }
 */
app.post("/api/analyze", async (req, res) => {
  if (!searchPasswordOk(req.body?.password || req.headers["x-search-password"])) {
    return res.status(401).json({ error: "locked" });
  }
  if (isAiPaused()) {
    logPausedOnce("POST /api/analyze");
    return res.status(503).json(aiPausedBody());
  }
  try {
    const lock = getAdminActionLock();
    if (lock.inProgress) {
      return res.status(409).json({
        ok: false,
        alreadyRunning: true,
        action: lock.action,
        startedAt: lock.startedAt,
        message: lock.message,
      });
    }

    let result;
    if (req.body?.allRemaining) {
      result = await analyzeAllRemaining();
    } else if (Array.isArray(req.body?.tickers) && req.body.tickers.length) {
      result = await analyzeTickers(req.body.tickers);
    } else if (req.body?.count != null || req.body?.next) {
      result = await analyzeNext(Number(req.body.count) || 5);
    } else {
      return res.status(400).json({
        error: "Provide tickers[], count, or allRemaining.",
      });
    }

    if (result?.alreadyRunning) {
      return res.status(409).json(result);
    }
    return res.json(result);
  } catch (err) {
    console.error("[POST /api/analyze]", err.message);
    return res.status(500).json({
      ok: false,
      error: "Analyze failed.",
      detail: err.message,
    });
  }
});

app.post("/api/discovery/run", async (req, res) => {
  if (!devAuthOk(req)) return rejectDevUnauthorized(res);
  try {
    const preview = Boolean(req.body?.preview || req.body?.dryRun);
    const confirm = Boolean(req.body?.confirm);
    if (preview && !confirm) {
      const result = await previewDiscovery({
        maxNew: req.body?.maxNew,
      });
      return res.json(result);
    }
    const result = await discoverHotStocks({
      dryRun: false,
      maxNew: req.body?.maxNew,
      warmReports: req.body?.warmReports !== false,
    });
    try {
      await recordJobRun("daily_discovery", {
        ok: Boolean(result?.ok !== false && !result?.skipped),
        summary: result?.skipped
          ? `manual skipped · ${result.reason || "quota"}`
          : `manual run · added=${Array.isArray(result?.added) ? result.added.length : 0}`,
        detail: result,
      });
    } catch {
      /* ignore */
    }
    return res.json(result);
  } catch (err) {
    console.error("[POST /api/discovery/run]", err.message);
    return res.status(500).json({ error: "Discovery run failed.", detail: err.message });
  }
});

app.post("/api/admin/discovery", async (req, res) => {
  if (!devAuthOk(req)) return rejectDevUnauthorized(res);
  try {
    const preview = Boolean(req.body?.preview) || !Boolean(req.body?.confirm);
    if (preview && !req.body?.confirm) {
      return res.json(await previewDiscovery({ maxNew: req.body?.maxNew }));
    }
    const lock = getAdminActionLock();
    if (lock.inProgress) {
      return res.status(409).json({
        ok: false,
        alreadyRunning: true,
        action: lock.action,
        startedAt: lock.startedAt,
        message: lock.message,
      });
    }
    const result = await discoverHotStocks({
      dryRun: false,
      maxNew: req.body?.maxNew,
      warmReports: req.body?.warmReports !== false,
    });
    if (result?.alreadyRunning) {
      return res.status(409).json(result);
    }
    try {
      await recordJobRun("daily_discovery", {
        ok: Boolean(result?.ok !== false && !result?.skipped),
        summary: result?.skipped
          ? `admin skipped · ${result.reason || "quota"}`
          : `admin run · added=${Array.isArray(result?.added) ? result.added.length : 0}`,
        detail: result,
      });
    } catch {
      /* ignore */
    }
    return res.json(result);
  } catch (err) {
    console.error("[POST /api/admin/discovery]", err.message);
    return res.status(500).json({
      ok: false,
      error: "Discovery run failed.",
      detail: err.message,
    });
  }
});

/** Family stock board. Lives at /board. / is the paper-trading overview. */
app.get("/board", (req, res) => {
  res.sendFile(path.join(__dirname, "public", "board.html"));
});

/** Practice Run account workspace — scoreboard plus one account’s detail. */
app.get("/accounts", (req, res) => {
  res.sendFile(path.join(__dirname, "public", "accounts.html"));
});

/** Frozen graded watchlist and the hot-today tape. */
app.get("/watchlist", (req, res) => {
  res.sendFile(path.join(__dirname, "public", "watchlist.html"));
});

/** AI names that failed the god-tier gate. Research only. */
app.get("/beta", (req, res) => {
  res.sendFile(path.join(__dirname, "public", "beta.html"));
});

app.get("/api/beta-watchlist", (req, res) => {
  res.sendFile(path.join(__dirname, "data", "samples", "beta-watchlist.json"));
});

/** Strategy Lab scoreboard. Paper comparisons only. */
app.get("/lab", (req, res) => {
  res.sendFile(path.join(__dirname, "public", "lab.html"));
});

app.get("/strategy-lab", (req, res) => {
  res.redirect(302, "/lab");
});

/**
 * One page per paper account. The same HTML is served for every id — including
 * unknown ones — so the renderer can look the account up in GET /api/paper
 * instead of a hardcoded allow-list. JS never drops a synced id.
 */
app.get("/account/:id", (req, res) => {
  res.sendFile(path.join(__dirname, "public", "account.html"));
});

app.get("/account", (req, res) => {
  res.redirect(302, "/accounts");
});

/** Who is signed in, so the top nav can show owner-only links. Behind the site login; never a secret. */
app.get("/api/session", (req, res) => {
  res.set("Cache-Control", "no-store");
  return res.json({ role: (req.siteSession && req.siteSession.role) || null });
});

/** Crowd Signal home — owner-only (site gate ownerPathPrefixes). Placeholder until that build lands. */
/* ---------------------------------------------------------------------------
 * Crowd Signal (paper only) — see services/crowdSignals.js.
 * POST /api/signals/sync     push from emci's PC (bearer CROWD_SIGNAL_SYNC_TOKEN): a run, or a
 *                            model scoreboard (schema crowd-signal-scoreboard/1);
 *                            the site gate lets it through, this check closes it
 * GET  /api/signals          owner-only (site gate): latest run + tickets
 * GET  /api/signals/summary  owner-only: track record from stored outcomes
 * ------------------------------------------------------------------------- */
app.post("/api/signals/sync", async (req, res) => {
  const auth = bearerAuth(req, "CROWD_SIGNAL_SYNC_TOKEN");
  if (!auth.ok) return res.status(auth.status).json({ ok: false, error: auth.error });
  try {
    if (req.body && req.body.schema === crowdSignals.PAPERDESK_SCHEMA) {
      return res.status(201).json(await crowdSignals.savePaperDesk(req.body));   // paper desk page document, same token
    }
    if (req.body && req.body.schema === crowdSignals.SCOREBOARD_SCHEMA) {
      return res.status(201).json(await crowdSignals.saveScoreboard(req.body));   // model scoreboard, same token
    }
    return res.status(201).json(await crowdSignals.saveRun(req.body));
  } catch (err) {
    if (err instanceof crowdSignals.CrowdSignalError) {
      return res.status(400).json({ ok: false, error: err.message, fields: err.errors });
    }
    console.error("[POST /api/signals/sync]", err.message);
    return res.status(500).json({ ok: false, error: "Failed to store the signal run." });
  }
});

/* ---------------------------------------------------------------------------
 * Event Desk (counted odds, no AI). POST /api/events/sync = push from emci's PC (bearer CROWD_SIGNAL_SYNC_TOKEN).
 * GET /api/events and /events need the site login (family or owner).
 * ------------------------------------------------------------------------- */
app.post("/api/events/sync", async (req, res) => {
  const auth = bearerAuth(req, "CROWD_SIGNAL_SYNC_TOKEN");
  if (!auth.ok) return res.status(auth.status).json({ ok: false, error: auth.error });
  try {
    const saved = await eventDesk.save(req.body);
    // Range check: store today's bands, grade the old ones, refresh the backtest. Never blocks or fails the sync.
    bandLog.recordAndGrade(req.body).then(() => bandLog.saveBacktest(req.body)).catch((e) => console.error("[band log]", e.message));
    return res.status(201).json(saved);
  } catch (err) {
    if (err instanceof eventDesk.EventDeskError) return res.status(400).json({ ok: false, error: err.message, fields: err.errors });
    console.error("[POST /api/events/sync]", err.message);
    return res.status(500).json({ ok: false, error: "Failed to store the event desk snapshot." });
  }
});

/* Past Results receipts (paper only). POST = push from emci's PC (bearer CROWD_SIGNAL_SYNC_TOKEN); GET needs the site login. */
app.post("/api/receipts/sync", async (req, res) => {
  const auth = bearerAuth(req, "CROWD_SIGNAL_SYNC_TOKEN");
  if (!auth.ok) return res.status(auth.status).json({ ok: false, error: auth.error });
  try {
    return res.status(201).json(await receipts.save(req.body));
  } catch (err) {
    if (err instanceof receipts.ReceiptsError) return res.status(400).json({ ok: false, error: err.message, fields: err.errors });
    console.error("[POST /api/receipts/sync]", err.message);
    return res.status(500).json({ ok: false, error: "Failed to store the receipts." });
  }
});

app.get("/api/receipts", async (req, res) => {
  try {
    res.set("Cache-Control", "no-store");
    const q = { ticker: String(req.query.ticker || "").toUpperCase(), topic: String(req.query.topic || ""), rank: req.query.rank, type: String(req.query.type || ""), horizon: String(req.query.horizon || "") };
    return res.json(await receipts.lookup(q));
  } catch (err) {
    if (err instanceof receipts.ReceiptsError) return res.status(400).json({ ok: false, error: err.message, fields: err.errors });
    console.error("[GET /api/receipts]", err.message);
    return res.status(500).json({ ok: false, error: "Could not load the receipts." });
  }
});

app.get("/api/calibration", async (req, res) => {
  try {
    res.set("Cache-Control", "no-store");
    return res.json({ ok: true, ...(await bandLog.summary()) });
  } catch (err) {
    console.error("[GET /api/calibration]", err.message);
    return res.status(500).json({ ok: false, error: "Could not load the range check." });
  }
});

app.get("/api/events", async (req, res) => {
  try {
    const doc = await eventDesk.latest();
    res.set("Cache-Control", "no-store");
    if (!doc) return res.status(404).json({ ok: false, error: "No event snapshot has been pushed yet." });
    return res.json(doc);
  } catch (err) {
    console.error("[GET /api/events]", err.message);
    return res.status(500).json({ ok: false, error: "Failed to load the event desk." });
  }
});

/** The 18 internal audit sections (old Event Desk) now live on /debug, owner-only (site gate ownerPathPrefixes). Reads the same /api/events. */
app.get("/debug", (req, res) => {
  res.sendFile(path.join(__dirname, "public", "events.html"));
});
app.get("/events", (req, res) => {
  res.redirect(302, "/debug");
});

/** Today board (Phase 3): reads doc.today from GET /api/events; same site login as /events. Display only, no new data path. */
app.get("/today", (req, res) => {
  res.sendFile(path.join(__dirname, "public", "today.html"));
});

/** Critical dates board (site login like /events); data comes from /api/events structure.calendar. */
app.get("/calendar", (req, res) => {
  res.sendFile(path.join(__dirname, "public", "calendar.html"));
});

/** Dial CROWD_SIGNAL_CHART (config/signalsChart.json): each open CALL/PUT ticket gets a `view` block for the pick chart. */
async function withChartViews(tickets, sample) {
  if (!signalChart.chartOn()) return tickets;
  let scoreboard = await crowdSignals.latestScoreboard().catch(() => null);
  if (sample && !scoreboard) scoreboard = crowdSignalSamples.sampleScoreboard();
  return tickets.map((t) => (t.status === "open" ? { ...t, view: signalChart.view(t, { scoreboard }) } : t));
}

app.get("/api/signals", async (req, res) => {
  try {
    const run = await crowdSignals.latestRun().catch((err) => {
      if (!crowdSignalSamples.samplesOn()) throw err;
      return null; // preview still works when the database is unreachable
    });
    if (crowdSignalSamples.wantSamples(req.query, Boolean(run))) {
      const s = crowdSignalSamples.sampleData(String(req.query.look || ""));
      return res.json({ paperOnly: true, desk: "Crowd Signal", sample: true, look: s.look, sampleNote: s.note,
        hasRealRun: Boolean(run), run: s.run, tickets: await withChartViews(s.tickets, true), chart: signalChart.chartOn() });
    }
    const tickets = await crowdSignals.listTickets({ limit: req.query.limit });
    return res.json({ paperOnly: true, desk: "Crowd Signal", sample: false, samplesAvailable: crowdSignalSamples.samplesOn(),
      run, tickets: await withChartViews(tickets, false), chart: signalChart.chartOn() });
  } catch (err) {
    console.error("[GET /api/signals]", err.message);
    return res.status(500).json({ error: "Signals are unavailable right now." });
  }
});

/** Paper desk: today's trade card + per-model scoreboard, as pushed from the PC ledger. Owner-only (gate prefix /api/signals). */
app.get("/api/signals/paper-desk", async (req, res) => {
  try {
    const doc = await crowdSignals.latestPaperDesk();
    res.set("Cache-Control", "no-store");
    if (!doc) return res.status(404).json({ ok: false, error: "No paper desk document has been pushed yet." });
    return res.json(doc);
  } catch (err) {
    console.error("[GET /api/signals/paper-desk]", err.message);
    return res.status(500).json({ error: "The paper desk is unavailable right now." });
  }
});

app.get("/api/signals/summary", async (req, res) => {
  try {
    const run = await crowdSignals.latestRun().catch((err) => {
      if (!crowdSignalSamples.samplesOn()) throw err;
      return null;
    });
    const sample = crowdSignalSamples.wantSamples(req.query, Boolean(run));
    const tickets = sample
      ? crowdSignalSamples.sampleData(String(req.query.look || "")).tickets
      : await crowdSignals.listTickets({ limit: 2000 });
    // The scoreboard is real pushed data, shown even while the sample tickets preview is on.
    let scoreboard = await crowdSignals.latestScoreboard().catch(() => null);
    // Sample preview only: with no real scoreboard pushed yet, show the sample one (marked sample: true).
    if (sample && !scoreboard) scoreboard = crowdSignalSamples.sampleScoreboard();
    if (scoreboard && scoreboard.ticker_stats) scoreboard = { ...scoreboard, ticker_stats: undefined };   // served by /api/signals/tickers
    return res.json({ paperOnly: true, sample, groups: crowdSignals.trackRecord(tickets),
      calibration: crowdSignals.calibration(tickets), scoreboard });
  } catch (err) {
    console.error("[GET /api/signals/summary]", err.message);
    return res.status(500).json({ error: "Track record is unavailable right now." });
  }
});

/* Every stock we watch (dial CROWD_SIGNAL_TICKERS, config/signalsTickers.json; lib/signalTickers.js).
 * GET /api/signals/tickers           the list
 * GET /api/signals/tickers/:ticker   one stock: readings, backtest per setup, paper results, latest pick */
async function tickerInputs(req, ticker) {
  const run = await crowdSignals.latestRun({ withChecked: true }).catch((err) => {
    if (!crowdSignalSamples.samplesOn()) throw err;
    return null;
  });
  if (crowdSignalSamples.wantSamples(req.query, Boolean(run))) {
    const s = crowdSignalSamples.sampleData(String(req.query.look || ""));
    const tickets = ticker ? s.tickets.filter((t) => t.ticker === ticker) : s.tickets;
    const x = signalTickers.sampleInputs(s.run, s.tickets, crowdSignalSamples.sampleScoreboard());
    return { sample: true, run: x.run, tickets, scoreboard: x.scoreboard };
  }
  const tickets = ticker ? await crowdSignals.listTicketsFor(ticker) : await crowdSignals.listTickets({ limit: 2000 });
  const scoreboard = await crowdSignals.latestScoreboard().catch(() => null);
  return { sample: false, run, tickets, scoreboard };
}

app.get("/api/signals/tickers", async (req, res) => {
  if (!signalTickers.tickersOn()) return res.status(404).json({ enabled: false });
  try {
    const x = await tickerInputs(req, null);
    return res.json({ enabled: true, paperOnly: true, sample: x.sample, ...signalTickers.board(x) });
  } catch (err) {
    console.error("[GET /api/signals/tickers]", err.message);
    return res.status(500).json({ error: "The stock list is unavailable right now." });
  }
});

app.get("/api/signals/tickers/:ticker", async (req, res) => {
  if (!signalTickers.tickersOn()) return res.status(404).json({ enabled: false });
  const tk = String(req.params.ticker || "").toUpperCase();
  if (!/^[A-Z][A-Z0-9.\-]{0,9}$/.test(tk)) return res.status(400).json({ error: "bad ticker" });
  try {
    const x = await tickerInputs(req, tk);
    const d = signalTickers.detail(tk, x);
    if (!d.known) return res.status(404).json({ error: "Not on the watch list." });
    if (d.latestPick && d.latestPick.status === "open") [d.latestPick] = await withChartViews([d.latestPick], x.sample);
    return res.json({ enabled: true, paperOnly: true, sample: x.sample, chart: signalChart.chartOn(), ...d });
  } catch (err) {
    console.error("[GET /api/signals/tickers/:ticker]", err.message);
    return res.status(500).json({ error: "That stock is unavailable right now." });
  }
});

app.get("/signals", (req, res) => {
  res.sendFile(path.join(__dirname, "public", "signals.html"));
});

app.get("/archive", (req, res) => {
  res.sendFile(path.join(__dirname, "public", "archive.html"));
});

/** Dev-only status page (owner login, enforced by the site gate). */
app.get("/dev-status", (req, res) => {
  res.sendFile(path.join(__dirname, "public", "dev-status.html"));
});

async function buildDevStatusPayload() {
  const sources = [];
  for (const row of sourcesRegistryRows()) {
    const used = await getUsageToday(row.id);
    const remaining =
      row.limit == null ? null : Math.max(0, Number(row.limit) - Number(used || 0));
    const smartAvailable =
      remaining == null
        ? null
        : Math.max(0, remaining - Number(row.smartRefreshReserve || 0));
    sources.push({
      ...row,
      used,
      remaining,
      smartRefreshAvailable: smartAvailable,
    });
  }

  return {
    generatedAt: new Date().toISOString(),
    aiEnabled: isAiEnabled(),
    aiPaused: isAiPaused(),
    lastBoardRefresh: await getSetting("lastBoardRefresh"),
    boardRefreshStatus: await getSetting("lastBoardRefreshStatus"),
    lastSmartRefresh: await getSetting("lastSmartRefresh"),
    lastSmartRefreshStatus: await getSetting("lastSmartRefreshStatus"),
    lastForceRefresh: await getSetting("lastForceRefresh"),
    lastForceRefreshStatus: await getSetting("lastForceRefreshStatus"),
    forceRefresh: getForceRefreshState(),
    smartRefresh: getForceRefreshState(),
    adminActionLock: getAdminActionLock(),
    deeperLook: await getDeeperLookSetting(),
    sources,
    lastCallByProvider: await getLastCallByProvider(),
    recentCalls: await getRecentApiCalls(30),
    jobs: await listJobStatuses(),
    boardLiveCount: await countLiveBoard(),
    boardMaxSize: BOARD_MAX_SIZE,
    boardCandidateCount: await countCandidates(),
    candidatePoolCap: CANDIDATE_POOL_CAP,
    discoveryPromotionBudget: await computePromotionBudget().catch(() => null),
    lastHotStockDiscoveryAt: await getSetting("lastHotStockDiscoveryAt"),
    lastHotStockDiscoveryStatus: await getSetting("lastHotStockDiscoveryStatus"),
    lastHotStockDiscovery: await getSetting("lastHotStockDiscovery"),
    boardSectionHealth: await getBoardSectionHealth().catch((err) => ({
      status: "error",
      ok: false,
      error: err.message,
    })),
    categorySummary: await buildCategorySummary().catch((err) => ({
      error: err.message,
    })),
    nullPriceCandidates: await buildNullPriceCandidatesReport().catch((err) => ({
      error: err.message,
    })),
    resetsAt: nextMidnightPacificIso(),
  };
}

/**
 * Compact per-section ticker summary for /dev-status — reuses the exact same
 * data + classification functions as /api/board (listBoardDisplayPicks,
 * reportFromCache, applyPlacementToBoardRow, partitionBoardBySection), just
 * a second lightweight call, so this can never drift out of sync with what
 * the public board actually shows.
 */
/**
 * Diagnostic panel (2026-08-19), per explicit request — surfaces candidates
 * with null price/percent_change (mostly factor/tier-sourced candidates
 * that don't get a daily price refresh yet — a known, deliberately
 * deferred gap, not a bug). For manual review, not a functional fix.
 */
async function buildNullPriceCandidatesReport() {
  const rows = await dbAll(
    `SELECT ticker, source, tier, factor_tag, discovered_at, last_seen_at
     FROM board_picks
     WHERE status = 'candidate' AND (price IS NULL OR percent_change IS NULL)
     ORDER BY discovered_at DESC
     LIMIT 500`
  );
  return {
    count: rows.length,
    tickers: rows.map((r) => ({
      ticker: r.ticker,
      source: r.source,
      tier: r.tier,
      factorTag: r.factor_tag,
      discoveredAt: r.discovered_at,
      lastSeenAt: r.last_seen_at,
    })),
  };
}

async function buildCategorySummary() {
  const picks = await listBoardDisplayPicks();
  const board = [];
  for (const pick of picks) {
    const report = await reportFromCache(pick.ticker, "long");
    if (!report) continue;
    board.push(applyPlacementToBoardRow(pick, report, "long"));
  }
  const partitioned = partitionBoardBySection(board);
  const summarize = (rows) =>
    (rows || [])
      .slice()
      .sort((a, b) => (b.sectionRank || 0) - (a.sectionRank || 0))
      .map((r) => r.ticker);

  return {
    long: {
      count: (partitioned[BOARD_SECTIONS.LONG] || []).length,
      tickers: summarize(partitioned[BOARD_SECTIONS.LONG]),
    },
    short: {
      count: (partitioned[BOARD_SECTIONS.SHORT] || []).length,
      tickers: summarize(partitioned[BOARD_SECTIONS.SHORT]),
    },
    penny: {
      count: (partitioned[BOARD_SECTIONS.PENNY] || []).length,
      tickers: summarize(partitioned[BOARD_SECTIONS.PENNY]),
    },
    unclassified: {
      count: (partitioned[BOARD_SECTIONS.UNCLASSIFIED] || []).length,
      tickers: (partitioned[BOARD_SECTIONS.UNCLASSIFIED] || []).map(
        (r) => r.ticker
      ),
    },
  };
}

app.get("/api/dev/status", async (req, res) => {
  if (!devAuthOk(req)) return rejectDevUnauthorized(res);
  try {
    return res.json(await buildDevStatusPayload());
  } catch (err) {
    console.error("[GET /api/dev/status]", err.message);
    return res.status(500).json({ error: "Failed to load dev status." });
  }
});

/**
 * TEMPORARY — re-added for one more GOOGL/EBAY trace pass now that the AV
 * key has a fresh, unused daily quota. Calls the real refreshBoard({force})
 * path (same one persistLongTermVerdict/screenLongTermCandidate runs
 * through — /api/admin/force-refresh's smartRefreshAll() does NOT touch
 * this path, so that endpoint can't substitute for this check). Snapshots
 * GOOGL/EBAY's full long_term_detail_json fundamentals before and after so
 * cash flow / total debt / cash-on-hand filling in is visible directly.
 * Accepts GET (open the URL directly in a browser, ?tickers=A,B to
 * override) or POST (body {tickers:[...]})  — same password gate as
 * /api/dev/status. Remove once the trace is done.
 */
async function handleTriggerRefreshBoard(req, res) {
  if (!devAuthOk(req)) return rejectDevUnauthorized(res);
  if (isAiPaused()) {
    return res.status(503).json(aiPausedBody());
  }
  try {
    const rawTickers = Array.isArray(req.body?.tickers) && req.body.tickers.length
      ? req.body.tickers
      : typeof req.query?.tickers === "string" && req.query.tickers.trim()
      ? req.query.tickers.split(",")
      : ["GOOGL", "EBAY"];
    const tickers = rawTickers.map((t) => String(t).trim().toUpperCase());

    const snapshot = async () => {
      const rows = {};
      for (const ticker of tickers) {
        const row = await dbGet(
          `SELECT ticker, status, board_section, long_term_verdict, long_term_detail_json FROM board_picks WHERE ticker = ?`,
          [ticker]
        );
        let fundamentals = null;
        try {
          fundamentals = row?.long_term_detail_json
            ? JSON.parse(row.long_term_detail_json)?.fundamentals ?? null
            : null;
        } catch {
          fundamentals = { parseError: true };
        }
        rows[ticker] = row
          ? {
              status: row.status,
              boardSection: row.board_section,
              longTermVerdict: row.long_term_verdict,
              fundamentals,
            }
          : null;
      }
      return rows;
    };

    const before = await snapshot();
    const avBefore = await getUsageToday(PROVIDERS.ALPHA);

    const board = await refreshBoard({ force: true });

    const after = await snapshot();
    const avAfter = await getUsageToday(PROVIDERS.ALPHA);

    return res.json({
      generatedAt: new Date().toISOString(),
      avUsageBefore: avBefore,
      avUsageAfter: avAfter,
      avCallsThisRun: avAfter - avBefore,
      boardRefreshSummary: {
        status: board?.boardRefreshStatus,
        tickerCount: board?.tickerCount,
        successes: board?.successes,
        fetched: board?.fetched,
        cacheReused: board?.cacheReused,
      },
      before,
      after,
    });
  } catch (err) {
    console.error("[/api/dev/trigger-refresh-board]", err.message);
    return res.status(500).json({ error: err.message });
  }
}

app.get("/api/dev/trigger-refresh-board", handleTriggerRefreshBoard);
app.post("/api/dev/trigger-refresh-board", handleTriggerRefreshBoard);

/**
 * TEMPORARY — removes only tickers this trace test seeded (source =
 * 'trace_test'), plus their cache rows, so nothing artificial is left on
 * the live board. Refuses to touch a ticker not tagged with that source.
 * Same password gate as /api/dev/status. Remove once the trace is done.
 */
app.post("/api/dev/cleanup-trace-tickers", async (req, res) => {
  if (!devAuthOk(req)) return rejectDevUnauthorized(res);
  try {
    const { dbAll, dbRun } = require("./db/schema");
    const tickers = Array.isArray(req.body?.tickers) && req.body.tickers.length
      ? req.body.tickers
      : ["GOOGL", "EBAY"];
    const results = [];
    for (const raw of tickers) {
      const ticker = String(raw).trim().toUpperCase();
      const rows = await dbAll(
        `SELECT ticker FROM board_picks WHERE ticker = ? AND source = 'trace_test'`,
        [ticker]
      );
      if (!rows.length) {
        results.push({ ticker, action: "skipped", reason: "not a trace_test row" });
        continue;
      }
      await dbRun(`DELETE FROM board_picks WHERE ticker = ?`, [ticker]);
      await dbRun(`DELETE FROM long_term_fundamentals_cache WHERE primary_ticker = ?`, [ticker]);
      await dbRun(`DELETE FROM stock_reports WHERE ticker = ?`, [ticker]);
      await dbRun(`DELETE FROM ai_reports WHERE ticker = ?`, [ticker]);
      await dbRun(`DELETE FROM price_history_log WHERE ticker = ?`, [ticker]);
      results.push({ ticker, action: "removed" });
    }
    return res.json({ generatedAt: new Date().toISOString(), results });
  } catch (err) {
    console.error("[POST /api/dev/cleanup-trace-tickers]", err.message);
    return res.status(500).json({ error: err.message });
  }
});

/** Reclassify live board from cache + run integrity self-check (dev only). */
app.post("/api/dev/board-section-check", async (req, res) => {
  if (!devAuthOk(req)) return rejectDevUnauthorized(res);
  try {
    const allowBackfill = Boolean(req.body?.allowBackfill);
    const reclass = await reclassifyLiveBoard({
      allowBackfill,
      updateStatus: Boolean(req.body?.updateStatus),
    });
    const check = await validateBoardSectionIntegrity({ recordJob: true });
    return res.json({ ok: check.ok, reclass, check });
  } catch (err) {
    console.error("[POST /api/dev/board-section-check]", err.message);
    return res.status(500).json({ error: err.message || "Board section check failed." });
  }
});

async function handleSmartRefresh(req, res) {
  if (!devAuthOk(req)) return rejectDevUnauthorized(res);
  try {
    const preview = Boolean(req.body?.preview) || !Boolean(req.body?.confirm);
    if (preview && !req.body?.confirm) {
      const result = await previewSmartRefresh();
      return res.json(result);
    }

    const lock = getAdminActionLock();
    if (lock.inProgress) {
      return res.status(409).json({
        ok: false,
        alreadyRunning: true,
        action: lock.action,
        startedAt: lock.startedAt,
        message: lock.message,
        lastResult: getForceRefreshState().lastResult,
      });
    }
    const result = await forceRefreshAll();
    if (result.alreadyRunning) {
      return res.status(409).json(result);
    }
    return res.json(result);
  } catch (err) {
    console.error("[POST smart-refresh]", err.message);
    return res.status(500).json({
      ok: false,
      error: "Smart refresh failed.",
      detail: err.message,
    });
  }
}

app.post("/api/admin/force-refresh", handleSmartRefresh);
app.post("/api/admin/smart-refresh", handleSmartRefresh);

app.post("/api/dev/deeper-look-enabled", async (req, res) => {
  if (!devAuthOk(req)) return rejectDevUnauthorized(res);
  try {
    const enabled = Boolean(req.body?.enabled);
    const result = await setDeeperLookEnabled(enabled);
    return res.json(result);
  } catch (err) {
    console.error("[POST /api/dev/deeper-look-enabled]", err.message);
    if (err.code === AI_PAUSED_CODE) {
      return res.status(503).json(aiPausedBody());
    }
    if (err.code === "not_configured") {
      return res.status(400).json({ error: err.message, code: err.code });
    }
    if (err.code === "unhealthy") {
      return res.status(400).json({
        error: err.message,
        code: err.code,
        health: err.health || null,
      });
    }
    return res.status(500).json({ error: "Failed to update Deeper Look setting." });
  }
});

app.get("/api/admin/force-refresh", async (req, res) => {
  if (!devAuthOk(req)) return rejectDevUnauthorized(res);
  return res.json(getForceRefreshState());
});

app.get("/api/recent", async (req, res) => {
  try {
    const mode = normalizeMode(req.query.mode);
    const rows = await dbAll(
      `SELECT ticker, data_json, last_updated
       FROM stock_reports
       ORDER BY last_updated DESC
       LIMIT 20`
    );

    const recent = [];
    for (const row of rows) {
      const report = await reportFromCache(row.ticker, mode);
      if (!report) continue;
      let pick = null;
      try {
        pick = await getPick(row.ticker);
      } catch {
        pick = null;
      }
      const placement = assessBoardPlacement(pick || { ticker: row.ticker }, report);
      report.boardSection = placement.boardSection;
      report.sectionRank = placement.sectionRank;
      report.longTermEligible = placement.longTermEligible;

      // Gate recent list to the active tab's categories (no ungated cross-leak).
      if (mode === "long" && placement.boardSection !== BOARD_SECTIONS.LONG) {
        continue;
      }
      if (
        mode === "short" &&
        placement.boardSection !== BOARD_SECTIONS.SHORT &&
        placement.boardSection !== BOARD_SECTIONS.PENNY
      ) {
        continue;
      }

      recent.push({
        ticker: row.ticker,
        mode,
        boardSection: placement.boardSection,
        sectionRank: placement.sectionRank,
        lastUpdated: row.last_updated,
        report,
        raw: parseJsonSafe(row.data_json),
      });
      if (recent.length >= 10) break;
    }

    return res.json(recent);
  } catch (err) {
    console.error("[GET /api/recent]", err.message);
    return res.status(500).json({ error: "Failed to load recent stocks." });
  }
});

app.post("/api/watchlist", async (req, res) => {
  try {
    const ticker = String(req.body?.ticker || "")
      .trim()
      .toUpperCase();

    if (!ticker) {
      return res.status(400).json({ error: "Body field 'ticker' is required." });
    }

    const starredAt = new Date().toISOString();
    await dbRun(
      `INSERT OR REPLACE INTO watchlist (ticker, starred_at) VALUES (?, ?)`,
      [ticker, starredAt]
    );

    return res.status(201).json({
      ticker,
      starredAt,
      message: `${ticker} added to watchlist.`,
    });
  } catch (err) {
    console.error("[POST /api/watchlist]", err.message);
    return res.status(500).json({ error: "Failed to add to watchlist." });
  }
});

app.get("/api/watchlist", async (req, res) => {
  try {
    const mode = normalizeMode(req.query.mode);
    const rows = await dbAll(
      `SELECT ticker, starred_at FROM watchlist ORDER BY starred_at DESC`
    );

    const watchlist = [];
    for (const row of rows) {
      watchlist.push({
        ticker: row.ticker,
        starredAt: row.starred_at,
        report: await reportFromCache(row.ticker, mode),
      });
    }

    return res.json(watchlist);
  } catch (err) {
    console.error("[GET /api/watchlist]", err.message);
    return res.status(500).json({ error: "Failed to load watchlist." });
  }
});

async function start() {
  await initSchema();
  try {
    await ensureDeeperLookTable();
    await clearFailedDeeperLooks();
  } catch (err) {
    console.warn("[startup] deeper look table:", err.message);
  }
  try {
    await ensureApiCallLogTable();
  } catch (err) {
    console.warn("[startup] api_call_log table:", err.message);
  }
  try {
    await require("./services/assessments").ensureAssessmentTables();
    await require("./services/deskPrices").ensureDeskPriceTable();
    await require("./services/deskBoard").ensureDeskBoardTable();
    await require("./services/proposals").ensureProposalTables();
    await require("./services/deskOptions").ensureDeskOptionsTables();
  } catch (err) {
    console.warn("[startup] assessment tables:", err.message);
  }
  try {
    await ensurePaperRunTables();
    const seed = await seedPaperRunIfEmpty();
    console.log(
      seed.seeded
        ? `[startup] paper run seeded from data/paper-run-seed.json (day ${seed.day}, ${seed.accounts} accounts)`
        : `[startup] paper run seed skipped (${seed.reason})`
    );
  } catch (err) {
    console.warn("[startup] paper run table:", err.message);
  }

  app.listen(PORT, () => {
    console.log(`Ledger server listening on http://localhost:${PORT}`);
    console.log(
      isAiEnabled()
        ? "[aiEnabled] AI_ENABLED=1 — Gemini/Claude calls are on"
        : `[aiEnabled] AI paused (${aiPausedReason()}) — no Gemini/Anthropic calls; paper sync still works`
    );

    cron.schedule("0 7 * * *", () => {
      (async () => {
        if (isAiPaused()) {
          logPausedOnce("cron.07:00");
          console.log(`[cron 07:00] AI work skipped — ${aiPausedReason()}`);
          await recordJobRun("daily_board_refresh", {
            ok: true,
            summary: `skipped — ${AI_PAUSED_LABEL}`,
          }).catch(() => {});
          // Prices are plumbing, not AI: pull them anyway (Stock Desk ruling B1).
          const prices = await runPriceRefresh({ jobId: "price_refresh_0700", force: true });
          console.log("[cron 07:00 price-only]", prices.summary);
          return;
        }
        // Discover first (board membership), then forced refresh fills/analyzes
        // the live set — same order as the intended Discover → Sort → Fetch pipeline.
        let discovery = null;
        try {
          discovery = await discoverHotStocks({ warmReports: true });
          console.log(
            "[cron discoverHotStocks]",
            discovery?.ok ? "ok" : discovery?.error || "done",
            discovery?.summary || ""
          );
          await recordJobRun("daily_discovery", {
            ok: Boolean(discovery?.ok !== false && !discovery?.error),
            summary: discovery?.error
              ? `failed: ${discovery.error}`
              : `added=${Array.isArray(discovery?.added) ? discovery.added.length : 0} · rePromoted=${Array.isArray(discovery?.rePromoted) ? discovery.rePromoted.length : 0} · archived=${Array.isArray(discovery?.archived) ? discovery.archived.length : 0}`,
            detail: discovery,
          });
        } catch (err) {
          console.error("[cron discoverHotStocks]", err.message);
          await recordJobRun("daily_discovery", {
            ok: false,
            summary: `failed: ${err.message}`,
          }).catch(() => {});
        }

        const board = await refreshBoard({ force: true });
        await resolveOldRecommendations();
        let moodOk = true;
        let tidbitOk = true;
        try {
          const { refreshMarketMood } = require("./services/marketMood");
          await refreshMarketMood();
        } catch (err) {
          moodOk = false;
          console.error("[cron marketMood]", err.message);
        }
        try {
          const { ensureTidbitBatch } = require("./services/didYouKnow");
          await ensureTidbitBatch();
        } catch (err) {
          tidbitOk = false;
          console.error("[cron didYouKnow]", err.message);
        }
        await recordJobRun("daily_board_refresh", {
          ok:
            board?.alreadyRunning !== true &&
            board?.boardRefreshStatus !== "failed" &&
            board?.boardRefreshStatus !== "failed_rate_limit",
          summary: `discovery=${discovery?.ok === false ? "fail" : "ok"}; board=${board?.boardRefreshStatus}; ok=${board?.successes}/${board?.tickerCount}; failures=${Array.isArray(board?.failures) ? board.failures.length : 0}; reserveSkips=${Array.isArray(board?.reserveSkips) ? board.reserveSkips.length : 0}; mood=${moodOk ? "ok" : "fail"}; tidbits=${tidbitOk ? "ok" : "fail"}`,
          detail: {
            discovery,
            board,
            moodOk,
            tidbitOk,
          },
        });
      })().catch(async (err) => {
        console.error("[cron refreshBoard]", err.message);
        try {
          await recordJobRun("daily_board_refresh", {
            ok: false,
            summary: `failed: ${err.message}`,
          });
        } catch {
          /* ignore */
        }
      });
    });
    console.log(
      "[cron] Scheduled discoverHotStocks then refreshBoard({force}) + resolve + marketMood + didYouKnow at 07:00 (quota-reserve + admin lock)"
    );

    // Lightweight 1pm retry — only morning failures, not a second full pass.
    cron.schedule("0 13 * * *", () => {
      (async () => {
        if (isAiPaused()) {
          logPausedOnce("cron.13:00");
          console.log(`[cron 13:00] AI retry skipped — ${aiPausedReason()}`);
          await recordJobRun("news_catchup_1pm", {
            ok: true,
            summary: `skipped — ${AI_PAUSED_LABEL}`,
          }).catch(() => {});
          // Retry only prices the 07:00 run missed (stale ones), no AI.
          const prices = await runPriceRefresh({ jobId: "price_refresh_1300", force: false });
          console.log("[cron 13:00 price-only]", prices.summary);
          return;
        }
        const result = await retryMorningFailures();
        console.log(
          "[cron retryMorningFailures]",
          result?.message || result?.reason || "done"
        );
      })().catch(async (err) => {
        console.error("[cron retryMorningFailures]", err.message);
        try {
          await recordJobRun("news_catchup_1pm", {
            ok: false,
            summary: `failed: ${err.message}`,
          });
        } catch {
          /* ignore */
        }
      });
    });
    console.log(
      "[cron] Scheduled 1pm morning-failure retry (retryMorningFailures) at 13:00"
    );

    // Standalone daily board-section integrity guardrail (cache-only; no market APIs).
    cron.schedule("15 8 * * *", () => {
      (async () => {
        const result = await syncBoardSectionsAfterJob("daily_cron");
        console.log(
          "[cron boardSectionSelfCheck]",
          result?.check?.ok === false
            ? "FAIL"
            : result?.error
              ? `error:${result.error}`
              : "ok",
          result?.reclass?.counts || ""
        );
      })().catch(async (err) => {
        console.error("[cron boardSectionSelfCheck]", err.message);
        try {
          await recordJobRun("board_section_self_check", {
            ok: false,
            summary: `failed: ${err.message}`,
          });
        } catch {
          /* ignore */
        }
      });
    });
    console.log(
      "[cron] Scheduled board section self-check daily at 08:15 (also runs after refresh/discovery/smart-refresh)"
    );

    cron.schedule("0 4 1 * *", () => {
      (async () => {
        const result = await cleanupStaleCache();
        await recordJobRun("monthly_cleanup_probe", {
          ok: true,
          summary: `deleted≈${result?.deleted ?? "?"} · archivePurged=${result?.archiveCleanup?.purged?.removed?.length ?? 0} · archiveTrimmed=${result?.archiveCleanup?.trimmed?.trimmed?.length ?? 0} · probe=${result?.capabilityProbe ? "ran" : "n/a"}`,
          detail: result,
        });
      })().catch(async (err) => {
        console.error("[cron cleanupStaleCache]", err.message);
        try {
          await recordJobRun("monthly_cleanup_probe", {
            ok: false,
            summary: `failed: ${err.message}`,
          });
        } catch {
          /* ignore */
        }
      });
    });
    console.log(
      "[cron] Scheduled cleanupStaleCache + joke pool + capabilityProbe monthly (1st, 04:00)"
    );

    // One-shot heal after shared-fetch merge: drop fallback ai_reports, mark flat
    // prices stale (keep quotes), restore any wiped quotes from legacy cache, then refresh.
    (async () => {
      // While AI is paused, do not spend Gemini (or Anthropic) on boot repair.
      // Stored reports stay as they are; paper sync is unaffected.
      if (isAiPaused()) {
        logPausedOnce("startup.aiRepair");
        console.log(
          `[startup] AI paused (${aiPausedReason()}) — skipping refreshBoard heal and missing-analysis repair`
        );
        return;
      }

      const healKey = "sharedCacheHeal_v2";
      const already = await getSetting(healKey);
      if (already) {
        console.log(`[startup] ${healKey} already done at ${already}`);
        const row = await dbGet(`SELECT COUNT(*) AS n FROM board_picks`);
        const count = Number(row?.n || 0);
        if (count === 0) {
          console.log("[startup] board_picks empty — running refreshBoard once");
          await refreshBoard();
        }
      } else {
        console.log(
          "[startup] Running shared-cache heal v2 (invalidate fallbacks, restore quotes, refreshBoard)"
        );
        console.log(
          `[startup] twelve_data key present=${hasSourceKey("twelve_data")} marketaux=${hasSourceKey("marketaux")} gemini=${hasSourceKey("gemini")}`
        );
        const result = await invalidateBoardStaleCaches();
        await refreshBoard();
        await setSetting(healKey, new Date().toISOString());
        console.log(
          `[startup] shared-cache heal v2 complete — aiDeleted=${result.aiDeleted}, priceInvalidated=${result.priceInvalidated}, quotesRestored=${result.quotesRestored}`
        );
      }

      // Heal live board tickers still missing a valid ai_reports row (e.g. JPM left
      // pending after an earlier fallback-heal). Price cache hits → Gemini only.
      const missHealKey = "missingAnalysisHeal_v1";
      const missAlready = await getSetting(missHealKey);
      if (missAlready) {
        console.log(`[startup] ${missHealKey} already done at ${missAlready}`);
        return;
      }
      const liveTickers = await getActiveBoardTickers();
      const missing = [];
      for (const ticker of liveTickers) {
        const summary = await getCachedSummary(ticker);
        if (!summary) missing.push(ticker);
      }
      if (!missing.length) {
        await setSetting(missHealKey, new Date().toISOString());
        console.log(`[startup] ${missHealKey}: nothing missing`);
        return;
      }
      console.log(
        `[startup] ${missHealKey}: re-analyzing ${missing.join(", ")}`
      );
      for (const ticker of missing) {
        try {
          await getStockReport(ticker, "long", { skipPeers: false });
        } catch (err) {
          console.warn(
            `[startup] ${missHealKey} failed for ${ticker}:`,
            err.message
          );
        }
      }
      await setSetting(missHealKey, new Date().toISOString());
      console.log(`[startup] ${missHealKey} complete`);
    })().catch((err) => {
      console.error("[startup] shared-cache heal failed:", err.message);
    });
  });
}

// Tests require this file for `app` without starting the server or crons.
if (require.main === module) {
  start().catch((err) => {
    console.error("[startup] Failed to start server:", err.message);
    process.exit(1);
  });
}

module.exports = { app };
