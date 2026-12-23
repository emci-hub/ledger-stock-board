# CLAUDE.md — ledger-stock-board

Read this first, every session. This is the Code-side twin of the "Stock Big" Claude Project's NOW.md — same job, different tool. Don't re-derive these rules from the code; they're already decided.

## What this is
"Ledger" — a Node.js stock information board for family use, live at stocks.emgens.com. Long-term / Short-term / Penny picks, daily auto-refreshed, plus on-demand search. Not a trading platform — no brokerage, no order execution, no portfolio features.

## Stack
- Node.js + Express
- Turso (hosted libSQL/SQLite via @libsql/client, async)
- Hosting: Render free tier; sleeps when idle; `ops/wake-for-jobs.yml` (move to .github/workflows/ to enable) wakes it just before the node-cron jobs (no 24/7 keep-alive)
- Data sources: Twelve Data (price/indicators) · Alpha Vantage (analyst target + fallback news, 25/day) · Finnhub (peers/earnings) · Marketaux (primary news) · Gemini (synthesis, model via GEMINI_MODEL env) · Claude (manual "Deeper Look" button only, never automated)
- **AI kill switch:** Gemini/Claude are **off unless `AI_ENABLED=1`**. See "AI kill switch" below. Paper sync is unaffected.
- Repo: emci-hub/ledger-stock-board (public)

## Screens and routes
- `/` — **Overview** (`public/index.html` + `overview.js`). Card for every synced account (value, return, status). Links into Watchlist, Strategy Lab, and each account. Renderer never drops an id.
- `/watchlist` — frozen graded watchlist plus Hot Today (`public/watchlist.html`). Grade, score, and every grade input, with the plain-English `explain` text from the snapshot. Sortable, filter by grade.
- `/lab` — **Strategy Lab** (`public/lab.html`). Compares ghost-orig, us-ghost (ghost fixed), momentum, baseline, and us-day (long-term v5) with SPY, QQQ, and the baseline. Signal log on each account.
- `/accounts` — account workspace (`public/accounts.html`). Scoreboard, then one account’s detail at a time. Same four sections as before: scorecard, picks, trades, analysis. A signal log shows when the account has one.
- `/account/:id` — that one account (`public/account.html` + `account.js`).
- `/board` — the family stock board (`public/board.html`). `/archive` and `/dev-status` stay. Family board is linked from the footer.
- `/healthz` — unchanged, used by the wake-for-jobs workflow.
- Top nav (shell.js, since PR 92): three tabs, Today, Stock, Calendar. `/` redirects to `/today`. The pages above stay reachable by URL (and under "More"); they are no longer top-level tabs. Direction is shown as 50/50 unless a new walk-forward test earns a lean (emci 2026-12-19).

The paper snapshot may also carry optional `watchlist` (v2 graded list), `hot_today`, `lab` (SPY/QQQ start and latest), and per-account `signals`. Missing blocks are omitted. A bad shape is still a 400. Existing account payloads keep working. An explicit `value: null` stays null (unavailable), not zero.

## Practice Run (paper trading) — `/`, `/account/:id` and `/api/paper*`
A fixed two-week paper test (Oct 15–29, 2026, pretend money, **never real trades**). The synced document can carry any account ids; the renderer sorts for display (`lib/paperAccounts.js` `PREFERRED_ORDER`, then unknowns appended) and **never drops** an id. Current live ids: `us-swing`, `ca-swing`, `glb-branch` (Green line breakout, benchmark VOO/SPY), `lottery-us`, `lottery-ca`, then paused `us-day`, `ca-day`. The data is produced on a separate machine and pushed here — this app never computes, estimates or AI-fills a paper number. Anything the snapshot doesn't carry renders as "unavailable" (rule 1 applies to this screen too).

`GET /api/paper` stays in document order (sync API is backward-compatible). Sorting is display-only.

**Endpoints**
| Route | Auth | What it does |
|---|---|---|
| `GET /api/paper` | site login, or `Bearer $PAPER_SYNC_TOKEN` | Latest snapshot, plus a `meta` block (`snapshotId`, `receivedAt`, `source`, `docHash`). 404 before the first sync. |
| `GET /api/paper/history?limit=30` | site login | Snapshot metadata only, newest first — no documents. |
| `POST /api/paper/sync` | `Authorization: Bearer $PAPER_SYNC_TOKEN` | Stores one snapshot as the new latest. Older rows stay as the history (rolling 500). |

`POST /api/paper/sync` answers **401** without a valid token (compared timing-safely after hashing both sides), **503** when `PAPER_SYNC_TOKEN` is unset — an unset env var closes the endpoint, it never opens it — **400** with a `fields` array when the document shape is wrong, and **201** with `{ok, receivedAt, updatedAt, day, accounts, docHash, unchanged}` on success.

**Document shape** (`services/paperRun.js` validates it; unknown extra keys are stored as-is)
```
{
  updatedAt: ISO string (defaults to now),  day: number,  totalDays: number (default 10),
  run: { name, startDate, endDate, note },
  accounts: [{
    id, name, label, currency: "USD" | "CAD",          // id, currency and value are required
    status: "active"|"paused", paused: bool,           // optional; missing = active
    startValue, value, returnPct, cash, valueNote,
    benchmark:  { ticker, name, value, returnPct },     // ticker required
    projection: { bear, baseLow, baseHigh, bull, note },// percentages
    equityCurve: [{ date: "YYYY-MM-DD", value, benchmark }],
    positions:  [{ ticker, shares, avgPrice, costBasis, lastPrice, marketValue, stop, target, openedAt, note }],
    trades:     [{ date, time, ticker, side: "BUY"|"SELL", shares, price, value, reason, confidence }],
    picks:      [{ date, action: "BUY"|"SELL"|"HOLD"|"FLAT", ticker, headline, entry, stop, target,
                   levels: [{ ticker, stop, target }], size, confidence, reason,
                   pros: [], cons: [], whyProsWin, plan }],
    scorecards: [{ date, derived: bool, basis,
                   grades: { analysis, execution, risk, review, result },  // "B" or { grade, note }
                   weakest, fix }],
    lessons:    [{ date, errorType: "ANALYSIS"|"EXECUTION"|"RISK"|"REVIEW"|"none", what, fix, status }],
    strategy:   { summary, benchmark, framing, rules: [], reviewMetrics }
  }]
}
```
Missing numbers must be `null`, never a placeholder — the dashboard prints "unavailable" for `null` and that is the correct outcome. A snapshot over 2 MB is rejected.

**Push it** (runs on the machine that owns the paper accounts)
```bash
curl -sS -X POST https://stocks.emgens.com/api/paper/sync \
  -H "Authorization: Bearer $PAPER_SYNC_TOKEN" \
  -H "Content-Type: application/json" \
  --data-binary @data/paper-sync-example.json
```

**Seed / examples**
- `data/paper-run-seed.json` — the Oct 15, 2026 snapshot. Loaded automatically on boot when `paper_run_snapshots` is empty, so `/` is never blank on a fresh deploy. A real sync always supersedes it.
- `data/paper-sync-example.json` — a smaller single-account document to copy from.
- `node scripts/seedPaperRun.js [--force]` — load the seed on demand.

Oct 15 scorecards in the seed are marked `derived: true` and the page labels them "derived from rubric": they were computed from each account's own published A–F rubric, not hand-entered. Replace them with recorded cards on the next sync.

## AI kill switch (`AI_ENABLED`)
AI is **off by default**. Set `AI_ENABLED=1` (or `true` / `yes` / `on`) in the environment to turn Gemini and Claude back on. Anything else, including unset, pauses AI.

While paused:
- `lib/aiProvider.js` `generateAnalysis` / `generateJson` return a graceful paused result and **do not call any model API**. The Gemini and Claude providers have the same backstop, so Deeper Look cannot sneak a call through.
- The 07:00 UTC discovery/refresh/mood/didYouKnow job and the 13:00 UTC morning-failure retry **do not run**. The boot-time `refreshBoard` heal and missing-analysis Gemini repair also skip.
- On-demand AI endpoints answer with `{ ok: false, aiPaused: true, code: "ai_paused", message: "AI analysis is paused…" }` — `POST /api/analyze` and `POST /api/stock/:ticker/deeper-look` return **503**; `GET /api/analyze/availability` returns **200** with `available: 0`. Stored Deeper Looks remain readable.
- The family board keeps showing stored prices/analyses and a quiet "AI analysis paused" note. It never shows an error for the pause itself.
- **`POST /api/paper/sync` is not AI** and keeps working.

To resume: set `AI_ENABLED=1` on Render and redeploy. Do not set it unless you mean to spend Gemini/Claude tokens again.

## Stock Desk — read first
Before any work, re-read docs/stock-desk-handoff.md. It is the source of truth; on any conflict, STOP and ask the owner.

### Ground rules (Stock Desk handoff, Section A, word for word)
1. Spec is law. Canonical names copied character-for-character: FOUND/ASSESSING/WATCHING/RESOLVED · STRONG PASS/PASS/YELLOW/SOFT FAIL/HARD FAIL · LONG HOLD/SWING/LEAP/PASS · LONG-TERM STOCK / OPTIONS < 1 YR / OPTIONS > 1 YR · GREAT/GOOD/NO-GO · REAL/PROJECTED. Define once in lib/faceCard/constants.js, import everywhere.
2. No hard-coding. Code = rules + constants + names only. Every stock value comes from the stored record. No ticker, price, date or dollar threshold in lib/ or routes. No `if (ticker === ...)`.
3. Judgment is never computed. Case %, odds, pros/cons chances and dips, bands, modifiers are read from a versioned assessment record (author, timestamp, reason). Code only does the arithmetic the spec defines.
4. Missing input renders "unknown" / UNVERIFIED. Never a default number.
5. Never: place trades, send offers, write to a brokerage, render personal-tier data on an ungated page, hard-code a credential, silently change a number/label/rule.
6. One draft PR per piece of work, built one chunk per session. Do not start the next piece until the owner merges.
7. Tests first: write the failing golden test before the code.

### Site login gate (chunk 1a) — `lib/siteGate.js`, `config/siteGate.json`
- Mounted before `express.static`; every page, static file and API needs a login except `/healthz`, `/login`, `/logout`.
- Two passwords on one login page. Family (`STOCKS_GATE_PASSWORD_HASH`) opens the site. Owner (`STOCKS_OWNER_PASSWORD_HASH`) also opens `/signals`, `/dev-status`, `/api/dev/*`, `/api/admin/*`, `/api/discovery/run`. The family password never opens an owner path (rule R5).
- `STOCKS_SESSION_SECRET` signs a stateless cookie (role + expiry). Secret or family hash unset → 503 everywhere (fail closed). Owner hash unset → owner paths 503.
- Hashes come from `node scripts/hashGatePassword.js`. The old dev-status password is gone and burned.
- `POST /api/paper/sync` keeps its own bearer auth. The same `PAPER_SYNC_TOKEN` also reads `GET /api/paper`, and nothing else.
- While AI is paused, the 07:00 and 13:00 UTC crons still run a price-only refresh (`jobs/priceRefresh.js`); no discovery, no AI.
- Tests: `npm test` (adds `node --test "test/**/*.test.js"`), run on PRs by `.github/workflows/test.yml`.

### Assessment records (Phase 2) — `services/assessments.js`, `routes/assessments.js`
- Append-only Turso tables `assessment_records` (status `draft` | `live`) and `card_change_log`. No update/delete path.
- Owner token (`ASSESSMENT_OWNER_TOKEN`) writes live records and approves drafts by API; the owner login approves on `/desk/approve` (Phase 5). The family password never approves. Agent token (`ASSESSMENT_AGENT_TOKEN`) only creates drafts. Author comes from the token, never the body.
- The card reads the newest live record; drafts never render. Decisions D1–D12 and the F2 status: `docs/plans/phase-2/PLAN.md`.

### Prices + chart (Phase 3) — `services/deskPrices.js`, `routes/deskPrices.js`, `public/stock-chart.js`
- EOD closes are pushed from emci's PC (`scripts/push_desk_prices.py`, yfinance) to `POST /api/desk/prices` (`DESK_PRICE_TOKEN`). The server never runs yfinance. Own table `desk_price_closes` with a `source` column.
- Dial `DESK_LIVE_PRICES` (default off) lets a pushed close price the card. The chart draws only numeric bands the record gives.

### Board (Phase 4) — `lib/faceCard/board.js`, `routes/deskBoard.js`, `public/desk.*`
- `/desk` + `GET /api/desk-board` (site login). Rank = lit-driver count over the four published drivers only; ties and windows in `config/deskBoard.json`. Decisions P4-1..P4-6: `docs/plans/phase-4/PLAN.md`.
- WATCHING/RESOLVED hold position unless state change, new owner record, zone entry or gate passed. Every order change appends a stamped row to `desk_board_sorts`.
- Dial `DESK_BOARD_RANK` (default off) puts the board rank in the face-card header.

### Proposals + approve screen (Phase 5) — `services/proposals.js`, `routes/deskApprove.js`
- `POST /api/assessments/proposals` (owner/agent token). Append-only `card_proposals` + `proposal_events`; status = newest event.
- `/desk/approve` (owner login only) lists drafts and open proposals; each tap needs a reason, is logged, and needs header `X-Desk-Approve: 1` same-origin. A proposal approval never edits a card or the method by itself. Decisions P5-1..P5-4: `docs/plans/phase-5/PLAN.md`.

### Options data (Phase 6) — `services/deskOptions.js`, `lib/faceCard/ivSeries.js`
- `POST /api/desk/options` (`DESK_PRICE_TOKEN`) takes crowd-data option columns; `scripts/push_desk_options.py` (yfinance or `--from-store`). `options_quotes` keeps 10 sessions; `iv_series` (30-day ATM IV, one printed definition) is kept forever.
- Dial `DESK_OPTIONS_DATA` (default off): a record's named `contract` gets its newest quote (priced box, rent arithmetic, OI labelled prior session); the Desk IV percentile feeds the IV gate once 60+ prior days exist. Decisions O1–O7: `docs/plans/phase-6/PLAN.md`.

## IV first (emci 2026-12-23) — `crowd-data/crowd_data/iv30.py`, `contract_ref.py`, `iv_close.py`, `public/iv-coupon.js`
- ONE 30-day ATM IV (`iv30`, method `cm30_v1`): total variance interpolated to 30 days between the expiries just below/above it (10..75 DTE; a stock lists only ~3 expiries, 21..45 left half the days blank), crossed or >50% spread quotes rejected, no valid pair = blank day, never a guess. The same code reads DoltHub history (2025-01-01 on) and the daily Yahoo pull, so it never jumps on expiry roll. Store: `<data_root>/store/iv30/<T>.parquet`; `python iv_close.py --rebuild` recomputes history.
- **6m IV Rank** = (iv30 - low) / (high - low) over the last 130 trading days, same ruler for all 42 names (39 AI + SPY/QQQ/IWM). Under 60 days = fallback (no rank; options vs 30-day real swings), 60..129 = warming up (rank + exact day count), 130+ = full. Cheap <30 / Fair / Expensive >50.
- `iv_close.py` + `iv_close_daily.ps1` + `setup_iv_close_schedule.ps1`: 3:35 PM New York (1:35 PM Calgary) weekday pull, failures retried 3x 5 min apart, `reports/iv30_health.json` names every missing/blank ticker out of 42, Desktop note on any. Config: `iv30`, `contract_ref` in `crowd-data/config.yaml`.
- Contract Reference (/stock): both Call and Put, near (~0.50 delta) and further out (~0.27), monthly expiry 14-30 days after the next earnings anchor (within 30 days) else the monthly nearest 45-60 DTE. Never a lean; Direction stays 50/50. "Market prices" = one standard deviation to expiry.

## Past Results receipts (emci 2026-12-23) — `services/receipts.js`, `public/receipts.js`, `crowd-data/crowd_data/receipts.py`
- Tap-anywhere drawer on Today, Stock, Calendar plus a Past Results section on /stock. Stock move receipts (2024 on) + a live options paper log (started Dec 23, 2026) graded +1/+5/+10 sessions at the real bid. Paper only, no Up/Down grading, never the word "edge"; under 20 counted = "Building sample". Details: `docs/plans/receipts/HANDOFF.md`.

## Rules that don't change
1. Real data or a clear "unavailable" label — never an AI-guessed number presented as real.
2. Plain-English first; jargon behind tap-to-reveal, one shared glossary file.
3. Unknown/missing classification data must block a board placement, never default to pass.
4. `resolveBoardSection()` / `assessBoardPlacement()` is the single source of truth for board placement — never duplicate this logic elsewhere.
5. Discovery sources must be real, published, professionally-managed data — never invented scoring or alphabetical ordering.
6. Every external API call gets rate-limit protection, same rolling-window pattern.
7. Finnhub free-tier is personal/non-commercial use only — Ledger qualifies, family-use only.
8. Never build Track B (trailing-stop bots, auto-execute copy-trading, options wheel). Ledger informs, it doesn't trade. If a "call" is ever asked for, build what informs the decision, not the decision itself.

## THE CURRENT JOB — full revamp — PAUSED (Stock Desk ruling B6: paused, not deleted, while the Stock Desk is built)

Three spec files define the target behavior. Full text of each lives at the repo root (or ask emci to re-paste if missing): `stock-alert-spec.md`, `stock-short-and-penny.md`, `stock-pipeline.md`. Do not guess their contents from memory of this file — read them directly before rewriting a screen.

**Scope, in order:**
1. **Long-term screen** → rewrite to match `stock-alert-spec.md`. Key shift: TRADE (what they buy) vs PRIMARY (company facts) are tracked separately; company financials never come from a wrapper's cap/P/E field; a flag needs cap >$100B + a dated 90-day event (deal or capex step-up) + a measured drop (10% off 63-day high, or 5% T-1→T+5) + confirmation the drop has stopped worsening. Four verdicts only: ignore / watch / add / avoid. Remove or reuse existing ranking/scoring code — audit before deleting, note what's reused.
2. **Short-term & penny screens** → rewrite to match `stock-short-and-penny.md`. Key shift: these become tape-checkers, not tape. No add without pasted, time-stamped session data (RVOL, VWAP, spread, opening range, halt status). Missing tape caps the verdict at watch/can't-screen — never add on missing fields. Short and penny are separate universes (price bands, board rules) — don't merge their logic.
3. **Pull pipeline** → rebuild as three hard-separated stages per `stock-pipeline.md`:
   - **PULL** (script only, no AI) — scheduled cadence: long-term once at 14:30 MT weekdays; short/penny pre-list at 6:00 MT, snapshot at 7:45 MT, short-only second snapshot at 8:30 MT for new names only. No jobs on weekends/holidays.
   - **ASSESS** (script only, no AI) — hard filters per screen, one company_id once, cap each screen's output at 25, ranked (not padded).
   - **FINAL** (AI, one pass) — only sees the ≤25-packet list, only runs if the packet changed since last run. This is the only stage that should ever spend a model token.
4. **Audit pass** — find and remove any scoring/ranking logic elsewhere in the app that now duplicates what ASSESS owns.
5. **Cadence wiring** — turn the scheduled runs on for real. **Do not do this without an explicit yes from emci** — this is a "needs a yes" item, not a default-on step.

**Working agreement (from the family board, applies here too):**
- assess → fix → test → move to next issue, repeated
- Real-code-tracing rigor for every claim — trace the actual code, never assume
- Say plainly when a pass comes up clean rather than manufacturing more issues
- One step per message — one thing to do, wait for confirmation, then the next
- Every code/SQL block labeled with exactly where it runs, called out before the code
- Explain in plain language first, then show the technical step
- Double-check before running anything touching security or data

**Report back format:** end each working session with what changed, what's still open, and which Scope number it maps to — that's what gets carried back into NOW.md in the Stock Big Project.

## Event Desk (unified app) — `/events`, `/api/events`, `crowd-data/`
- Counted, never trained, no AI at page time. Reader labels (CONFIRMED trusted, WATCH soft list) + rule-based good side ("not reader-validated") -> Day 0 (next open after the filing is public) -> x-normal move, 5/20-day outcome, drift before, IV -> pooled cells (pools frozen in `crowd-data/config.yaml` `driver_lab.event_objects`, AI-race era from 2022-11-30 primary, earlier events separate) -> odds only at n >= 30 closed outcomes from the current reader; thin cells say "too few cases".
- PC chain (`crowd-data/daily_reader.ps1`, weekdays 17:30 Calgary): fetch dates + 8-K text (SEC 5 req/s) -> `daily-list` -> `daily-ai` ($1/day cap, one run per UTC day) -> `reader-feed` -> `event-objects` -> `push_events.py` -> `POST /api/events/sync` (bearer CROWD_SIGNAL_SYNC_TOKEN).
- Paper tickets: CALL/PUT only if odds earned + band excludes 50% + counted move beats implied move; else NO TRADE (scored). `event_tickets.replace_default` stays false: /signals keeps the Crowd Signal model until tickets pass a pre-registered luck bar.
- No backfill (emci 2026-12-11): learn from what is already labelled; the daily run adds examples.
- Chart view (`public/events.js`, `crowd_data/chart_data.py`, dial `driver_lab.chart_view`): per-ticker price line, decay shading, event circles sized by grade, anchors, volume ticks; extra inputs (abnormal volume, SMH/SPY trend, IV percentile, earnings surprise) come only from stored data; insider/analyst/positioning are parked. Snapshot limit is 7 MB (events sync only).
- Timeline model (`crowd_data/timeline_model.py`, dial `driver_lab.timeline_model`, pre-registration `docs/plans/driver-lab/TIMELINE-MODEL-PREREG.md`): pooled additive logistic + ridge on ticker-days, 20-session embargo, scored against coin / base rate / counted odds with a weekly block bootstrap. Paper only, never the default; a RED or YELLOW result stays on the map as is. Changing settings after seeing a score is a new pre-registered trial.
- Emotion layer (trial 2): mood gauge (fear = IV percentile, put/call, IV run-up; attention = volume, filing bursts; storm = regime blocks; sector mood; novelty) + dose x mood interactions in `timeline_model` (dial `timeline_model.mood.enabled`), calendar heatmap on /events. Crowd bullish %, analyst Buy %, sentiment momentum, paper-vs-talk are parked RED (no free source).
- Talk sources (`crowd_data/talk_sources.py`, dial `driver_lab.talk_sources`; commands `talk-probe`, `talk-fetch`, `talk-daily`): Finnhub headlines + recommendation trends (free key in env `FINNHUB_API_KEY`, 30 calls/min), ApeWisdom forward-only daily snapshot. StockTwits (terms) and MarketAux (25/day) are parked. Probe before the first fetch; no key means no pull.
- Story chains (`crowd_data/story_chains.py`, dial `driver_lab.story_chains`): tech event taxonomy, leader-exit worked example (8-K 5.02 rules, planned vs surprise, vs SMH), legal/government ladder with observed transitions. Rules frozen in config before counting; descriptive; no AI; odds only at 30+ closed cases.
- Case paths (`crowd_data/case_paths.py`, dial `driver_lab.case_paths`, rules frozen in config first): per-event path vs market (-5..+20 sessions), per-category table (day 0/5/20, drawdown, run-up, recovery, IV, volume, regime, layer; size "unavailable"), projection cone on the chart (similar closed cases from other companies, same era; thin below 30, none below 5), NVDA sample timeline looked up in our filings ("not in data" when absent, never invented), emotion mismatch vs IV, display-only paper call, small-sample proof (CEO surprise exits + one good + one bad; SAME vs WIDE by frozen tests, never above yellow).
- Magnitude (`crowd_data/magnitude.py`, dial `driver_lab.magnitude`, pre-registration `docs/plans/driver-lab/MAGNITUDE-PREREG.md`, rules frozen in config first): direction + size spread of the day-5 move conditioned on layer x company size (SEC cover-page shares x close; command `shares-fetch`, 5/s, cached) x pre-event volatility; train to 2024, test 2025+, gate on residual IQR / raw IQR; relatedness-weighted cone, spillover capture per linked name, CEO-exit split (descriptive). Valuation, positioning, analyst/headline emotion parked. Founder-led list is hand-mapped (editable).
- Universe + graph (`crowd_data/universe.py`, `crowd_data/graph.py`, dials `driver_lab.universe` and `driver_lab.graph`, Amendments 1-2 in `docs/plans/driver-lab/MAGNITUDE-PREREG.md`): the app shows only the AI tech complex (hide only, data and exam anchors stay). RULE: every background fact (public/private, ticker, exchange, IPO, lock-up, index date, relationship) carries a live source and a retrieval date in `calendars/universe_corrections.csv` / `universe_anchors.csv`, or is marked unverified; unverified facts feed nothing (no weights, no spillover layer). `universe-audit` checks tickers against SEC's exchange file (5/s). Graph edges (hand-mapped with status + 10-K links) are measured per edge from price history vs SPY and SMH (sign, size, lag, capture, down/up and regime splits); a changed edge set writes a new `store/graph/graph_vN.json`. Spillover heatmap layer = dose x capture x decay, display only.
- Day cells (`crowd_data/day_cells.py`, `timeline_model.build_table`, dial `timeline_model.cells`, trial 4, Amendment 3): ONE ticker-day table holds every factor (dose, pools, novelty, anchors and chain step, mood, IV/put-call, volume, surprise, regime, layer/size/jumpiness/run-up/beta/key-person, graph spillover, cone median); the cell model reads only from it. `integration` audit in event_cards.json lists each factor: linked yes/no, coverage, source, colour, join made or why parked (valuation parked; signal-vs-options is an output, never an input). Graph edges are measured on two source sets: reader-event days (strict) and any big-move day (Amendment 4).

- League dials (emci 2026-12-14): no off-switches. Everything in `league.anchor` (live poll, types, relevance, linked events, window flags, tiers, dedup) ships ON; graded live. Paper only. Do not add new switches.
