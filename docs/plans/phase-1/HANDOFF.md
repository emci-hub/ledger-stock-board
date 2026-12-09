# Stock Desk Phase 1 — HANDOFF

## Chunk status
| Chunk | Status |
|---|---|
| 1a gate + dev cleanup + price-only cron | Built, `npm test` green (22 new tests + 2 old scripts). Draft PR open. |
| 1b math + locked tests | Not started. Needs its own branch/PR (PR 2). |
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

## Next
- Chunk 1b on a new branch after this PR merges (ruling: don't start the next piece until the owner merges).

## Open questions
1. F2: NVDA flagship contract's P(double before expiry), 45–54% for B+. Blocks one 1b assertion only.

## Later
- Owner bearer token for `/api/signals/*` when Crowd Signal starts pushing (copy the paper-sync pattern).
- Login page could link a "forgot password" note (owner resets the hash on Render).
