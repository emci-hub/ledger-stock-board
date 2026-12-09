# HANDOFF — UI preview + redesign

## Done
- Sample preview dial, UI kit, /signals redesign, /desk + face card + approve on the kit, nav links. Tests: 10/10 in crowdSignals.test.js, full `npm test` green.

## emci checks
- Render env: `CROWD_SIGNAL_SHOW_SAMPLES=1`, then /signals. Family login should NOT see the Signals link.

## Next
- Once real runs land, the page shows them automatically (samples only with `?sample=1`).

## Later
- Face card (/stock/:ticker) inner sections could move fully onto the kit (rings for case %, tiles for zones).
- Older pages (Overview, Watchlist, Lab, Accounts) could adopt ui-kit.css piece by piece.
- "Earlier shadow trades" list on /signals (today shows only today's not-picked tickets; the track record counts all shadows).

## Chunk status
Single chunk — done, draft PR open.

## Round 2 — Risk tier arena (2026-12-09)
- /signals: new "🏟 Risk tier arena" section under today's picks. Brain (best filtered tier) vs Darts (🚀 YOLO) head-to-head, ranked tier cards (medals, badges, win-rate and risk meters), Test years / Live paper switch (never mixed), specialist switch. Tier list moved out of the model scoreboard cards (link back to the arena).
- Sample preview gets a sample scoreboard with tiers + YOLO, used only when no real scoreboard exists.
- Builds on PR 61 (YOLO data); merge 61 first.
