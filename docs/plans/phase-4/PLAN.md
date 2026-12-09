# Stock Desk Phase 4 — PLAN (gates, board, decouple)

Source: `docs/stock-desk-handoff.md` Section A Phase 4, Part 1 §6 and §9, Part 2 §5 (board line), §12. Stacked on Phase 3 (PR 37).

## What ships
- **`/desk`** — the Stock Desk board, behind the site gate (family login is enough; it shows nothing the cards don't).
  - Header: "Board as of …" plus the last re-sort stamp ("Re-ranked <time> ET — <reason>").
  - **Hot row** (Level 1 cards, spec §9): ticker · state chip · play-type chip · next gate + countdown + confirmed flag · price vs zone (in/above/below + as-of, Delayed/Stale badges) · top pro · top con · reason chips. FOUND cards show the signal only: no verdict, grades, zones or pricing.
  - **Digest**: everything past the hot-row cap, one line each.
  - **Under states**: FOUND / ASSESSING / WATCHING / RESOLVED sections, one line per stock (§6 line), each linking to its face card (the dossier pointer).
  - The sort rule, the four drivers and the chip windows are printed on the page (§9 "scales are printed where they're shown").
- **`GET /api/desk-board`** — the board data. Not under `/api/desk/` on purpose: that prefix is token-auth for the PC push.
- **Re-sort log** — table `desk_board_sorts` (time, order, per-ticker snapshot, reason). A row is added only when the order changes. Rolling: keeps the newest 500.
- **Dial `DESK_BOARD_RANK`** (default off): the face-card header rank comes from the live board instead of the record's `boardRank`.
- Nav link "Stock Desk" on the card and board pages. The family board (`/board`) is untouched (decoupled).

## Decisions (Claude's, per emci's "go with recommendations"; change any in `config/deskBoard.json`)
- **P4-1 Sort rule.** Rank = how many of the four drivers are lit, each counting once (no weights; spec says no weighting formula is evidence-backed). Ties: soonest gate, then freshest material news, then newest state change, then the previous rank, then ticker (last-resort determinism only).
- **P4-2 Chip windows.** State change ≤ 7 days, next gate ≤ 7 days, material news ≤ 3 days, price inside a zone (or "entered" when the latest pushed close moved into it).
- **P4-3 Hot row cap = 6** (spec: ~5–7).
- **P4-4 Protection.** WATCHING / RESOLVED keep their previous sort key unless: state changed, a new owner-approved record version landed (the owner's ruling), price entered a zone (the trigger), or a gate passed. News alone lights its chip but never moves them. The card says "Position held".
- **P4-5 Zones.** The record's `zones` [{name, low, high, derivation}] if given; otherwise the spec's story zone (trough → pre-event close) from the record's `assessment.trough` and `anchor`. No zone → "no zone on the record", never a guess.
- **P4-6 Material news** is a judgment ("material"), so it comes from the record's `materialNews` [{date, headline, basis}], never from a feed. Automated retrieval stays on the Later list (R8).
- State-change time comes from the live-record history (the oldest version in the current unbroken run of that state), or the record's `stateSince` for file records.

## Fixture change (inputs only, no expected output changed)
- NVDA gains `materialNews` (the Dec 1 House-interview statement, spec §11) and `expect.boardRank` / `expect.boardChips`; TSLA gains `expect.boardRank` / `expect.boardChips`. See `causes.json`.

## Tests
`test/deskBoard.test.js` (golden NVDA #1 + TSLA #2, chips only from the four drivers, states order, unknown play type, stamping, protection, state-change release, entered vs inside zone, hot cap + digest, tie by gate) and `test/deskBoardRoutes.test.js` (gate, empty board, fixtures dial + single stamp, `DESK_BOARD_RANK` dial). `npm test`: 89 pass, 1 todo (F2).

## emci after merge
1. Open `/desk`. With no records it says the board is empty. With `FACE_CARD_SHOW_FIXTURES=1` it shows the SAMPLE NVDA / ZZZT / TSLA board.
2. Optional: `DESK_BOARD_RANK=1` so face-card headers use the live board rank.

## Later
- Alerts (§9: push on zone entry, state change, trigger; T-1 gate reminder) — no push channel exists yet.
- R3 filing chip under the material-news driver (post-Phase 7).
