# Stock Desk Phase 1 — HANDOFF

## Chunk status
| Chunk | Status |
|---|---|
| 1a gate + dev cleanup + price-only cron | Built, `npm test` green (22 new tests + 2 old scripts). Draft PR open. |
| 1b math + locked tests | Built, `npm test` green (48 pass, 1 todo = F2). Waiting on a branch/PR (PR 2). |
| 1c record, routes, card page | Not started. |

## Done (1a)
- Login gate with family + owner roles, fail-closed, throttled, signed cookie.
- Old dev password and its cookie/login endpoints removed.
- Price-only refresh at 07:00 / 13:00 UTC while AI is paused (00:00 / 06:00 Calgary in winter, 01:00 / 07:00 in summer).
- CI test workflow.

## emci sets on Render before merging (site answers 503 until these exist)
1. `STOCKS_GATE_PASSWORD_HASH` — family password hash.
2. `STOCKS_OWNER_PASSWORD_HASH` — owner password hash (different password).
3. `STOCKS_SESSION_SECRET` — random, 32+ bytes.
4. Delete `DEV_STATUS_PASSWORD` (no longer read).
Hash command: `node scripts/hashGatePassword.js` (asks twice, prints only the hash).
Secret command: `node -e "console.log(require('crypto').randomBytes(48).toString('base64url'))"`

## emci checks after merge
- Site asks for the password; wrong password refused.
- Family password: `/dev-status` and `/signals` say owner-only. Owner password opens both.
- Copy the updated `scripts/sync_site.py` to the machine that runs it; next daily sync prints `POST 201` and `GET 200`.
- Wake workflow still green.

## Done (1b)
- `config/faceCard.json` holds every number; `lib/faceCard/constants.js` the canonical names + frozen rules.
- `score.js` (one grade function for TOTAL RANK and LONG-TERM STOCK, contiguous bands, below-zone flag, ±1 notch with reason), `options.js` (<1yr P(double) bands, unpriced cap B, stale quote, >1yr rent + breakeven rows, IV gate), `gates.js` (market-time dates, sessions with holidays, countdown, grade expiry), `card.js` (derived values from one record; FOUND renders no grades/bands).
- Fixtures NVDA (golden), TSLA (FOUND), ZZZT (synthetic). Every §5 derived value reproduced: A− (80 + 3), −34%, +50%, $287, ~$6 / ~$13 rent, 3 days.
- `data/marketHolidays.json` from the NYSE 2026–2028 holiday release.
- Call made: rounding "half up" = half away from zero (so −33.5 prints −34). Countdown = calendar days in New York time.

## Next
- Chunk 1b on a new branch after this PR merges (ruling: don't start the next piece until the owner merges).

## Open questions
1. F2: NVDA flagship contract's P(double before expiry), 45–54% for B+. Blocks one 1b assertion only.

## Later
- Owner bearer token for `/api/signals/*` when Crowd Signal starts pushing (copy the paper-sync pattern).
- Login page could link a "forgot password" note (owner resets the hash on Render).
