/**
 * Stock Desk Phase 5 — the owner's approve screen (the "tap").
 * Agent drafts (Phase 2) and system proposals share this one approval channel.
 *
 *   GET  /desk/approve                      the screen
 *   GET  /api/desk-approve/queue            pending drafts + open proposals
 *   POST /api/desk-approve/drafts/:id       approve a draft → live record (logged)
 *   POST /api/desk-approve/proposals/:id    { action: approve|reject, reason } (logged)
 *
 * All of these are owner paths in config/siteGate.json: the gate only lets an
 * owner login through (the owner password, never the shared family one — R5).
 * Writes also need a same-origin request with the X-Desk-Approve header, so a
 * page on another site can't make the owner's browser approve something.
 */
const path = require("path");
const express = require("express");

const svc = require("../services/assessments");
const proposals = require("../services/proposals");
const RULES = require("../config/assessments.json");
const GATE = require("../config/siteGate.json");

const ROOT = path.join(__dirname, "..");
const ACTOR = "owner (approve screen)";

function ownerOnly(req, res) {
  // Belt and braces: the gate already enforces this for these paths.
  if (!req.siteSession || req.siteSession.role !== "owner") {
    res.status(403).json({ ok: false, error: "Owner login required." });
    return false;
  }
  return true;
}

function sameOriginWrite(req, res) {
  const header = RULES.approveScreen.header.toLowerCase();
  if (req.headers[header] !== "1") {
    res.status(403).json({ ok: false, error: "Approvals come from the approve screen only." });
    return false;
  }
  const origin = req.headers.origin;
  if (origin) {
    const own = `${req.protocol}://${req.get("host")}`;
    if (origin !== own && !GATE.allowedOrigins.includes(origin)) {
      res.status(403).json({ ok: false, error: "Cross-site approval refused." });
      return false;
    }
  }
  return true;
}

function fail(res, err) {
  if (err instanceof svc.AssessmentError) return res.status(err.status).json({ ok: false, error: err.message });
  console.error("[desk-approve]", err.message);
  return res.status(500).json({ ok: false, error: "Approval store failed." });
}

/** What the owner needs to judge a draft without opening the raw JSON. */
function draftSummary(d) {
  const r = d.record || {};
  const a = r.assessment || {};
  return {
    id: Number(d.id),
    ticker: d.ticker,
    version: Number(d.version),
    author: d.author,
    reason: d.reason,
    recordedAt: d.recorded_at,
    state: r.state ?? null,
    tier: r.tier ?? null,
    playType: r.playType ?? null,
    casePct: a.casePct ?? null,
    anchor: a.anchor ?? null,
    bands: a.longTermBands ?? null,
    gates: (r.gates || []).map((g) => ({ name: g.name, date: g.date ?? null, confirmed: g.confirmed === true })),
    pros: (r.display?.pros || []).length,
    cons: (r.display?.cons || []).length,
  };
}

const router = express.Router();

router.get("/desk/approve", (req, res) => {
  res.sendFile(path.join(ROOT, "public", "desk-approve.html"));
});

router.get("/api/desk-approve/queue", async (req, res) => {
  if (!ownerOnly(req, res)) return;
  try {
    const [drafts, open] = await Promise.all([svc.listDrafts(), proposals.listOpenProposals()]);
    return res.json({ ok: true, drafts: drafts.map(draftSummary), proposals: open });
  } catch (err) {
    return fail(res, err);
  }
});

router.post("/api/desk-approve/drafts/:id", async (req, res) => {
  if (!ownerOnly(req, res) || !sameOriginWrite(req, res)) return;
  try {
    const out = await svc.approveDraft({ credential: "owner", actor: ACTOR, draftId: req.params.id, reason: req.body?.reason });
    return res.status(201).json(out);
  } catch (err) {
    return fail(res, err);
  }
});

router.post("/api/desk-approve/proposals/:id", async (req, res) => {
  if (!ownerOnly(req, res) || !sameOriginWrite(req, res)) return;
  try {
    const out = await proposals.decideProposal({ id: req.params.id, action: req.body?.action, reason: req.body?.reason, actor: ACTOR });
    return res.status(201).json(out);
  } catch (err) {
    return fail(res, err);
  }
});

module.exports = router;
