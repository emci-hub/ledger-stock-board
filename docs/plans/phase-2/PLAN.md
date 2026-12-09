# Stock Desk Phase 2 — PLAN (assessment records, append-only)

Source of truth: `docs/stock-desk-handoff.md` Section A Phase 2 and Part 5 (R1–R8).
Stacked on PR 2 (Phase 1, chunks 1b + 1c). emci said "go for all recommendations" on 2026-12-09.

## The "12 audit questions"
The handoff says the owner answers 12 audit questions before Phase 2. **Those questions were never written down anywhere.** Part 3 asks the coder to "send them in your next reply", and that reply isn't in the plan chat, its attachments, the project files or the repo (searched 2026-12-09). So there is nothing to answer verbatim.

In their place, these are the Phase 2 design decisions a build has to make. Each one is Claude's recommendation, approved by emci's "go for all recommendations". To change one, edit this list and the matching config.

| # | Decision | Recommendation (built) |
|---|---|---|
| D1 | Where records live | Turso tables `assessment_records` and `card_change_log`. Phase 1's `data/faceCards/*.json` stays as a read fallback, empty by default. |
| D2 | What a row holds | The whole record JSON (same shape as the Phase 1 fixtures) plus indexed ticker, version, status, author, method version, reason, assessed/recorded times. |
| D3 | Append-only | Every write is a new row with the next per-ticker version. No UPDATE or DELETE path exists. The card reads the newest `live` row. |
| D4 | Drafts vs records | One table, `status` `draft` or `live` (R2's "or status='draft'" option). Drafts are never read by the card. |
| D5 | Promotion | Approval inserts a new `live` row copying the draft (`from_draft_id`, unique) and a `draft_approved` log event **in one batch**. A draft can be approved once (409 after). |
| D6 | Author on an approved record | The draft's author (`agent:<name>@method-v2.9`) stays on the live row. The approver (`owner`) is in the log event (R1: trace back to draft and author). |
| D7 | Agent name | Sent as `agent` in the body, limited to `[a-z0-9-]`, max 32. The token still decides it's an agent; the name only labels which agent. |
| D8 | Who approves | Owner token only. The owner login cookie can read drafts and history but cannot approve until the Phase 5 screen (R5, R6). |
| D9 | Reasons | Every write and every approval needs a reason (min 3 chars), stored on the row and the log event. |
| D10 | Legacy ignore/watch/add/avoid | Mapped once (`config/assessments.json`) and printed in the record as `legacy`: watch/add/avoid → FOUND, ignore → nothing. A legacy verdict never sets ASSESSING, WATCHING, RESOLVED, a tier or a grade. Nothing auto-creates records from the old screen. |
| D11 | Card shows provenance | Footer prints author, assessed time, record version, and "approved from draft #N at <time>" when it came from a draft. |
| D12 | Limits and failure | Body ≤ 256 KB; both tokens unset → 503; record store down → card 503 (never a stale fallback). |

## F2 — NVDA flagship P(double)
**Recommendation: stays open; no number is picked.** P(double before expiry) needs the flagship contract's strike, expiry, premium and IV. None of those are in the plan chat, the handoff or the project files (searched 2026-12-09). Any "pick" would be invented, which the spec forbids (Part 4 F2: "never invented or back-solved"; ground rule 3). A model-computed touch probability is possible later, but only from a real quoted contract. That belongs to Phase 6 (options data) and would ship behind a config dial, default off.
**Fastest way to close it:** emci reads the contract off the broker (strike, expiry, last premium) and either gives the P(double) as a judgment, or gives the contract so a computed version can be built in Phase 6.

## Chunk 2a [Opus] — records, drafts, approval API
**In scope:** tables, `services/assessments.js`, `routes/assessments.js`, `lib/tokenAuth.js`, `lib/faceCard/legacyVerdict.js`, `config/assessments.json`, gate passes `/api/assessments*` to its own token checks, card reads DB first, tests.
**Not in scope:** approve screen (Phase 5), prices push (Phase 3), any AI drafting.
**Done check:** `npm test` green.
**emci checks after merge:** set `ASSESSMENT_OWNER_TOKEN` and `ASSESSMENT_AGENT_TOKEN` on Render (two different random values). Post a record with the owner token, see it on `/stock/<TICKER>`.
