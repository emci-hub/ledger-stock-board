/**
 * Stock Desk Phase 2 API (Part 5 R1–R6). The site gate lets these paths through;
 * every handler here checks its own credential and fails closed.
 *
 *   POST /api/assessments               owner token → live record · agent token → draft
 *   POST /api/assessments/:id/approve   owner token only (the site login never approves, R5)
 *   POST /api/assessments/proposals     owner or agent token → a flagged proposal (Phase 5)
 *   GET  /api/assessments/drafts        owner token or owner login
 *   GET  /api/assessments/:ticker/history  owner token or owner login
 */
const express = require("express");
const { whichToken } = require("../lib/tokenAuth");
const { normalizeTicker } = require("../lib/faceCard/record");
const svc = require("../services/assessments");
const proposals = require("../services/proposals");
const RULES = require("../config/assessments.json");

const OWNER = "ASSESSMENT_OWNER_TOKEN";
const AGENT = "ASSESSMENT_AGENT_TOKEN";

function credentialFor(req, allowed) {
  const t = whichToken(req, allowed);
  if (!t.ok) return t;
  return { ok: true, credential: t.which === OWNER ? "owner" : "agent" };
}

function fail(res, err) {
  if (err instanceof svc.AssessmentError) {
    return res.status(err.status).json({ ok: false, error: err.message, ...(err.fields ? { fields: err.fields } : {}) });
  }
  console.error("[assessments]", err.message);
  return res.status(500).json({ ok: false, error: "Assessment store failed." });
}

/** Owner login (cookie set by the site gate) or the owner token. */
function ownerRead(req) {
  if (req.siteSession && req.siteSession.role === "owner") return { ok: true };
  return credentialFor(req, [OWNER]);
}

const router = express.Router();

router.post("/api/assessments", async (req, res) => {
  if (Number(req.headers["content-length"] || 0) > RULES.maxBodyKb * 1024) {
    return res.status(413).json({ ok: false, error: "Record too large." });
  }
  const auth = credentialFor(req, [OWNER, AGENT]);
  if (!auth.ok) return res.status(auth.status).json({ ok: false, error: auth.error });
  try {
    const out = await svc.submitRecord({
      credential: auth.credential,
      agentName: req.body?.agent,
      record: req.body?.record,
      reason: req.body?.reason,
    });
    return res.status(201).json(out);
  } catch (err) {
    return fail(res, err);
  }
});

router.post("/api/assessments/proposals", async (req, res) => {
  if (Number(req.headers["content-length"] || 0) > RULES.maxBodyKb * 1024) {
    return res.status(413).json({ ok: false, error: "Proposal too large." });
  }
  const auth = credentialFor(req, [OWNER, AGENT]);
  if (!auth.ok) return res.status(auth.status).json({ ok: false, error: auth.error });
  try {
    const out = await proposals.createProposal({ credential: auth.credential, agentName: req.body?.agent, proposal: req.body?.proposal });
    return res.status(201).json(out);
  } catch (err) {
    return fail(res, err);
  }
});

router.post("/api/assessments/:id/approve", async (req, res) => {
  const auth = credentialFor(req, [OWNER, AGENT]);
  if (!auth.ok) return res.status(auth.status).json({ ok: false, error: auth.error });
  try {
    const out = await svc.approveDraft({ credential: auth.credential, draftId: req.params.id, reason: req.body?.reason });
    return res.status(201).json(out);
  } catch (err) {
    return fail(res, err);
  }
});

router.get("/api/assessments/drafts", async (req, res) => {
  const auth = ownerRead(req);
  if (!auth.ok) return res.status(auth.status).json({ ok: false, error: auth.error });
  try {
    return res.json({ ok: true, drafts: await svc.listDrafts() });
  } catch (err) {
    return fail(res, err);
  }
});

router.get("/api/assessments/:ticker/history", async (req, res) => {
  const auth = ownerRead(req);
  if (!auth.ok) return res.status(auth.status).json({ ok: false, error: auth.error });
  const ticker = normalizeTicker(req.params.ticker);
  if (!ticker) return res.status(400).json({ ok: false, error: "Not a ticker." });
  try {
    return res.json({ ok: true, ticker, events: await svc.history(ticker) });
  } catch (err) {
    return fail(res, err);
  }
});

module.exports = router;
