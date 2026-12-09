# Stock Desk Phase 1 — PLAN

Source of truth: `docs/stock-desk-handoff.md` (Section A, Phase 1). This file only cuts it into chunk briefs.
Phase 1 ships as two PRs (ruling B4): PR 1 = chunk 1a alone, PR 2 = chunks 1b + 1c.
Orchestrator run: no. One chunk per session.

## Chunk 1a [Opus] — login gate, dev-status cleanup, price-only cron (PR 1)
**In scope**
- Login gate over the whole site, mounted before `express.static`, fails closed (503) when env is unset.
- Two roles on one login page (see "Changes from the handoff" below): family password opens the site; owner password also opens `/signals`, `/dev-status`, `/api/dev/*`, `/api/admin/*`, `/api/discovery/run`.
- `scripts/hashGatePassword.js`; POST-body-only password; timing-safe compare; throttled failed logins; stateless signed cookie (`HttpOnly`, `Secure` behind TLS, `SameSite=Lax`); `trust proxy`.
- Open: `/healthz`, `/login`, `/logout`. `POST /api/paper/sync` keeps its bearer auth; the same token also reads `GET /api/paper`.
- `cors()` restricted to the site's own origin.
- Hard-coded dev password, `ledger_dev` cookie, `/api/dev/login` and `/api/dev/logout` removed.
- Price-only refresh at the existing 07:00 / 13:00 UTC crons while AI is paused. No discovery, no AI.
- `.github/workflows/test.yml`; `npm test` runs `node --test`.
- Placeholder owner-only `/signals` page so the owner gate is testable and Crowd Signal has a home.

**Not in scope:** face-card code; discovery or cadence changes; `SEARCH_PASSWORD`; anything under `crowd-data/` (draft PR #32).

**Files:** `server.js`, `lib/siteGate.js`, `config/siteGate.json`, `scripts/hashGatePassword.js`, `public/login.html`, `public/signals.html`, `public/dev-status.html`, `jobs/priceRefresh.js`, `services/boardBatchPrefetch.js`, `services/jobRuns.js`, `scripts/sync_site.py`, `.env.example`, `package.json`, `.github/workflows/test.yml`, `test/*`, `CLAUDE.md`, `docs/*`.

**Done check:** `npm test` green; report names the env vars and the hash-script command.

**emci checks after merge:** site asks for the password; wrong password refused; family password can't open `/signals` or `/dev-status`; owner password can; the daily sync from your PC still succeeds; the wake workflow still passes.

### Changes from the handoff (Claude's calls, made under the "go with your recommendation" rule)
1. **Owner role added.** The handoff's 1a has one shared password and puts `/dev-status` behind it. Crowd Signal (PROJECT_CONTEXT rev 19, section 2b) needs `/signals` to be owner-only, and ruling R5 says the shared password proves nothing about being the owner. So the gate has a second password (`STOCKS_OWNER_PASSWORD_HASH`), and dev/admin pages moved to owner-only too, since they spend API quota.
2. **Price-only step runs only while AI is paused.** With AI on, `refreshBoard()` already pulls prices first; running both would spend Twelve Data credits twice. Behaviour with AI on is unchanged.
3. **`server.js` exports `app`** and starts only when run directly, so tests can load it without starting crons or Turso.
4. **`scripts/sync_site.py` sends the paper token on its `GET /api/paper` calls**, otherwise the gate would refuse them.

## Chunk 1b [Opus] — the math and the locked tests (PR 2)
As written in the handoff, Section A "PR 2 — Chunk 1b". Files: `lib/faceCard/*`, `test/*`, `test/fixtures/*`, `data/marketHolidays.json`. Blocked input for one assertion only: F2 (NVDA flagship P(double)).

## Chunk 1c [Sonnet] — record, routes, card page (PR 2)
As written in the handoff, Section A "PR 2 — Chunk 1c". Files: `lib/faceCard/record.js`, `routes/faceCard.js`, `public/stock.html` (+ js/css), one mount line in `server.js`.
