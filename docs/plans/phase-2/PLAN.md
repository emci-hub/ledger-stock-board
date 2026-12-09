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
**The locked NVDA fixture keeps F2 as an owner judgment input** (Part 4 F2; Part 3 says its contracts "are real positions, quoted Nov 25"). The B+ assertion stays parked (todo) until emci supplies the number. The plan never wrote down the contract or its P(double); the spec points to the desk's own dossier files (§11: the options topic file and NVDA-Position-Brief.md) as where that position lives. A number is never invented.

**For future live cards only (not the fixture): define the flagship by rule and compute P(double) from data, behind a dial that defaults to off** (`config/faceCard.json` → `flagshipPDoubleModel.enabled: false`).
- **Flagship rule:** a call, 30–60 days to expiry, expiring after the next gate, at the strike nearest the money, that passes the spec's liquidity rule (spread ≤ 5% of premium, open interest ≥ 1,000).
- **Method:** find the underlying price where that contract would be worth 2× its entry premium. Then take the chance the stock touches that price before expiry (the reflection principle, on the stock's own 30-day IV series). It prints as "computed" with its inputs, never as a judgment.
- **When:** built once option chains arrive (crowd-data pipeline / Phase 6). Until then, with the dial off, P(double) comes only from an assessment record, and NVDA's box shows "unknown".

## Chunk 2a [Opus] — records, drafts, approval API
**In scope:** tables, `services/assessments.js`, `routes/assessments.js`, `lib/tokenAuth.js`, `lib/faceCard/legacyVerdict.js`, `config/assessments.json`, gate passes `/api/assessments*` to its own token checks, card reads DB first, tests.
**Not in scope:** approve screen (Phase 5), prices push (Phase 3), any AI drafting.
**Done check:** `npm test` green.
**emci checks after merge:** set `ASSESSMENT_OWNER_TOKEN` and `ASSESSMENT_AGENT_TOKEN` on Render (two different random values). Post a record with the owner token, see it on `/stock/<TICKER>`.
