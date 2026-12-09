# Stock Desk Phase 5 — PLAN (proposals + the owner's approve screen)

Source: `docs/stock-desk-handoff.md` Section A Phase 5, Part 1 §10 "Proposals", Part 5 R2/R5/R6. Stacked on Phase 4 (PR 40).

## What ships
- **Proposals** (`services/proposals.js`): tables `card_proposals` + `proposal_events`, both append-only. A proposal's status is its newest event (created → approved | rejected). Each proposal carries: ticker (or none for a method rule), kind (band / rung / strike / expiry / method rule / other), title, change, evidence, and the rule it amends. The author comes from the token (R4).
- `POST /api/assessments/proposals` (owner or agent token).
- **Approve screen** `/desk/approve` (owner only). One channel for both:
  - pending agent drafts, with a summary (state, tier, case %, anchor, bands, gates, pros/cons count, draft reason);
  - open proposals.
  Every tap needs a written reason and is logged.
- `GET /api/desk-approve/queue`, `POST /api/desk-approve/drafts/:id`, `POST /api/desk-approve/proposals/:id` (`{action: approve|reject, reason}`).

## Decisions (Claude's, per emci's "go with recommendations")
- **P5-1 Credential.** The screen works on the **owner login** (the owner password, never the family one). R5's point is that the shared site password isn't approval. The owner password is not shared, so it counts as the owner credential the Phase 5 spec asks for. The owner token still works on the Phase 2 API. Log actors are distinct: `owner` (token) vs `owner (approve screen)`.
- **P5-2 Cross-site safety.** Approve writes need a same-origin request with the header `X-Desk-Approve: 1`. A page on another site can't send that without a CORS preflight, which the site refuses. The Origin is checked too, and the session cookie is SameSite=Lax.
- **P5-3 What a proposal approval does.** It logs the promotion and nothing else. It never edits a card, a grade or the method (§10, §13). An approved band change still lands as a new owner record or a draft. An approved method rule lands as a reviewed code change.
- **P5-4 Drafts can't be rejected yet.** A draft that's never approved just stays pending and never renders. Rejecting drafts would need a new event in `card_change_log`'s CHECK list, which is a schema migration, so it's on the Later list.
- Paths added to `ownerPathPrefixes`: `/desk/approve`, `/api/desk-approve`, `/desk-approve` (the page's own static files).

## Tests
`test/approveScreen.test.js`:
- the family login gets 403 everywhere on the screen;
- an agent token can't approve;
- draft → queue → tap → live card, with the log actor and reason;
- no-header / cross-site / no-reason writes are refused;
- proposal shape and author checks;
- a proposal is decided once only;
- the card is untouched by a proposal approval;
- a method-rule proposal can be rejected.

`npm test`: 94 pass, 1 todo (F2).

## emci after merge
1. Make sure `STOCKS_OWNER_PASSWORD_HASH` is set (from `node scripts/hashGatePassword.js` on your PC).
2. Sign in with the owner password, then open `/desk/approve`.

## Later
- A draft reject event (needs a `card_change_log` CHECK migration).
- Showing approved and rejected proposals on the stock's card (dossier log view).
