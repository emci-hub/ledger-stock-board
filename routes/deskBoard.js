/**
 * Stock Desk board (Phase 4). Both behind the site gate (family login is enough:
 * the board shows what the cards show, nothing owner-only).
 *   GET /desk             the board page
 *   GET /api/desk-board   the board's data
 *
 * The order comes from lib/faceCard/board.js (four published drivers only).
 * When the order changes, one stamped row is added to the re-sort log.
 */
const path = require("path");
const express = require("express");

const { buildBoard, BOARD } = require("../lib/faceCard/board");
const { validateRecord } = require("../lib/faceCard/record");
const { computeCard } = require("../lib/faceCard/card");
const { stateSince } = require("../services/assessments");
const deskPrices = require("../services/deskPrices");
const deskBoard = require("../services/deskBoard");
const { loadRecord, listRecordTickers, applyPushedClose, priceView } = require("./faceCard");

const ROOT = path.join(__dirname, "..");

/** One board entry per ticker with a valid record. Invalid records are listed, never ranked. */
async function gatherEntries(now) {
  const entries = [];
  const skipped = [];
  for (const ticker of await listRecordTickers()) {
    const found = await loadRecord(ticker);
    if (!found) continue;
    const problems = validateRecord(found.record);
    if (problems.length) {
      skipped.push({ ticker, reason: "record incomplete", fields: problems });
      continue;
    }
    const at = found.sample && found.record._now ? new Date(found.record._now) : now;
    let history = { source: null, closes: [] };
    if (!found.sample) {
      try {
        history = await deskPrices.getHistory(ticker);
      } catch (err) {
        console.warn("[desk-board] price history:", err.message);
      }
    }
    const { record, pushed } = applyPushedClose(found.record, history, at);
    const closes = history.closes || [];
    // "Entering" needs the close before the one being priced, and only when a pushed close prices the card.
    const prevClose = pushed && closes.length > 1 ? closes[closes.length - 2].close : null;
    let since = null;
    if (found.meta) {
      try {
        since = await stateSince(ticker);
      } catch (err) {
        console.warn("[desk-board] state since:", err.message);
      }
    }
    let gradeExpired = false;
    try {
      gradeExpired = Boolean(computeCard(record, at).expiry?.expired);
    } catch {
      gradeExpired = false;
    }
    entries.push({
      record,
      now: at,
      sample: found.sample,
      price: priceView(record, pushed, { sample: found.sample, now: at }),
      prevClose,
      stateSince: since,
      version: found.meta ? found.meta.version : null,
      gradeExpired,
    });
  }
  return { entries, skipped };
}

const router = express.Router();

router.get("/desk", (req, res) => {
  res.sendFile(path.join(ROOT, "public", "desk.html"));
});

router.get("/api/desk-board", async (req, res) => {
  const now = new Date();
  try {
    const { entries, skipped } = await gatherEntries(now);
    const previous = await deskBoard.latestSort();
    const board = buildBoard(entries, { now, previous });
    let stamp = previous ? { at: previous.sortedAt, reason: previous.reason } : null;
    if (board.changed) {
      const reason = board.reason || "first sort";
      await deskBoard.appendSort({ sortedAt: board.computedAt, order: board.order, snap: board.snap, reason });
      stamp = { at: board.computedAt, reason };
    }
    return res.json({
      ok: true,
      board: {
        asOf: board.computedAt,
        lastResort: stamp,
        sortRule: BOARD.sortRule,
        drivers: BOARD.drivers,
        windowsDays: BOARD.windowsDays,
        hotRowMax: BOARD.hotRowMax,
        hot: board.hot,
        digest: board.digest,
        sections: board.sections,
        skipped,
      },
    });
  } catch (err) {
    console.error("[GET /api/desk-board]", err.message);
    return res.status(503).json({ ok: false, error: "The board is unavailable right now." });
  }
});

module.exports = router;
module.exports.gatherEntries = gatherEntries;
