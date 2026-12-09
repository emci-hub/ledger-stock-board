/**
 * Persist last-run metadata for scheduled / manual jobs (shown on /dev-status).
 */
const { getSetting, setSetting } = require("./usage");

const JOB_DEFS = [
  {
    id: "daily_board_refresh",
    name: "7am board refresh",
    schedule: "0 7 * * * (server local / UTC on Render)",
    enabled: true,
    description:
      "discoverHotStocks then one full refreshBoard({force}) of the live board (quota-reserve gated + shared admin lock) + resolve + marketMood + didYouKnow; morning failures logged for 1pm retry",
  },
  {
    id: "news_catchup_1pm",
    name: "1pm morning-failure retry",
    schedule: "0 13 * * * (server local / UTC on Render)",
    enabled: true,
    description:
      "Lightweight retry of tickers/fields that failed the 7am full refresh only — not a second full board pass",
  },
  {
    id: "price_refresh_0700",
    name: "7am price-only refresh (AI paused)",
    schedule: "0 7 * * * UTC, only while AI_ENABLED is off",
    enabled: true,
    description:
      "Twelve Data daily bars for the live board into the cache + price_history_log. No discovery, no AI. With AI on, the 7am board refresh pulls prices instead.",
  },
  {
    id: "price_refresh_1300",
    name: "1pm price-only retry (AI paused)",
    schedule: "0 13 * * * UTC, only while AI_ENABLED is off",
    enabled: true,
    description: "Re-pulls only prices that are still stale after 7am. No AI.",
  },
  {
    id: "daily_discovery",
    name: "Daily hot-stock discovery",
    schedule: "daily with 7am refresh (after board refresh)",
    enabled: true,
    description:
      "discoverHotStocks via FMP free movers → Stage 1 candidate upsert (all unique) → Stage 2 resource-bound promote (TD/MX/AV reserves); BOARD_MAX_SIZE archive/re-promote.",
  },
  {
    id: "monthly_cleanup_probe",
    name: "Monthly cleanup + capability probe",
    schedule: "0 4 1 * * (1st of month 04:00)",
    enabled: true,
    description: "cleanupStaleCache + joke pool + capabilityProbe + archive 90d/40-cap",
  },
  {
    id: "manual_force_refresh",
    name: "Manual smart refresh",
    schedule: "on demand (dev-status only)",
    enabled: true,
    description:
      "Quota-aware priority waterfall with per-source reserves (AV keeps 3 for live searches). Board gaps → recent → archive.",
  },
  {
    id: "board_section_self_check",
    name: "Board section self-check",
    schedule: "after refresh/discovery/smart-refresh + daily 08:15",
    enabled: true,
    description:
      "Re-persists boardSection via assessBoardPlacement for live+archived display tickers; validates exactly one section each; flags penny criteria sitting in long/short.",
  },
];

function settingKey(jobId) {
  return `jobRun:${jobId}`;
}

async function recordJobRun(jobId, result = {}) {
  const payload = {
    jobId,
    finishedAt: new Date().toISOString(),
    ok: result.ok !== false,
    summary: result.summary || null,
    detail: result.detail || null,
  };
  await setSetting(settingKey(jobId), JSON.stringify(payload));
  return payload;
}

async function getJobRun(jobId) {
  const raw = await getSetting(settingKey(jobId));
  if (!raw) return null;
  try {
    return JSON.parse(raw);
  } catch {
    return { finishedAt: raw, ok: null, summary: raw };
  }
}

async function listJobStatuses() {
  const out = [];
  for (const def of JOB_DEFS) {
    let last = await getJobRun(def.id);
    // Backfill 7am job row from legacy settings when no structured run yet.
    if (!last && def.id === "daily_board_refresh") {
      const at = await getSetting("lastBoardRefresh");
      const status = await getSetting("lastBoardRefreshStatus");
      if (at) {
        last = {
          finishedAt: at,
          ok: status === "full_success" || status === "partial",
          summary: status ? `boardRefreshStatus=${status} (from app_settings)` : null,
        };
      }
    }
    if (!last && def.id === "daily_discovery") {
      const at = await getSetting("lastHotStockDiscoveryAt");
      const status = await getSetting("lastHotStockDiscoveryStatus");
      if (at) {
        last = {
          finishedAt: at,
          ok: !status || !String(status).startsWith("failed"),
          summary: status ? `status=${status}` : null,
        };
      }
    }
    if (!last && def.id === "manual_force_refresh") {
      const at =
        (await getSetting("lastSmartRefresh")) ||
        (await getSetting("lastForceRefresh"));
      const status =
        (await getSetting("lastSmartRefreshStatus")) ||
        (await getSetting("lastForceRefreshStatus"));
      if (at) {
        last = {
          finishedAt: at,
          ok: status === "ok" || status === "full_success" || status === "partial",
          summary: status ? `status=${status}` : null,
        };
      }
    }
    out.push({
      ...def,
      lastRunAt: last?.finishedAt || null,
      lastOk: last == null ? null : Boolean(last.ok),
      lastSummary: last?.summary || null,
      lastDetail: last?.detail || null,
    });
  }
  return out;
}

module.exports = {
  JOB_DEFS,
  recordJobRun,
  getJobRun,
  listJobStatuses,
};
