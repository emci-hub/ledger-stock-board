# UI preview + redesign (Signals sample mode, shared UI kit, Desk polish)

emci asked to see and polish the /signals UI now, while the options download runs, and for a modern,
easy-to-read look that fits Chrome desktop and an iPhone 18 Pro Max. One PR, built in one session
(emci asked for it built now, so Step 0 and the build ship together).

## In scope
1. Preview dial `CROWD_SIGNAL_SHOW_SAMPLES` (default off). Made-up SAMPLE tickets in the core engine's
   ticket format (`data/crowd-signal-samples.json`, from `scripts/makeCrowdSignalSamples.js`).
   - Off: never shown. On + no real run: samples. On + real runs: real data, samples only with `?sample=1`.
   - `?look=paused` shows the auto-paused day. Samples are never stored; the sync refuses `sample: true`.
2. Shared UI kit `public/ui-kit.css` (tokens + cards, pills, meters, rings, 🔥 heat ladder, stat tiles,
   rows that stack on a phone, banners, segmented control). Uses theme.css colours.
3. /signals rebuilt on the kit. Same data, same "unavailable" rule; no new numbers computed.
4. /desk board, face card page and approve page get the kit (page padding was missing), board restyled.
5. Nav: every page gets the Stock Desk link; Signals shows only to the owner (`GET /api/session`).

## Not in scope
- lib/siteGate.js (untouched), any number calculation, the crowd-data Python engine.

## Files
public/ui-kit.css, public/signals.{html,js}, public/desk.{html,js,css}, public/desk-approve.html,
public/stock.html, public/site-nav.js, server.js (signals routes + /api/session),
services/crowdSignalSamples.js, services/crowdSignals.js (refuse sample docs),
scripts/makeCrowdSignalSamples.js, data/crowd-signal-samples.json, test/crowdSignals.test.js.

## Done check
`npm test` green; screenshots at 1440px and 440px (iPhone Pro Max width).

## emci checks after merge
Set `CROWD_SIGNAL_SHOW_SAMPLES=1` on Render, open /signals (owner login), try the "Auto-paused day" toggle,
open /desk on the phone. Turn the dial off once real runs arrive (or leave it: real data wins automatically).
