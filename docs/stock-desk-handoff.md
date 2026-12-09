# STOCK DESK — CLAUDE CODE HANDOFF v2 (single document, code-checked)
Compiled Dec 1, 2026 for emci-hub/ledger-stock-board (stocks.emgens.com).
v2 replaces the earlier handoff and its addendum; this FINAL copy adds Part 5 (owner ruling on fetch / draft / approve). It was checked against main at commit `c60cc60` (Oct 26, 2026).

## READ THIS FIRST — INSTRUCTIONS FOR CLAUDE CODE
You are building the Stock Desk face card. This file is the only source of truth.

Order of authority inside this file, newest first: **Part 5 (owner ruling: fetch / draft / approve) → Part 4 (code-assessment rulings) → Part 3 → Parts 1–2.** Section A is the build plan and already reflects Parts 4 and 5. If two parts still disagree after applying that order, STOP and ask the owner.

1. Pull main first. Work from a fresh clone or pull; local copies of this repo may be months behind GitHub.
2. Read this whole file before writing any code.
3. Save this exact file into the repo as `docs/stock-desk-handoff.md` and commit it first. Never edit it. If something in it needs to change, write a proposal for the owner instead.
4. Update `CLAUDE.md` at the repo root: copy Section A's "Ground rules" into it word for word, add the line "Before any work, re-read docs/stock-desk-handoff.md. It is the source of truth; on any conflict, STOP and ask the owner.", and mark the existing "THE CURRENT JOB — full revamp" section as PAUSED. Delete nothing from CLAUDE.md.
5. Follow the owner's standing workflow. **Step 0 is plan only:** write `docs/plans/phase-1/PLAN.md` and `docs/plans/phase-1/HANDOFF.md`, open ONE draft PR containing only docs, report, and STOP until the owner says go. HANDOFF.md is the progress file (done / owner checks / next / Later list / chunk status / open questions). There is no separate PROGRESS.md.
6. After "go": one chunk per session, then stop and report. Each chunk reads only CLAUDE.md, its chunk brief in PLAN.md, and HANDOFF.md. If a session resets, re-read those three before continuing.
7. Tests first inside each chunk: write the failing test, then the code. The fast check is `npm test`; run it once before pushing. If it fails, fix and re-run once; if it still fails, list it in HANDOFF.md and stop.
8. Commit locally; push once per chunk. Never merge, never deploy. The owner merges.
9. Never: place trades, send offers or write to a brokerage; show personal-tier data (yfinance) on an ungated page; hard-code any credential; set secrets yourself (tell the owner the env var name to set on Render); or silently change a number, label or rule.
10. A diff outside the chunk's Files list, or anything unclear: STOP and ask. Never guess a rule, a number or a file's owner.
11. End-of-chunk report, three parts: what changed / what the owner checks / next step. Include the PR link, test results, env vars the owner must set, and a numbered list of open questions to answer as one batch.

**One open input blocks one test (not the build):** the NVDA fixture's OPTIONS < 1 YR grade of B+ needs the flagship contract's P(double before expiry), which the package never states. It is a judgment input, so it is never invented. See Part 4, ruling F2.

---

# SECTION A — IMPLEMENTATION PLAN
Repo: emci-hub/ledger-stock-board · Stack: Node 22 + Express 5, Turso (libSQL), Render free tier, node-cron. The package is Section B of this file (there is no separate docs/stock-desk-package.md).

## Ground rules (put these in CLAUDE.md at repo root so every session loads them)
1. Spec is law. Canonical names copied character-for-character: FOUND/ASSESSING/WATCHING/RESOLVED · STRONG PASS/PASS/YELLOW/SOFT FAIL/HARD FAIL · LONG HOLD/SWING/LEAP/PASS · LONG-TERM STOCK / OPTIONS < 1 YR / OPTIONS > 1 YR · GREAT/GOOD/NO-GO · REAL/PROJECTED. Define once in lib/faceCard/constants.js, import everywhere.
2. No hard-coding. Code = rules + constants + names only. Every stock value comes from the stored record. No ticker, price, date or dollar threshold in lib/ or routes. No `if (ticker === ...)`.
3. Judgment is never computed. Case %, odds, pros/cons chances and dips, bands, modifiers are read from a versioned assessment record (author, timestamp, reason). Code only does the arithmetic the spec defines.
4. Missing input renders "unknown" / UNVERIFIED. Never a default number.
5. Never: place trades, send offers, write to a brokerage, render personal-tier data on an ungated page, hard-code a credential, silently change a number/label/rule.
6. One draft PR per piece of work, built one chunk per session. Do not start the next piece until the owner merges.
7. Tests first: write the failing golden test before the code.

## Facts about the existing code (verified; do not re-derive)
- `server.js` is 1,674 lines. `express.static` is mounted at line 182; anything mounted after it does not protect files in `public/`.
- `server.js:128-131` — dev-status password with a hard-coded fallback. The dev gate around it (lines 133-171) uses a never-expiring cookie, a plain `===` comparison, and accepts the password in the URL query string. It is not reusable as the site gate.
- The old dev password is in a public repo's git history. It is burned: never reuse it anywhere.
- `server.js:1424` (07:00) and `server.js:1508` (13:00) — crons with no timezone set, so they fire in UTC. Both return early when AI is paused. The 07:00 job bundles discovery + board refresh + AI analysis + market mood; the 13:00 job retries the morning's failures. Server-side prices come from Twelve Data (daily quota), not yfinance.
- `server.js:342` — `POST /api/paper/sync` is a working token-auth pattern (both sides hashed, timing-safe compare, 503 when the env var is unset). Copy this pattern wherever a token endpoint is needed.
- `scripts/sync_site.py` (runs on the owner's machine) calls `GET /api/paper` with no credentials before and after its token POST (lines 258, 273).
- `.github/workflows/wake-for-jobs.yml` pings `GET /healthz` to wake the Render service before each cron.
- Render free tier spins down after 15 minutes idle and may restart at any time; nothing held in memory survives.
- `cors()` is open to every origin (`server.js:177`).
- No `test/` folder and no CI test workflow exist. `npm test` currently runs two scripts in `scripts/`.
- The only existing card is `buildCardHtml` in `public/board.html:882` (client-side). No face card exists; build fresh.
- `price_history_log` exists (`db/schema.js:432`: ticker, date, close, recorded_at) with no source column.

## Phase 1 — card from a saved record + locked tests (no AI, no paid data)
Two PRs, three chunks. Phase 1 uses fixture JSON files only; no new database tables.

### PR 1 — Chunk 1a [Opus] — gate, dev-status cleanup, price-only cron
This is the only chunk that changes the live site: from the moment it merges, every visitor needs the password. It ships alone so it can be rolled back alone.

In scope:
- **Shared-password gate over the whole stocks subdomain**, mounted before `express.static`.
  - Env vars the owner sets on Render: `STOCKS_GATE_PASSWORD_HASH` (scrypt hash) and `STOCKS_SESSION_SECRET` (random, 32+ bytes). Either unset → every gated route answers 503. Fail closed.
  - `scripts/hashGatePassword.js` — the owner runs it locally to turn a password into the hash. It prints the hash only; it never writes or logs the password.
  - Login page + `POST` login. Password accepted in the POST body only, never the URL. Timing-safe comparison. Login attempts throttled.
  - Session = stateless signed cookie carrying an expiry; `HttpOnly`, `Secure`, `SameSite=Lax`. `app.set("trust proxy", 1)`.
  - Open without login: `GET /healthz`, the login page and its own assets.
  - Bearer token (`PAPER_SYNC_TOKEN`, existing pattern): `POST /api/paper/sync` and `GET /api/paper`. A logged-in browser session also reads `GET /api/paper`.
  - Restrict `cors()` to the site's own origin.
- **Remove the hard-coded dev password**: delete `DEV_STATUS_PASSWORD`, its fallback, and the `ledger_dev` cookie. `/dev-status` and every `/api/dev/*` and `/api/admin/*` route sit behind the same gate.
- **Price-only refresh**: extract the mechanical price pull from the 07:00 and 13:00 jobs into a step that runs whether `AI_ENABLED` is on or off. Discovery and every AI step stay behind the switch exactly as today. Trace the real code path before changing it; if a price pull cannot be separated from an AI call without touching protected logic, STOP and ask. Cron times stay as they are (UTC); the PR description states them in both UTC and Calgary time.
- Tests: gate blocks a static file and an API route without a cookie; fails closed with env unset; `/healthz` stays open; bearer token reads `GET /api/paper`; price step runs with AI off and makes no AI call.
- `.github/workflows/test.yml` running `npm test` on pull requests; `npm test` extended to run `node --test` (built-in runner, no new dependencies).

Not in scope: any face-card code; changing discovery or cadence; SEARCH_PASSWORD behaviour.
Done check: `npm test` green; the PR report names the two env vars and the hash-script command.
Owner checks after merge: site asks for the password; wrong password is refused; the daily sync from the owner's machine still succeeds; the wake workflow still passes.

### PR 2 — Chunk 1b [Opus] — the math and the locked tests
Files: `lib/faceCard/*`, `test/*`, `test/fixtures/*`, `data/marketHolidays.json`.
- `lib/faceCard/constants.js` — letter cutoffs as lower bounds (≥88 A, ≥83 A−, ≥78 B+, ≥73 B, ≥68 B−, ≥60 C+, ≥50 C, else D), notch ladder (A · A− · B+ · B · B− · C+ · C · D), band points (+8/+3/0/−15), rent % (4/8), >1yr breakeven rows (anchor, anchor+20%), IV gate 80, P(double) bands (55/45/35/25, top band = A), unpriced cap B, display rounding (half up to whole percent), market timezone America/New_York.
- `lib/faceCard/score.js` — one grade function used by BOTH Total Rank and LONG-TERM STOCK; contiguous bands; below-GREAT-low flag; ±1 notch only with a reason string.
- `lib/faceCard/options.js` — <1yr grade from P(double); >1yr rent/yr = (premium − max(0, price − strike)) / years, thresholds in $ = % × price; unpriced → cap B "grade set at quote"; stale quote (older than the current session) → Stale flag.
- `lib/faceCard/gates.js` — countdown, grade expiry at next gate. Every time-dependent function takes `now` as an argument; nothing reads the system clock directly. Sessions and day counts use America/New_York and the holiday list in `data/marketHolidays.json`.
- `test/fixtures/`: NVDA (golden, Part 2 §5, `now` pinned to Dec 1, 2026, price 159.00), TSLA (FOUND, no grades/bands), ZZZT synthetic merger (below-zone flag, NO-GO −15, between-bands 0, ±1 notch, priced >1yr, stale quote, no reversion layer).
- `test/no-hardcode.test.js` — fails if any fixture ticker or price string appears in `lib/faceCard/` or `routes/faceCard.js`.
- The NVDA <1yr B+ assertion reads P(double) from the fixture. Until the owner supplies it (ruling F2), that single assertion is marked todo with the reason printed; every other assertion is live.
Done check: `npm test` green; every §5 derived value reproduced (A− from 80 + 3, −34%, +50%, $287, ~$6 and ~$13 rent, 3 days).

### PR 2 — Chunk 1c [Sonnet] — record, routes, card page
Files: `lib/faceCard/record.js`, `routes/faceCard.js`, `public/stock.html` (+ its js/css), one mount line in `server.js`.
- Record schema (JSON) with validation; the card refuses to render odds with no record behind them.
- Routes in `routes/faceCard.js` (not inline in server.js): `GET /stock/:ticker`, `GET /api/card/:ticker`, both behind the gate.
- Render the §10 anatomy in exact order. Chart slot in Phase 1: the branch data printed as text (price band + chance % per branch, anchor price), labelled "chart arrives in Phase 3". Board rank is read from the record; absent → "unknown".
- A FOUND record renders no grades and no bands.
Done check: `npm test` green; NVDA page matches every §5 value; PR marked ready only by the owner.

## Phase 2 — assessment records (append-only)
Tables assessment_records, card_change_log. Each change appends a version + reason; card shows author + as-of. Legacy ignore/watch/add/avoid mapped once and printed. (Owner answers the 12 audit questions first.)
Per Part 5:
- Two token-auth endpoints, both copying the paper-sync pattern (closed with 503 when the env var is unset). Env vars the owner sets on Render: `ASSESSMENT_OWNER_TOKEN` and `ASSESSMENT_AGENT_TOKEN`.
- The author is taken from which token was used, never from the request body. Agent token → the record is stored with `status='draft'` and author `agent:<name>@method-<version>`. Owner token → author `owner`, stored as a live record.
- Owner-token approve endpoint (API only, no page yet): promotes one named draft to a live record, writes an approval event (who, when, draft id) to card_change_log, and keeps the link from the approved record back to its draft and author.
- Drafts are invisible to the card: `GET /stock/:ticker` and `GET /api/card/:ticker` never read or return a draft.
- Tests: a draft never renders on the card or appears in the card API; promotion without an approval event fails; promotion with the agent token or with only the site login fails; author accepts `agent:*` and `owner` and rejects a body-supplied author that does not match the token.

## Phase 3 — prices + chart
yfinance runs on the owner's computer, so prices are **pushed**, not pulled: extend the owner-side uploader to send EOD closes to a new token-auth POST. Add a `source` column to price_history_log (or a separate table) so Yahoo and Twelve Data closes never mix unlabelled. As-of + "Delayed" badges; a missed or failed push shows as Stale. Chart: history left, branches right, dashed anchor line, two-stage all-good branch, % at branch ends, date axis.

## Phase 4 — gates, board, decouple
Board under states, four reason-chip drivers only, re-sort stamped with time + reason, WATCHING/RESOLVED protected, Hot row cap 5–7.

## Phase 5 — proposals
card_proposals table; flagged only; owner approval promotes and logs. Adds the owner's approve screen (the "tap") on top of the Phase 2 approve endpoint, so drafts and system proposals share one approval channel. Approval still requires the owner credential, never the shared site password alone.

## Phase 6 — options data
options_quotes + Desk-owned iv_series from day 1 (one series definition, printed). OI labelled prior session.

## Phase 7 — cleanup
Retire old buildCardHtml template and legacy Long rank placeholder.

## Drift guards every PR
- Golden + no-hardcode tests must pass in CI.
- PR description lists every spec section touched.
- Any changed expected test output is listed with its reason in `docs/plans/<pr>/causes.json`. No silent baseline rewrites.
- Any number/label/rule change outside the spec = proposal for the owner, not a commit.

---

# SECTION B — THE LOCKED PACKAGE
# THE STOCK DESK — COMPLETE PACKAGE
Compiled Dec 1, 2026. One document, three parts. This package supersedes every earlier version of its parts sent separately.

What this is. The complete build package for the Stock Desk face card: a system that takes a stock ticker, runs a structured assessment (news → motive → opposition → checks → verdict → pricing), and renders a standardized face card on a board — then keeps the card current with daily refreshes and re-grades at gates. The long-term product: a private site (stocks.emgens.com) where a ticker is fed in and the card comes out; a rank list that flags which tickers earn cards is the NEXT build, after the card is proven.

How the parts fit.
Part 1 — The Compiled Spec is the law: the method, the pipeline, the face card standard (Section 10), pricing and display rules, and the anti-drift rules.
Part 2 — The Card Build Prompt is the want: what to build, source to end, with the NVDA card as the locked proof fixture.
Part 3 — The Audit Reply is the latest rulings: answers to the code audit (no real card exists yet; build fresh, in phases), three standing fixes, and four design decisions. Where Part 3 and Parts 1–2 ever differ, Part 3 governs — it is the newest word. (The spec and prompt have already been updated to match it, so differences should be none; if one appears, stop and ask the owner rather than picking silently.)

Status. Phase 0 (lock the spec) is completed by this package. Next is Phase 1: show a card from a saved record, with the NVDA mock as the locked test — no AI, no data costs. Phase numbering throughout is the audit's (Phase 0 = spec lock, Phase 1 = card + locked test, Phase 2 = versioned assessment records).

Data source, settled. The site's data is yfinance (unofficial Yahoo Finance puller, run on the owner's computer): personal-use only, delayed options data, can break or rate-limit without warning. It may feed the face card once the stocks pages are behind the login gate specified in Part 3 (a private dashboard is its licensed use). A public version requires a paid licensed feed and is a separate, later decision.

Still open. Twelve questions from the code audit are not in this package; they will be answered as one batch before Phase 2. Nothing in this package authorizes placing trades, sending offers, or touching a brokerage account — the system advises and displays only.

---

# PART 1 — THE COMPILED SPEC
THE STOCK DESK — COMPILED SPEC
emci × emuse · Compiled Dec 1, 2026 · Read this whole document before building, extending, or re-implementing any part of the Stock Desk.
Purpose: any AI or developer should be able to pick this up cold and build the same desk — not their interpretation of it. Where this spec and any other document disagree, this spec wins for design; the dossier files win for facts about a specific stock.
Evidence base: the Person-Story Desk Playbook (15-case backtest, 2015–2025), live desk practice Nov–Dec 2026, and the UI/pricing research of Dec 1, 2026 (~/workspace/research_notes/stock-desk-ui-pricing-20261201-1606/report.md). Claims the research could not verify are labelled UNVERIFIED here and must not be restated as fact downstream.

## 1. WHAT THIS IS — AND IS NOT
The Stock Desk is a system for finding news-driven dislocations in stocks worth owning, assessing them with a fixed method, and watching dated gates until each story resolves — so that buy decisions (long-term shares, options swings, 1–2 year options) are made from prepared analysis instead of headlines.
It is: a method (rules), a set of dossier files (the truth), and a board/display (a view).
It is not: a trading bot (it never places trades or sends offers — the user executes everything), a tip feed (every claim carries its basis and date), or a second brain (the display calculates no verdicts; if display and dossier disagree, the dossier wins).

## 2. THE THREE LAYERS (never merge them)
METHOD — the pipeline and playbook rules (§4–§8). Changes rarely, and only by the user's ruling, recorded here.
FILES — one dossier per stock (§5) plus one Board index (§6). The single source of truth. Analysis is written once; later work reads state instead of re-pulling the world.
DISPLAY — board and dossier views (§9), later a website. A window onto the files. It renders; it does not grade, average, or invent.

## 3. THE UNIVERSE
Tier A — tech majors: mega/large-caps (>$20B) with stable earnings before the event. Dislocations here are usually story, not business.
Tier B — top prospects: smaller high-growth names with real products and real filings. Wider error bars; the checks do not soften.
News is the finding layer. Headlines surface candidates; filings confirm them. A filing (8-K, 10-Q) is the inspect button, never the discovery channel.

## 4. THE STATES (a stock is in exactly one)
FOUND — signal logged, nothing graded: ticker, date, headline, source quality. No signal, no file.
ASSESSING — three questions, in order (cheapest trap-killer first):
MOTIVE — who benefits from this happening, and how? A hypothesis, with what confirms it and what kills it. No motive, no trade.
OPPOSITION — who stands against it, with what? A named party actually pushing (accuser, agency case, signed short report, lawsuit, blocking shareholder) — or an empty chair, which is itself a finding: opposition made only of questions and coverage evaporates; opposition with a name and a filing leaves residue.
CHECKS — adapted to story type: product flag (a regulator grounded/banned/refused the core product, or production/sales halted, unresolved = HARD FAIL) or deal-mechanics flag for mergers (can it close: boards, votes, regulators); accounts check (earnings on schedule, guidance intact/raised, no Item 4.02/4.01/NT filing; earnings out but 10-Q withheld = YELLOW with the filing deadline as a dated gate); govt flag (BACKS / NEUTRAL / AGAINST — grades whether the resolution sticks; AGAINST caps the tier).
VERDICT — a tier + a play type (§7). Person-stories use the Playbook ladder verbatim: STRONG PASS / PASS / YELLOW / SOFT FAIL / HARD FAIL (HARD FAIL = filings broken OR product flag open; it has never been wrong in the backtest). Other story types use the same words with flags stamped.
WATCHING — a play is on or a gate is pending. Dated gates only, each naming what resolves, what upgrades, what kills.
RESOLVED — outcome written, the stated odds scored against it, lessons folded back into the method. A resolved dossier is never edited again except to append its score.

## 5. THE DOSSIER (one per stock — the truth)
Fixed fields, in this order. State and play-type names are byte-identical in every surface (dossier, board, alerts, website) — a concept under two names is a drift bug.
```
# <TICKER> — <Company / story name>
State: FOUND | ASSESSING | WATCHING | RESOLVED · Opened: <date> · Story type: person-story | merger/control | <other>
Signal (one line): <headline> — <date>, source quality: wire | filing | rumor
## Motive — hypothesis · confirms it · kills it
## Opposition — named, with what · or EMPTY CHAIR
## Checks — product/deal flag · accounts · govt
## Verdict — tier · play type
   Pros: each with a % (and its basis: sources counted, as-of date)
   Cons: each with TWO numbers, both unit-carrying — % chance it happens · estimated PRICE DIP if it hits (a % range, judgment). (The earlier unitless "matters %" is retired — see §10.)
   The one fact that changes the tier — and its date
## Pricing (WATCHING dossiers; §8)
   Zones: up to three, each printed as range · derivation · as-of
   Catalyst → expiry map (options plays): catalyst · date-certainty (confirmed/soft/undated) · chosen expiry · IV measure used
## Watch — gates (date · session timing · confirmed?) · upgrade trigger · kill trigger
## Log — dated entries; odds stated at decision time, for scoring
```
File rules: supersede in place (one current version of every fact; old versions are replaced, not accumulated); date every change in the Log; never duplicate a dossier — if a stock's file already lives elsewhere (e.g. NVDA's lives in the options topic file + goal brief), the Board points to it instead of copying it.

## 6. THE BOARD AND THE HEAT SORT
The Board lists every live stock under its current state, one line each: ticker · state · play type · next gate + countdown · price-vs-zone · one-line status · dossier pointer.
Re-sorting ("heat") — published drivers, never an opaque score. A card's rank is explained by reason chips drawn from exactly four drivers: state change · days-to-next-gate · material-news recency · price entering a zone. Every re-sort is stamped with its time and reason ("Re-ranked 14:32 — gate confirmed"). No weighting formula is evidence-backed (UNVERIFIED as a standard); the four drivers are Desk design, and they must stay visible so any reader can audit why a card sits where it sits.
Protection rule: FOUND and ASSESSING re-sort freely on any material news. WATCHING and RESOLVED are never silently re-ranked by a headline — committed positions move only on a state change, a trigger firing, or the user's ruling. The visible Hot row is capped at ~5–7 cards; overflow goes to a digest, not a longer wall.

## 7. PLAY TYPES AND MONEY RULES
The verdict names exactly one play type:
LONG HOLD — shares on the story discount, held through resolution and beyond; the backup layer (if the thesis delays a year or two, shares earn back even a total options loss).
SWING — dated options around a catalyst capable of good news (the strongest rule in the backtest; a catalyst whose good mode is merely "nothing bad happens" is capped). Expiry after the catalyst (§8); winners in the backtest sat 6–13% OTM, cap ~15%.
LEAP — 1–2 year options for a slow grind with no near catalyst. Never a short ladder on a slow story.
PASS — a valid, valuable output. A pass with reasons is a trade that didn't lose money.
Money rules (never broken): piles never mix (shares money and options money are separate; no refills, no averaging down) · sell-on-double is law · expiry-week salvage (a contract dying that week with value left sells before the close) · no blanket kill switch on a small all-risk book · wait for price, never for news.
Odds discipline: state every layer separately (business holds / price bridge / contract hits its exit) and never multiply the layers — each contract's row is its own final number. For a sell-on-double trader, the real win chance is the touch chance, which at-expiry "probability of profit" understates. Every call is logged with its stated odds and scored when its gate passes.

## 8. PRICING (what computes, what doesn't — read the limits before building)
Buy zones. Every ingredient is a mechanical formula once inputs are fixed: pre-event close; dislocation trough (min(low) over a fixed window); retracement levels (High − r × (High − Low)); support/resistance as an interval (rolling min/max ± γ, γ = average absolute price increment); anchored VWAP from the event; nearest round level. The inputs are judgment: which event, which window, which anchor, what width. A WATCHING dossier carries up to three zones — (1) story zone: trough → pre-event close band; (2) structure zone: S/R interval or AVWAP-from-event band; (3) nearest round level below price — each printed as range · derivation · as-of.
Limits, stated plainly: a zone is a map of where other people's orders cluster (stop/take-profit orders demonstrably cluster at round numbers) and a risk frame — never a buy signal by itself; the verdict stays judgment. Level efficacy evidence is thin (best rigorous test: ~4.6 percentage points over arbitrary levels, FX only, gross of costs; retracement significance unconfirmed). "Zones beat single prices" as a returns claim is UNVERIFIED and the Desk does not make it. Zones go stale — bounce probability decays over time — so every zone carries its as-of and is recomputed, not inherited.
Options dates. Expiry is chosen before strike. Rule: the expiry must cover the catalyst date plus reaction room, with buffer scaled to date certainty — confirmed date (announced earnings, scheduled vote) → first expiry after the event may work; soft date (target/expected) → expiry with buffer beyond it; undated (ruling, review) → long expiry or no options. Trap: earnings released after the close on expiry day fall outside that expiry. DTE bands (swing 30–45 · thesis 60–90 · LEAPS >1 yr) are taught conventions — no exchange standard exists (UNVERIFIED as a standard); plan to exit a swing with ~14–21 DTE remaining. Implied move ≈ (ATM call mid + ATM put mid) / spot from the first post-event expiry.
IV discipline: IV rank and IV percentile are different numbers and can diverge wildly on the same day (documented example: rank 10 vs percentile 51). Fix one consistent daily IV series per ticker (30-day ATM or blended — pick one, print which was used), store the Desk's own series from day 1 (no vendor guarantees a consistent 252-day history; switching vendors must not orphan the math). IV percentile >~80 with no good-news-capable catalyst = NO TRADE. Earnings IV crush averages ~38% (vendor dataset, not peer-reviewed — treat as a planning mean, not a law).
Liquidity: judge spread + size + OI + volume together; skip spread >5% of premium or OI <1,000 (Playbook hygiene). Chain OI is always the prior session's number (OCC computes it after end-of-day clearing) — label it as such. EV table (bear/base/bull summing to 100%) or NO TRADE; best bet may be NO TRADE — mandatory when every EV ≤ 0 after costs.
Data feeds (as of Dec 1, 2026 — prices drift; re-verify before budgeting). Zone math needs only end-of-day prices: free tiers or ~$30/mo (Tiingo verified) suffice. A personal dashboard with delayed chains: MarketData.app Starter ($30/mo, verified) or Cboe's public delayed data (personal use; redistribution terms UNVERIFIED). Real-time chains: MarketData.app Trader $75/mo or Alpaca Plus $99/mo (both verified, non-professional terms). A public website is a different legal object: every vendor requires commercial/display licensing (from ~$333/mo verified, up to ~$2–2.5K/mo) — free and personal-tier data (including Yahoo/yfinance, which is personal-use-only with no official API) must never feed a public emgens page. IEX Cloud is dead (retired Aug 2024) — do not plan on it.

## 9. DISPLAY RULES (any surface: file, board, website)
Two levels, no third. Level 1 = board card: ticker · state chip · play-type chip · next gate + countdown (with confirmed flag) · price vs zone (in/above/below + as-of) · top pro · top con only · data stamp. Level 2 = the full dossier. Depth beyond two levels tests poorly; don't build it.
Every % prints its basis (sources counted / as-of). A probability without its basis is a decoration, not a number.
As-of means the data's time, not the page's time. Every price/zone/IV figure carries As of <time> <TZ> from its data timestamp; delayed data adds a prominent "Delayed 15 min" badge (exchange display policy mandates prominent delay labelling — the Desk adopts it as its own standard); a figure older than its expected freshness gets a visible Stale flag, never a footnote. The board header carries a board-level "Board as of …" stamp.
Alerts: events push, states persist. Push only on: price enters a zone (entering is an event; being inside is a state — indicator + digest only, never a repeated push), a state change, a kill/upgrade trigger firing. One proactive reminder when a gate is T-1 day. Everything else is digest. The reason is fatigue mechanics: non-actionable volume trains the reader to ignore the channel entirely.
Scales are printed where they're shown. Any score, %, or zone on a surface carries its definition on that surface (the Earnings Whispers pattern), in one canonical wording everywhere — the same legend discipline as the War Room: a machine reader can only use text that is actually on the page.

## 10. THE FACE CARD (v2.9, locked Dec 1, 2026 — the per-stock display standard)
§9's Level 1 is the compact board card. The face card is the full per-stock card (the dossier, rendered) — this section is its complete anatomy, top to bottom. Every element is mandatory; no element may be renamed, reordered, or dropped.
1. Header: rank on the board · ticker · company + story name · state chip · tier · next gate with date and countdown.
2. TOTAL RANK (top right): a letter grade for right now, with its two components printed beneath it — Case (the odds-ladder thesis-layer %, §7) and Price (discount vs the pre-story anchor, %). Grade anchors: score = Case% + band points (price in GREAT band +8 · GOOD +3 · between GOOD and NO-GO 0 · NO-GO −15); letters: ≥88 A · 83–87 A− · 78–82 B+ · 73–77 B · 68–72 B− · 60–67 C+ · 50–59 C · <50 D. Band scoring is contiguous (coder's audit, Dec 1): at or below GREAT's top scores as GREAT; above GREAT's top through GOOD's top scores as GOOD; above GOOD's top and below NO-GO scores 0; at or above NO-GO scores −15. A price below the authored GREAT low end keeps the GREAT score but flags the card "below zone — re-assessment due" — cheapness is scored by the band; a possible story break is handled by re-assessment, never double-counted in the math. The desk may adjust ±1 notch with the reason printed on the card (e.g. "+1: no expiry — the backup layer"); an unprinted adjustment is drift. Every grade carries an as-of stamp and expires at the next gate — it is re-issued after the gate, never carried across it.
3. MODIFIERS + BASIS TAGS (added Dec 1, the user's Real/Projected fix): the chart already splits real (history, left) from projected (branches, right) — the text layer now does the same. Every judgment element on the card carries a basis tag: REAL (already happened / on the record) or PROJECTED (a forward-looking judgment). Structural forces — government posture, plaintiff presence, product/deal flags — render as modifiers, a strip under the Total Rank, never as bare verdict stamps. Each modifier prints: sign (+ / −) · name · basis · and, for its projected part, the "if it holds → meaning" line with a chance. A modifier's event and its effect are tagged separately when they differ. NVDA's set: + GOVT SHIELD — event REAL (White House intervention Nov 21–23, reinstatement executed), effect PROJECTED: if the backing holds → the board cannot re-run the removal and a policy floor sits under the story; holds ~85% (judgment) · − CONGRESSIONAL HEAT — REAL (hearings on the calendar, adversarial) · − SEC INQUIRY — REPORTED, UNVERIFIED (if it formalizes → accounting overhang until a clean 10-Q). The govt flag (BACKS / NEUTRAL / AGAINST) is still assessed in the dossier by its definition (whether the resolution sticks); on the card it appears only in this modifier form. Pros and cons carry the tags too (e.g. "earnings power verified, guidance raised Nov 17" = REAL; "10-Q clean ~85–90%" = PROJECTED).
4. CHART (chart-first — the user reads the chart before any text, so the chart alone must carry the verdict): actual price history (left) → scenario branches (right), drawn on a date axis (event dates, gate dates, next print). The pre-story anchor is a dashed guide line across the whole chart at its price. The all-good branch is drawn in two stages: the leg (days) then the climb to full reversion at the anchor's height. Every branch end prints its price band and its chance % beside it. Scenario %s are the fork's stated odds (judgment, labelled).
5. REVERSION LAYER (only when earned): if the accounts check verifies earnings power intact/raised through the event, the card prints the snapback gap (anchor vs current price, %) and the all-good branch separates leg (the move in days) from destination (full reversion over the following weeks, with its own lower full-path %). If earnings power is not verified intact, there is no reversion layer and no destination branch — the layer is claimed per-case, never by default.
6. PROS / CONS: pros print with their chance % and their basis tag (§10.3). Cons print self-labelling — chance first, then "if it hits:" and the damage. The damage number's unit is the estimated PRICE DIP if it hits (a % range, judgment) — never a bare slash pair, never a unitless severity %. (The Nov 29 "matters %" is retired as of Dec 1, 2026: it had no defined unit. A con may add a plain word for thesis effect — "thesis breaks" — beside the dip.) Every % on the card answers "percent of what" or it does not ship.
7. TIMING LINES (two, always separate): shares ("in zone now — staged buying fits" / the applicable line) and options. The options line states the desk's law: an options play is weighted before its gate or not at all — waiting for confirmation forfeits the play; the line names the current posture (e.g. "ladder built Nov 25 at the fade — hold/exits only, no new premium into Dec 4").
8. THREE PLAY BOXES — GREAT / GOOD / NO-GO rows, each box in its own ruler:
LONG-TERM STOCK — ruler: price vs anchor. Bands are judgment inputs, authored in the assessment record with their rationale — trough / story zone / anchor inform them; no formula derives them (e.g. NVDA: GREAT $125–140 · GOOD $150–165 · NO-GO $190+). Current price marked inside its band. The bands are how the play grade moves with price. The box grade is computed by the same function as TOTAL RANK (§10.2) and must match it, unless a ±1-notch reason is printed in the box. (Fixture consequence, Dec 1: NVDA's long-term grade is A− — Case 80 + GOOD band 3 = 83 — not A; the A on the session's sample cards was a pre-formula judgment grade and is superseded.)
OPTIONS < 1 YR — ruler: underlying at entry + premium as % of underlying + breakeven vs the gate target. IV is a gate printed beneath the box, not a graded row: IV percentile >80 (30-day series) requires a good-news-capable catalyst and EV > 0, else NO TRADE. A post-gate entry is NO-GO at any price. The unpriced cap covers this box too (coder's audit, Dec 1): with no live contract quoted, the box is unpriced — grade capped at B, labelled "grade set at quote."
OPTIONS > 1 YR — ruler on the card (user view — only numbers visible on a broker order screen): breakeven vs anchor (GREAT ≤ anchor · GOOD ≤ anchor +20% · NO-GO above) and rent per year — rent = premium − max(0, price − strike), divided by years to expiry, printed in dollars at the current price (NVDA at ~$159: GREAT ≤ ~$6/yr · GOOD ~$6–13/yr · NO-GO > ~$13/yr; the underlying thresholds are ≤4%/yr and >8%/yr of the share price). Rent is per-year precisely so the rows hold for any expiry over one year. The full financing ruler lives in the dossier (§8 + the LEAP grading research): delta (GREAT 0.78–0.90 / NO-GO <0.60), extrinsic share (≤25% / >55%), annualized extrinsic vs the parity carry benchmark (interest on strike − dividends; ≤1.25× / >2×), IV percentile on the contract's own tenor (<50th / >85th), breakeven vs anchor — worst field binds. The dossier ruler sets the card's rows at assessment time; if it fails there, the card's grade is revised — the user sees the result, not the engineering. An unpriced >1yr play (no live contract quoted) is capped at grade B and labelled "grade set at quote."
Play-grade anchors: shares use the §10.2 score on the business-holds layer; <1yr options grade off the flagship contract's P(double before expiry) (≥55% A-band · 45–54% B+ · 35–44% B · 25–34% C+ · <25% C, moonshot-flagged); >1yr uses the shares scale on the thesis layer, capped at B while unpriced. ±1 notch with printed reason, as in §10.2.
Live-quote staleness (added Dec 1): on a live card, an options grade resting on quoted contracts carries the quote's as-of stamp; a quote older than the current session flags its box Stale and the grade displays as stale — a weeks-old quote never silently holds a grade. (A locked fixture's quotes are fixed test inputs and are exempt.)
9. FOOTER: card version · as-of stamp · grade expiry ("expires at the <gate> gate") · data-delay labelling per §9.
Update cadence: price-dependent fields (price vs bands, zone status, countdowns) refresh daily; scenario %s change only when their inputs change; a full re-grade happens on material news or a gate event. A refresh never silently edits a stated odd — the dossier log records what changed and why.
Proposals (the system's one self-improvement channel): the system may attach flagged proposals to a dossier — a better rung, band, strike, expiry, or a method rule it believes should change — each with its evidence and the rule it would amend. A proposal never alters a card, a grade, or the method by itself; only the user's approval promotes one, and the promotion is logged. Silent self-modification is drift and is prohibited (§13).
Judgment-input provenance (added Dec 1, on the coder's review): the odds on a card — Case %, the odds ladder, pros/cons chances and price dips — are judgment inputs, not calculations. They are entered by the user or an approved AI assessment as a versioned assessment record (author, timestamp, inputs, reason). The build/display layer never computes them and never changes them; every change appends to the dossier log, and the card shows the assessment's author and as-of time. Without this rule the no-drift promise does not hold: code can reproduce arithmetic, but it cannot reproduce judgment — so judgment is stored, versioned, and rendered, never regenerated.

## 11. WORKED EXAMPLE — NVDA (the desk's first case, as of Dec 1, 2026)
Signal: Nov 12, 2026 — CEO Jensen Huang resigns amid affair/spy reporting; stock −47% peak-to-trough ($239.24 → $125.53). Story type: person-story.
Motive: (board-side) remove a compromised CEO — contested; the desk's deliberate-scandal split is judgment, logged in the dossier home.
Opposition: EMPTY CHAIR on the espionage layer — no accuser, no charge, no agency case; the remaining "opposition" is congressional questions (a microphone, not a charge). A disclosure-layer shareholder suit exists; criminal/espionage plaintiffs: none.
Checks: product CLEAN · accounts YELLOW (earnings raised guidance; 10-Q withheld → Dec 4 deadline is the gate) · govt BACKS.
Verdict: tier YELLOW · play types LONG HOLD ($6K shares, hold for life; $200 = checkpoint, not exit) + SWING/LEAP ladder (dated calls, sell-on-double lines per rung).
Watch gates: Dec 1 House interview (statement out: affair admitted, spy claim denied, no defensive briefing ever received) · Dec 3 Senate testimony · Dec 4 10-Q — the fork. State: WATCHING. Dossier home: ~/memory/topics/options.md + ~/workspace/goals/nvidia-shares-and-december-options-ticket/files/NVDA-Position-Brief.md (the Board points there; no duplicate).

## 12. BUILD ORDER (for whoever builds the website)
Files first (done): pipeline, board, dossiers in ~/workspace/your_files/stock-desk/.
Board rendering: read dossiers, render §6/§9 exactly; the renderer computes sort order from the four published drivers and nothing else.
Pricing jobs: EOD zone recomputation per WATCHING dossier; IV series accumulation from day 1 (Desk-owned).
Feeds per §8: personal/delayed first; commercial display licensing is a separate, user-approved step before anything public.
Never in any build: order placement, offer sending, or any write action on a brokerage. The desk advises; the user executes.

## 13. ANTI-DRIFT RULES (binding on every future editor, human or AI)
One current version of every fact, in exactly one home. Supersede in place; archive the old version, never leave both standing.
Canonical names: states, play types, tier names, and field names are copied character-for-character from this spec.
Anything labelled UNVERIFIED here stays labelled until a source is retrieved and cited; a repeated claim is not a source.
Odds are stated as ranges labelled (judgment) unless they come from a named dataset; layers are never multiplied.
When this spec changes, the change is dated and appended below — the spec's own log.

### Spec log
Dec 1, 2026 (audit-reply tightening) — live-quote staleness rule added (§10.8): options grades on live cards carry their quote's as-of stamp; older than the current session = Stale flag, grade shown as stale. The audit reply was also tightened: the updated spec accompanies it (supersedes the coder's copy), the access-control method is named (shared-password gate over the stocks subdomain, hashed server-side secret, reuse an existing emgens gate mechanism if one exists), and phase references use the audit's numbering (Phase 0 = spec lock, Phase 1 = card + NVDA locked test).
Dec 1, 2026 (user's Real/Projected fix) — §10 gains item 3, Modifiers + basis tags: every judgment element on the card is tagged REAL (happened / on the record) or PROJECTED (forward judgment) — the chart's history/branches split extended to the text layer, the same Real-vs-projected discipline as the War Room books. Structural forces render as a modifiers strip (sign · name · basis · "if it holds → meaning" + chance for the projected part); the govt flag stays assessed in the dossier but appears on the card only as the GOVT SHIELD modifier (event REAL, effect PROJECTED). Government backing leaves the pros list. §10 items renumbered (chart 4, reversion 5, pros/cons 6, timing 7, boxes 8, footer 9); the build prompt mirrors it (§2.3, fixture updated).
Dec 1, 2026 — compiled from the Pipeline file, the Person-Story Playbook, and the Dec 1 UI/pricing research. Heat sort refined during compilation per the research: published drivers with reason chips replace any single "hot score," and WATCHING/RESOLVED are protected from silent re-ranking.
Dec 1, 2026 (coder's review, verified same day) — three fixes: (1) LONG-TERM STOCK grade must equal TOTAL RANK under the same function unless a ±1 reason is printed in the box — NVDA fixture corrected A → A− (80 + 3 = 83); (2) the build prompt's NVDA fixture is declared a golden test with fixed sample inputs, and its inputs were updated to the verified record (Kistenmacher class action = PLAINTIFF on the disclosure layer, espionage still NO PLAINTIFF; SEC accounting inquiry reported by WSJ/Reuters, unconfirmed — UNVERIFIED as an agency action; govt flag stays BACKS by the flag's definition — it grades whether the resolution sticks — with the congressional/SEC opposition printed, not hidden); (3) judgment-input provenance added (§10): odds are authored, versioned assessment records, never computed by the build layer.
Dec 1, 2026 (later) — Card v2 locked as §10 from the live design session: total rank with printed components and gate-expiry; chart-first rules (anchor line, two-stage all-good branch, chance % at branch ends, date axis); the reversion layer (leg vs destination, snapback gap, only when earnings power is verified intact); cons redefined — second number is the estimated price dip if it hits, the unitless "matters %" retired; three play boxes in GREAT/GOOD/NO-GO rows, each on its own ruler (shares: price vs anchor · <1yr: underlying + premium % + breakeven, IV as a gate · >1yr: breakeven + rent/yr on the card, full financing ruler in the dossier, worst field binds, unpriced capped at B); grade anchors defined; update cadence and the flagged-proposals channel added. Sections renumbered: worked example §11, build order §12, anti-drift §13.

---

# PART 2 — THE CARD BUILD PROMPT
BUILD PROMPT — The Stock Desk Face Card Generator
For the coder. Self-contained: everything needed is in this document. Pasted by the user; the user alone green-lights changes to it.

THE WANT, SOURCE TO END
Build the machine that turns a stock ticker into the Stock Desk face card — the same card, every time, for any stock, with no drift in structure, labels, or math.
The flow the user must experience: they give a ticker → the system gathers the record (price history, filings, news, options chain) → runs the assessment below → produces the face card exactly as specified → places the stock on the board → keeps the card current (daily refresh; full re-grade on material news or a gate event). The system advises; it never places trades, sends offers, or touches a brokerage account.
The method this implements lives in the Stock Desk Compiled Spec and the Person-Story Desk Playbook (the user's documents). Where this prompt and those documents disagree on a definition, stop and ask the user — do not pick one silently.

## 1. THE ASSESSMENT (run in this order for every ticker)
1. Signal — the news event that surfaced the stock: headline, date, source quality (wire / filing / rumor). No signal, no card.
2. Motive — who benefits from this happening, and how. A hypothesis, with what would confirm it and what would kill it.
3. Opposition — who stands against it, with what: a named party actually pushing (accuser, agency case, signed short report, lawsuit, blocking shareholder) — stamp PLAINTIFF — or questions/coverage only — stamp NO PLAINTIFF (an empty chair is a finding, not a gap).
4. Checks — product flag (regulator grounded/banned/refused the core product, or production/sales halted, unresolved = HARD FAIL) or, for mergers, deal-mechanics flag (can it close: boards, votes, regulators); accounts check (earnings on schedule, guidance intact/raised, no Item 4.02/4.01/NT filing; earnings out but the periodic report withheld = YELLOW, and the filing deadline becomes a dated gate); govt flag (BACKS / NEUTRAL / AGAINST — AGAINST caps the tier).
5. Verdict — tier (STRONG PASS / PASS / YELLOW / SOFT FAIL / HARD FAIL) + the odds ladder, layers stated separately and never multiplied: (a) business holds through the horizon — %; (b) price bridge — above $X by date Y — %; (c) per-contract chance of hitting its exit (for this desk, a double before expiry) — %. Every odd is a range labelled (judgment) unless it comes from a named dataset.
6. Pros / cons — every pro carries its chance %. Every con carries two unit-carrying numbers: % chance it happens, and the estimated price dip if it hits (% range). No unitless severity numbers anywhere.
7. Pricing — up to three zones, each printed as range · derivation · as-of: story zone (dislocation trough → pre-event close), structure zone (support/resistance interval or VWAP anchored at the event), nearest round level below price. A zone is an order-cluster map, never a buy signal by itself. Reversion layer: only if the accounts check verifies earnings power intact/raised through the event — then record the pre-story anchor price and the snapback gap (anchor vs current price, %), and split the upside scenario into leg (the move in days) and destination (full reversion to the anchor over the following weeks, with its own lower full-path %).
8. Gates — dated only: filings, hearings, prints, votes, expiries; each with date, session timing, confirmed flag, and what resolves / upgrades / kills.
9. Judgment inputs — the Case %, the odds ladder, and the pros/cons chances and dips are judgment inputs: they are entered by the user or an approved AI assessment as a versioned assessment record (author, timestamp, inputs, reason). The system never computes them and never changes them. Every change appends to the record's log, and the card shows the assessment's author and as-of time. A card rendered without a stored assessment record behind its odds is a defect.
Money rules the card must respect in anything it recommends: piles (shares money vs options money) never mix; sell-on-double is law; expiry-week salvage; no blanket kill switch; wait for price, never for news.

## 2. THE FACE CARD (render exactly this anatomy, in this order)
1. Header — board rank · ticker · company + story name · state (FOUND / ASSESSING / WATCHING / RESOLVED) · tier · next gate with date + countdown.
2. TOTAL RANK — letter grade for right now, components printed beneath: Case (odds-ladder layer (a) %) and Price (discount vs anchor %). Score = Case% + band points (current price in the long-term GREAT band +8 · GOOD +3 · between GOOD and NO-GO 0 · NO-GO −15). Letters: ≥88 A · 83–87 A− · 78–82 B+ · 73–77 B · 68–72 B− · 60–67 C+ · 50–59 C · <50 D. Band scoring is contiguous: at or below GREAT's top scores as GREAT; above GREAT's top through GOOD's top scores as GOOD; above GOOD's top and below NO-GO scores 0; at or above NO-GO scores −15. A price below the authored GREAT low end keeps the GREAT score but flags the card "below zone — re-assessment due." A ±1-notch adjustment is allowed only with its reason printed on the card. The grade carries an as-of stamp and expires at the next gate.
3. Modifiers + basis tags — every judgment element on the card carries a basis tag: REAL (already happened / on the record) or PROJECTED (forward-looking judgment) — the same split the chart already makes between history and branches, extended to the text. Structural forces (government posture, plaintiff presence, product/deal flags) render as a modifiers strip under the Total Rank, never as bare stamps: sign (+ / −) · name · basis · and for the projected part an "if it holds → meaning" line with a chance; an event and its effect are tagged separately when they differ. The govt flag is still assessed in the record (BACKS / NEUTRAL / AGAINST, by whether the resolution sticks); on the card it appears only in this modifier form.
4. Chart — chart-first: the chart alone must carry the verdict, because the user reads it before any text. Actual history left, scenario branches right, on a date axis (event dates, gate dates, next print). Dashed guide line at the anchor price across the whole chart. All-good branch in two stages (leg, then climb to the anchor's height) when the reversion layer applies. Every branch end prints price band + chance % beside it.
5. Reversion line (only when earned, §1.7): "Snapback gap +X% to the anchor" + the leg/destination split with %.
6. Pros / cons — pros with chances and basis tags (§2.3); cons self-labelling: "chance X% · if it hits: −A to −B%" (a plain thesis word like "thesis breaks" may accompany the dip). No bare slash pairs anywhere on the card.
7. Timing lines — two, always separate. Shares: the zone posture in words. Options: the standing law stated plainly — an options play is weighted before its gate or not at all — plus the current posture (e.g. "hold/exits only, no new premium into <gate>").
8. Three play boxes, each with GREAT / GOOD / NO-GO rows and its grade:
- LONG-TERM STOCK — ruler: price vs anchor. Bands are judgment inputs in the assessment record, with their rationale (trough / story zone / anchor inform them; no formula derives them); current price marked inside its band. Grade: the §2.2 score computed on layer (a). The box grade is computed by the same function as TOTAL RANK and must match it, unless a ±1-notch reason is printed in the box.
- OPTIONS < 1 YR — ruler: underlying at entry + premium as % of underlying + breakeven vs the gate target price. Beneath the box, the IV gate (a gate, not a row): IV percentile >80 on the 30-day series requires a good-news-capable catalyst and EV > 0, else NO TRADE; any post-gate entry is NO-GO. The unpriced cap covers this box too: with no live contract quoted, the box is unpriced — grade capped at B, labelled "grade set at quote." (NVDA's fixture B+ stands: its contracts are real positions, quoted Nov 25.) Live-quote staleness: on a live card, an options grade resting on quoted contracts carries the quote's as-of stamp; a quote older than the current session flags its box Stale and the grade displays as stale — never silently standing. (Locked-fixture quotes are fixed inputs and exempt.) Grade: off the flagship contract's P(double before expiry) — ≥55% A-band · 45–54% B+ · 35–44% B · 25–34% C+ · <25% C (flag moonshots as moonshots).
- OPTIONS > 1 YR — ruler on the card (user view; only numbers a broker order screen shows): breakeven vs anchor (GREAT ≤ anchor · GOOD ≤ anchor +20% · NO-GO above) and rent per year — rent = premium − max(0, price − strike), divided by years to expiry; card thresholds ≤4%/yr of the share price (GREAT) and >8%/yr (NO-GO), printed in dollars at the current price. The full financing ruler runs underneath, in the dossier: delta (GREAT 0.78–0.90 / NO-GO <0.60), extrinsic share of premium (≤25% / >55%), extrinsic vs the parity carry benchmark — interest on the strike minus expected dividends (≤1.25× / >2×), IV percentile on the contract's own tenor (<50th / >85th), breakeven vs anchor — worst field binds the entry grade. If no live contract has been quoted, the box prints the rows, marks the play unpriced, and its grade is capped at B ("grade set at quote"). Grade when priced: the §2.2 score on layer (a), then capped by the worst-field rule.
9. Footer — card version · as-of stamp (the data's timestamp, with a prominent "Delayed 15 min" badge on delayed data, and a visible Stale flag on any figure older than its expected freshness) · "grades expire at the <gate> gate."
Board placement: the card's stock joins the board under its state, ranked by the four published drivers — state change · days-to-next-gate · material-news recency · price entering a zone — shown as reason chips, every re-sort stamped with time + reason. FOUND/ASSESSING re-sort freely; WATCHING/RESOLVED are never silently re-ranked by a headline. Hot row capped at 5–7.
Updates: price-dependent fields refresh daily; stated odds change only when their inputs change, and every change is logged with its reason; material news or a gate event triggers a full re-grade. A grade is never carried across its gate.

## 3. SELF-IMPROVEMENT — FLAGGED PROPOSALS ONLY
The system may propose better recommendations than the card shows — a better rung, band, strike, expiry, or a method rule it believes should change. Every proposal is attached to the stock's record as a flagged proposal with its evidence and the rule it would amend. A proposal never changes a card, a grade, a band, or the method by itself. Only the user's approval promotes one, and the promotion is logged with its date. Silent self-modification of any number, label, or rule is prohibited — that is the drift this build exists to prevent.

## 4. DATA AND HONESTY CONSTRAINTS
- Prices for zones: end-of-day is sufficient. Options fields (premium, breakeven, IV, Greeks, OI): delayed data is acceptable for a personal dashboard, always stamped as in §2.9; chain OI is the prior session's number and must be labelled as such.
- Free or personal-tier data (e.g. Yahoo/yfinance) is personal-use only and must never feed a public page. A public site requires commercial display licensing — a separate step the user approves explicitly; do not build the public version on personal-tier data.
- One consistent IV series per ticker, stored by the system from day 1, with the series definition printed wherever an IV percentile appears (IV rank and IV percentile are different numbers; never mix them).
- Anything the system cannot verify is labelled UNVERIFIED on the card or in the record — never smoothed over, never dropped silently.
- Canonical wording: state names, play names, tier names, box names (LONG-TERM STOCK · OPTIONS < 1 YR · OPTIONS > 1 YR), and row names (GREAT · GOOD · NO-GO) are copied character-for-character everywhere — board, card, alerts. A concept under two names is a defect.

## 5. PROOF CHECK — THE NVDA FIXTURE
The NVDA fixture is a structure-and-math golden test with fixed inputs. Its facts and odds are sample inputs, not current views. Live cards get their content from the stored assessment record (§1.9).
Feed the system NVDA as of Dec 1, 2026 (delayed prices may differ by small amounts; structure, labels, rules, and derived values must match). The card must show:
- Assessment inputs (sample): Opposition — PLAINTIFF (disclosure layer): securities class action Kistenmacher v. NVIDIA, N.D. Cal. Case No. 5:26-cv-13448, filed Nov 9, 2026 (alleges the affair/Megaspeed facts were not disclosed; class period Oct 9, 2025 – Nov 8, 2026) · NO PLAINTIFF (espionage layer): no charge, no accuser, no agency case on the spy claim · SEC accounting inquiry: reported by WSJ and Reuters (Nov 2026, enforcement staff examining accounting practices), not confirmed by the SEC — UNVERIFIED as an agency action · Govt flag: BACKS (executive branch backed the reinstatement and it stuck; Congress adversarial and the SEC inquiry are recorded under Opposition, never hidden).
- Header: #1 · NVDA — NVIDIA, the Jensen person-story · WATCHING · Tier YELLOW · next gate Dec 4 — 10-Q (3 days).
- Total Rank A− · Case 80 · Price −34% vs pre-story.
- Modifiers: + GOVT SHIELD — event REAL (White House intervention Nov 21–23; reinstatement executed) · effect PROJECTED: if the backing holds → the board cannot re-run the removal and a policy floor sits under the story; holds ~85% (judgment) · − CONGRESSIONAL HEAT — REAL (hearings Dec 1–3, adversarial) · − SEC INQUIRY — REPORTED, UNVERIFIED (if it formalizes → accounting overhang until a clean 10-Q).
- Chart: anchor guide line at $239.24; history through $125.53 trough (Nov 20) and ~$159 now; branches — all good $200–239 · ~50–55% with the leg $175–190 marked on the climb; messy $150–165 · ~30%; all bad $125–140 · ~15–20%; date axis: Oct 6 · Nov 12 resigned · Nov 23 reinstated · Dec 1 now · Dec 4 10-Q · Feb Q4 print.
- Reversion line: snapback gap +50%; full-reversion full-path ~35–40% by Q1 (judgment).
- Pros (basis-tagged): earnings power verified — revenue +103%, guidance raised Nov 17 REAL · hearings pass, nothing new 85–90% PROJECTED · 10-Q clean by Dec 4/9 ~85–90% PROJECTED · criminal layer stays dead 90%+ PROJECTED. (Government backing is not a pro line — it renders as the GOVT SHIELD modifier above.)
- Cons: 10-Q genuinely bad — 10–15% · if it hits: thesis breaks, price −30 to −40% · ugly hearing-clip day — 30–40% · if it hits: −3 to −5% · SEC civil bites — 5–10% · if it hits: −5 to −10%.
- Timing: shares IN ZONE now; options — ladder built Nov 25, hold/exits only, no new premium into Dec 4.
- Boxes: LONG-TERM STOCK A− (same function as TOTAL RANK; no adjustment printed, so it matches) — GREAT $125–140 · GOOD $150–165 (now ~$159 marked) · NO-GO $190+ · OPTIONS < 1 YR B+ — GREAT $140–155, premium ≤5%, breakeven ≤ $190 · GOOD $155–170 · NO-GO $185+ or post-gate, breakeven > $215 · IV gate printed (Dec 4 qualifies as good-news-capable) · OPTIONS > 1 YR B — GREAT breakeven ≤ $239, rent ≤ ~$6/yr · GOOD breakeven ≤ $287, rent ~$6–13/yr · NO-GO above · marked unpriced — grade set at quote, post-Dec 4.
- Board: NVDA at #1 with reason chips (in story zone · gate in 3 days · material news today); a second fixture stock, TSLA × SpaceX, at #2 in FOUND with no verdict and no pricing rows (a FOUND stock must not render grades or bands).
If any fixture value cannot be reproduced from the system's own gathered data, the system reports which input failed rather than approximating the value silently.

## 6. WHAT THIS BUILD NEVER DOES
No order placement, no offer sending, no brokerage writes of any kind. No hidden scores — every rank on the board and every grade on the card shows its inputs. No public page on personal-tier data. No silent edits to stated odds, bands, or rules — every change is stamped, logged, and, for method changes, proposed and approved first.

---

# PART 3 — THE AUDIT REPLY (LATEST RULINGS)
REPLY TO CODE — Face Card Audit (Dec 1, 2026)
Paste-ready. The updated Compiled Spec accompanies this reply and supersedes the version you have — it adds the modifiers strip and basis tags (§10.3), contiguous band scoring, bands as judgment inputs, judgment-input provenance, and the unpriced cap on both options boxes. Phase numbering below is the audit's: Phase 0 = lock the spec, Phase 1 = the card + the NVDA locked test.
Audit accepted. Build the card fresh on the saved-record pattern — one record per stock, checked before it's shown, its own page per stock. The phased plan is approved as listed. This reply plus the updated spec is the Phase 0 lock.

THE THREE FIXES
1. Price refresh: decouple it from the AI switch. Refresh is mechanical — it runs on its schedule (7 AM / 1 PM) whether the AI switch is on or off. The switch governs AI assessment work only, never plumbing.
2. Public site + personal-tier data: agreed, this breaks the spec. The method, specifically: a shared-password gate over the whole stocks subdomain — one password, set by me, entered on a login page, session cookie after login, the password stored as a server-side secret (hashed), never in code. If a gate mechanism like this already exists anywhere on emgens, reuse that exact mechanism instead of building a second one. The gate is in place before any real data renders on the stocks pages; the mock phase can proceed now (test data only). A public version is a separate, later decision with commercial licensing — not this build.
3. Hard-coded /dev-status password: remove it. No hard-coded credentials anywhere in the codebase; /dev-status uses the same auth as everything else.

THE FOUR DECISIONS
1. Names — agree. Card states (FOUND / ASSESSING / WATCHING / RESOLVED) are the only state vocabulary. The old ignore/watch/add/avoid verdict is a legacy label: map it once, print the mapping in the record, and never let it act as a second state system.
2. Bands — agree, and my wording was the problem. "Derived from" meant rationale, not formula. Bands are judgment inputs: they live in the assessment record with their rationale, authored and versioned like the odds.
3. Band gaps — agree, with the scoring stated exactly. Bands score as contiguous zones: at or below GREAT's top = GREAT (+8); above GREAT's top through GOOD's top = GOOD (+3); above GOOD's top and below NO-GO = 0; at or above NO-GO = −15. One addition: a price below the authored GREAT low end keeps the +8 but flags the card "below zone — re-assessment due." Cheapness is scored; a possible story break gets re-assessed, not double-counted in the math.
4. Unpriced cap — agree. The cap covers both options boxes: no live contract quoted → unpriced, grade capped at B, labelled "grade set at quote." NVDA's <1yr B+ stands in the fixture because those contracts are real positions, quoted Nov 25.

PHASE 1 FIXTURE
The locked test is the NVDA fixture in the build prompt, current version: A− total and long-term (same function), the modifiers strip (+ GOVT SHIELD with REAL event / PROJECTED effect · − CONGRESSIONAL HEAT · − SEC INQUIRY unverified), basis tags on pros/cons, and the TSLA counter-fixture in FOUND rendering no grades and no bands. The spec and the build prompt have been updated to match everything above — where this reply and those documents ever disagree, stop and ask; don't pick one silently.

ONE ADDITION — LIVE-CARD QUOTES
The fixture's B+ resting on Nov 25 quotes is fine for a locked test. On a live card, any options grade that rests on quoted contracts carries the quote's as-of stamp, and a quote older than the current session flags its box Stale — the grade displays as stale, it never silently stands for weeks.

DATA SOURCE — CONFIRMED
The watchlist's source is yfinance (unofficial Yahoo Finance puller, run on my computer): personal-use only, unlicensed, can break or rate-limit without warning, options data delayed. Ruling: the face card may use it once the stocks pages are behind the login gate — that makes the site a private dashboard, which is what yfinance is for. A public version needs a paid licensed feed (e.g. Polygon or Tradier for options) and is a separate, later decision. Every yfinance-fed number carries its delay/as-of stamp per the spec, and a failed or rate-limited pull shows as Stale — never as a silently frozen price.

THE OTHER 12 QUESTIONS
Send them in your next reply; I'll answer them as one batch before Phase 2 starts.
Standing rules stay: the system never places trades; proposals stay flagged until I approve them; no silent changes to numbers, labels, or rules.

---

# PART 4 — CODE-ASSESSMENT RULINGS (Dec 1, 2026)
These rulings come from checking the package against the actual repo. Where Part 4 and Parts 1–3 differ, Part 4 governs; Part 5 below governs over Part 4. Parts 1–3 above are reproduced unchanged; nothing in them was edited.

FIXTURE RULINGS
- F1 — Exact price. The NVDA fixture price is 159.00 (the package's "~$159"). A golden test needs an exact input.
- F2 — OPEN, owner input. The fixture shows OPTIONS < 1 YR at B+ but gives no P(double before expiry) for the flagship contract. The owner supplies it (it must fall in 45–54% to yield B+). Until then that one assertion is marked todo; it is never invented or back-solved.
- F3 — "A-band" (P(double) ≥55%) is the letter A.
- F4 — The ±1 notch ladder on every box is A · A− · B+ · B · B− · C+ · C · D.
- F5 — Letter cutoffs are lower bounds, so a non-integer score always lands in a band: ≥88 A · ≥83 A− · ≥78 B+ · ≥73 B · ≥68 B− · ≥60 C+ · ≥50 C · otherwise D.
- F6 — Printed percentages round half up to a whole percent (this reproduces −34% and +50%).
- F7 — "Current session", countdowns and day counts use America/New_York. Market holidays are stored as data, not code.
- F8 — Phase 1 chart slot prints the branch data as text, labelled "chart arrives in Phase 3". The drawn chart is Phase 3.
- F9 — Board rank in the header is read from the record in Phase 1; absent prints "unknown". The live board is Phase 4.
- F10 — Time is injected. Every time-dependent function takes `now`; the fixture pins it to Dec 1, 2026.

BUILD RULINGS
- B1 — Price refresh. Part 3 fix 1 stands, with its meaning made exact: the crons fire at 07:00 and 13:00 UTC and bundle discovery and AI work with the price pull. Only the mechanical price pull is freed from the AI switch. Discovery stays off until the owner says otherwise.
- B2 — Gate. Part 3 fix 2 stands. Additions: mounted before static files; fails closed; stateless signed cookie; `GET /healthz` open; `POST /api/paper/sync` and `GET /api/paper` accept the existing bearer token so the owner's uploader and the wake workflow keep working. The existing dev-status gate is not reused; it is replaced.
- B3 — The old dev-status password is treated as leaked (public repo history) and is never reused.
- B4 — Phase 1 ships as two PRs: the gate and security fixes alone first, then the face card. This narrows "one PR per phase" for Phase 1 only.
- B5 — Phase 3 prices arrive by push from the owner's computer; the server never runs yfinance.
- B6 — The existing long-term / short / penny revamp in CLAUDE.md is paused, not deleted, while the Stock Desk is built.
- B7 — Process follows the owner's standing workflow (plan first, one draft PR, one chunk per session, HANDOFF.md). No PROGRESS.md.

### Spec log (continued)
Dec 1, 2026 (code assessment) — Part 4 added: fixture rulings F1–F10 and build rulings B1–B7, from a line-by-line check against repo commit c60cc60. No text in Parts 1–3 was changed; Part 4 governs where they differ. One input remains open (F2).

---

# PART 5 — OWNER RULING: FETCH / DRAFT / APPROVE (Dec 1, 2026 — NEWEST WORD)
emci-approved. Where Part 5 and anything above differ, Part 5 governs. The text from "The fetch splits" through R3 and its tests line is the owner's wording, unchanged. R4–R8 are build clarifications added in the code check so R1–R3 can be enforced.

The fetch splits into three jobs:

1. **Retrieval** (EDGAR filings, prices, headlines) is plumbing. Automate it wherever it lives; it carries no judgment.
2. **Drafting** is the pipeline run as a formula — signal → product flag → accounts check → plaintiff check → govt flag → motive → opposition → tier → odds/bands. It happens OUTSIDE the app, agent-side, and produces DRAFT assessment records only.
3. **Approval** is the owner's alone. A draft becomes the record only on the owner's tap, through the same flagged-proposal channel as Phase 5.

For the app, nothing changes: never compute a verdict, never auto-publish an assessment.

Hold these open:

- **R1 — Agent authors.** Assessment records must accept an agent as the author. Keep the author field; record author identity plus method version, e.g. `agent:<name>@method-v2.9` or `owner`. Every approved record must trace back to its draft and author.
- **R2 — Drafts never land as records early.** Until Phase 5 (approval channel) exists, any agent draft that arrives is stored as a pending draft (separate table or `status='draft'`, never rendered on a card). No code path may promote a draft without an owner approval event, and the promotion is logged with date.
- **R3 — Filing chip (post-Phase 7, not now).** A filing alert may render as a board fact chip ("new 8-K") under the material-news driver. A fact, never a judgment; it never changes a grade, band or verdict.

Tests to add when the relevant phase lands: a draft record never renders on the card; promotion without an approval event fails; author field accepts `agent:*` values.

BUILD CLARIFICATIONS (added in the code check)
- **R4 — Author comes from the credential, not the request.** Two separate tokens: `ASSESSMENT_OWNER_TOKEN` and `ASSESSMENT_AGENT_TOKEN`. The agent token can only create drafts. If one shared token were used, any caller could label itself `owner` and R1 would be unenforceable.
- **R5 — The site password is not approval.** The gate password is shared with everyone who views the site, so being logged in proves nothing about being the owner. An approval event requires the owner token.
- **R6 — The approve endpoint ships in Phase 2, the approve screen in Phase 5.** R2 stands in full: no draft renders, and no code path promotes without an owner approval event. This only narrows R2's timing, so that agent drafts are not stranded with no way to approve them through Phases 2–4. Until the Phase 5 screen exists, approval is an owner-token API call.
- **R7 — "method version"** in the author string means the standard's printed version (the "v2.9" in the title of Part 1 §10). It is stored once in `lib/faceCard/constants.js` and read from there, never typed into an author string by hand.
- **R8 — Later list.** In-app retrieval of EDGAR filings and headlines (job 1) and the R3 filing chip are not in Phases 1–7. They go on the Later list in HANDOFF.md until the owner schedules them.

### Spec log (continued)
Dec 1, 2026 (owner ruling) — Part 5 added: fetch / draft / approve split, R1–R3 (owner), R4–R8 (build clarifications). Section A Phases 2 and 5 updated to match. Order of authority is now Part 5 → Part 4 → Part 3 → Parts 1–2.
