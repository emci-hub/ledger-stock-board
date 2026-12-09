/**
 * Stock Desk Phase 3 — the owner's PC pushes EOD closes here.
 *   POST /api/desk/prices   Bearer DESK_PRICE_TOKEN   { source, closes: [{ticker, date, close}] }
 *   POST /api/desk/options  Bearer DESK_PRICE_TOKEN   { source, rows: [crowd-data option columns] } (Phase 6)
 *   GET  /api/desk/tickers  Bearer DESK_PRICE_TOKEN   tickers that have a live record (what to pull)
 * Unset token = 503 (fails closed, same pattern as the paper sync).
 */
const express = require("express");
const { whichToken } = require("../lib/tokenAuth");
const prices = require("../services/deskPrices");
const options = require("../services/deskOptions");
const RULES = require("../config/deskPrices.json");
const { dbAll } = require("../db/schema");
const { ensureAssessmentTables } = require("../services/assessments");

const TOKEN = "DESK_PRICE_TOKEN";
const router = express.Router();

router.post("/api/desk/prices", async (req, res) => {
  const auth = whichToken(req, [TOKEN]);
  if (!auth.ok) return res.status(auth.status).json({ ok: false, error: auth.error });
  if (Number(req.headers["content-length"] || 0) > RULES.maxBodyKb * 1024) {
    return res.status(413).json({ ok: false, error: "Push too large; split it." });
  }
  try {
    return res.status(201).json(await prices.storeCloses(req.body));
  } catch (err) {
    if (err instanceof prices.DeskPriceError) {
      return res.status(err.status).json({ ok: false, error: err.message, fields: err.fields });
    }
    console.error("[POST /api/desk/prices]", err.message);
    return res.status(500).json({ ok: false, error: "Failed to store closes." });
  }
});

router.post("/api/desk/options", async (req, res) => {
  const auth = whichToken(req, [TOKEN]);
  if (!auth.ok) return res.status(auth.status).json({ ok: false, error: auth.error });
  try {
    return res.status(201).json(await options.storeQuotes(req.body));
  } catch (err) {
    if (err instanceof options.DeskOptionsError) {
      return res.status(err.status).json({ ok: false, error: err.message, fields: err.fields });
    }
    console.error("[POST /api/desk/options]", err.message);
    return res.status(500).json({ ok: false, error: "Failed to store option quotes." });
  }
});

router.get("/api/desk/tickers", async (req, res) => {
  const auth = whichToken(req, [TOKEN]);
  if (!auth.ok) return res.status(auth.status).json({ ok: false, error: auth.error });
  try {
    await ensureAssessmentTables();
    const rows = await dbAll(`SELECT DISTINCT ticker FROM assessment_records WHERE status = 'live' ORDER BY ticker`);
    return res.json({ ok: true, tickers: rows.map((r) => r.ticker) });
  } catch (err) {
    console.error("[GET /api/desk/tickers]", err.message);
    return res.status(500).json({ ok: false, error: "Failed to list tickers." });
  }
});

module.exports = router;
