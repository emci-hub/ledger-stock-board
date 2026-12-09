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
