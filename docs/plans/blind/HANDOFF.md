# HANDOFF: blind training follow-up
- Status: B1 in progress.
## Picks (auto-recommend log)
- 2026-12-15 Alpaca streaming and tiers already ship in PR 85, so B5 is a verify-and-pilot step, not a rebuild. Reason: code present (league_live.py, alpaca_stream.ps1).
- 2026-12-15 2025 headlines: Finnhub store only starts 2025-12-16. Pick: run 2025 blind with headline columns flagged missing (never guessed), and pilot Alpaca news history in B5 (free data plan, emci already said yes to data-only). Not a fork: $0.
## Later
## B1 (built, run pending)
- Code: crowd_data/league_blind.py, `league_run.py --task blind`, config `league.blind`, tests/test_league_blind.py (4 pass, Python 3.13 sandbox; PC has 3.11 only).
- Run on PC (crowd-work-followup, PowerShell): `python crowd-data\league_run.py --task blind` -> data\league\blind\blind_report.md + blind_*_preds.parquet. Refits the full 2025-26 window; expect minutes-to-tens-of-minutes, no network, no spend.
## B2a (built, run pending): blind both-doors
- Code: crowd_data/league_doors.py, `league_run.py --task doors` -> data\league\blind\blind_doors_report.md, config league.blind_doors, tests/test_league_doors.py (4 pass). Prereg: BLIND-PREREG Amendment 1.
- Still in B2: decay per headline type blind, pillar dose, stacking (reuse league_decay / league_prop / stack_range with a walk-forward cut).
## Critical dates (emci 2026-12-15 21:00Z ask, built cloud-side, no PC needed)
- Done: CRITICAL-DATES.md (assessment), calendars/critical_dates.csv, league_critical.py, morning doc `calendar`, /calendar page + nav link, tests (python 3 files, node 1 file; node suite 155 pass).
- emci checks: after the next morning read + events push, open /calendar. NVDA's Dec 17 to Jul items should list; far earnings rows come once Finnhub's calendar has been fetched (`league_run.py --task calendar`).
- Later: Congress.gov hearing pipe (needs emci's free key), market-wide macro rows on the board.
- PC status: the Remote Control session went offline; blind + doors runs are still pending (B1 + B2a results not yet seen).

## Blind-run fix plan (emci 2026-12-16, done before any new feature)
Found by timing here: exact booster 94 s on 60k x 70 in this sandbox vs 0.7 s for the histogram booster; `train_hash` stringified the whole table on every refit.
1. Resume: `league.Ckpt` saves every finished 5-session section atomically (`<out_dir>/sections/<stage>/sNNNNN.parquet`); a restart with the same settings + table skips them, a changed key starts clean, a half-written file is refit (tests).
2. Detached: `crowd-data/blind_task.ps1` + `setup_blind_task.ps1` (task "Crowd Signal blind run", no schedule, 12 h limit, WakeToRun, SetThreadExecutionState keeps Windows awake while it runs, writes `blind_done.json`). Not tied to the chat session.
3. Speed: `fit_one(..., fingerprint=False)` in every walk-forward refit; `league.blind.boost_impl: hist` (blind run only; live guesses keep the exact booster, so live results are untouched). PICK: blind "boost" is therefore the histogram booster (same depth/rounds/rate, no row subsample); the blind report says so, and any claim about Boost carries that label.
4. Status: `<out_dir>/sections/status.json` (stage, section N of M, loaded vs fitted, elapsed).
5. Leak fix (nothing measured on later years): (a) per-ticker move scale (the unit of y and recent_move_x) is now an expanding mean of earlier QUIET days with the horizon embargo (`timeline_model.asof_base`, min 60 quiet days, else missing); (b) news decay days use the frozen priors only in the as-of table; (c) pillar weights re-measured per month from sessions before the month minus the embargo (`league_blind.asof_prop`). (a)+(b) live in a SECOND table `paper/day_cells_table_asof.parquet`, written by the same `driver_lab.py event-objects` run next to the unchanged live table; the blind run reads only the as-of table and refuses to run without it. Nov 30, 2022 start kept.
- Not fixed (flagged): `cellx` columns built from event paths (cone_p50_d5, spill, chain) still come from the full pipeline; cone uses only closed earlier cases by its own rule, spill/graph weights are full-history. Listed so the blind verdict carries the caveat.
- PC steps (one at a time, from emci): in crowd-work-followup run `git pull`, then `powershell -ExecutionPolicy Bypass -File crowd-data\setup_blind_task.ps1 -Start -RebuildTable`. It rebuilds the tables (event-objects, same command the 17:30 chain runs), then runs blind + doors in the background.

## Blind results in (2026-12-16): see BLIND-RESULTS.md. Direction no edge, size GREEN (boost +0.093 beats dumb vol +0.062 in every half-year), trust nothing, doors no class GREEN. Walk-forward took 242 s on the PC with the fixes.
- Run it again (resumes nothing, new settings key): `powershell -ExecutionPolicy Bypass -File crowd-data\setup_blind_task.ps1 -NoTask` after `git pull` in crowd-work-followup.

## Follow-up 2 (emci Dec 16 spec), branch claude/project-thread-j4inwl restarted from main dbc7bd8 (#86 merged)
### Step 1 news wiring
- 1a BREAK: `crowd-data/crowd_data/timeline_model.py` `build_table` (the `dataset(...)` call, ~line 191) built its extras dict from aux[t][3] (pcr) and aux[t][4] (filed) but never passed aux[t][5] (the talk frame), while the older model path (driver_lab.py:622) did. `dataset` then read `ex.get("talk")` = None and filled talk_missing=1, reco_missing=1 on every row. FIX: pass `"talk": aux[t][5]`. Put/call: `pcr` is built only from the options `volume` column; whether the stored options carry volume is checked per year by the coverage gate on the PC (dropped and listed if empty, never imputed).
- 1b TEST: `test_table_carries_headline_and_analyst_columns_on_the_right_dates_asof` (fails before the fix, passes after; later headlines moved 40 days change nothing earlier).
- 1c GATE: `league_coverage.py`, `league_run.py --task coverage`; the blind task refuses to run when a source has data in a year the table does not carry (exit 5). Needs a table rebuild on the PC to show real numbers.
- 1d LIVE: the live day table is written by the same `build_table` (introduced in #82, 2026-12-11; `talk` frame added to the older model path in #81, same day), so the live table's headline and analyst columns have been empty since the table first existed, 2026-12-11. The live paper desk's feature set is every numeric non-meta column (`paper_models.feature_columns`), so those two flags were constants. Report only: no live change here; the same fix will reach the live table on its next rebuild (it adds real values from 2025-12-16 on).

## Follow-up 3 (emci Dec 17 approval of the plan audit; branch claude/project-thread-j4inwl)
Plan audit: /mnt/project-files/audit/PLAN-AUDIT-2026-12-17.md. Approved with 4 changes. Done in code (not yet run on the PC):
1. $0: `daily_reader.ps1` ignores `-Ai` (logs it, runs the free steps only); `driver_lab.daily.cap_usd` is null so `daily-ai` refuses; test. A task that still passes -Ai spends nothing.
2. /signals: CALL/PUT pills replaced by "Big move likely, 50/50"; tickets deduped by (ticker, day, specialist, strategy, origin). Stored tickets untouched. test/signalsNoFakeDirection.test.js.
3. Unknown stays unknown: `league_blind.mask_missing` turns a value into NaN where its own flag says missing (iv_pct, iv_runup, surprise, pcr, talk, analyst, size, cone, regime sentinel); the histogram booster (`impl: hist`) keeps NaN end to end (`paper_models.nan_aware`). Exact booster, ridge and the live seed keep the old fill with 0, so no live number moves. The shared day table is unchanged.
4. `league_run.py --task proof` (read only): universe diff of table / board / signals lists, per-ticker freshness with one as-of date, a 5-day headline/analyst/IV sample with real-value coverage, deduped event timeline in Calgary time with after-bell news landing next session, honest move odds (Big Up / Steady / Big Down + n, no direction call), relation rows with fact kept apart from hypothesis and a competitor-vs-supplier conflict list. Writes league/blind/proof_report.md.
5. `league_run.py --task alpaca-history`: 4 tickers x 2025, own folder, 100 calls/min, one probe for 2015 history, calls/minutes/MB sizing. Needs ALPACA_KEY_ID / ALPACA_SECRET on the PC. Licence UNVERIFIED; nothing shown or trained on.
6. Frozen AI-only universe v1: `calendars/universe_ai.csv` (39 names, 9 layers; supersedes D2's 93). PLTR left out (software, not hardware/infra; revisit as an AI-software layer). CLS added at emci's request, supplier link UNVERIFIED. CBRS is `pending` (one source, Wikipedia: Nasdaq, first trade 2026-05-14) and is NOT in the frozen list until the SEC exchange-file audit lists it. Live listing checks 2026-12-17: ANT 2026-11-19 (8-K says Nov 20) thin; ALAB 2024-03-20; ARM 2023-09-14; CRWV 2025-03-28; SNDK 2025-02-24 (press release, planned start). NBIS: the quote page shows 2011 (the old Yandex listing), so NBIS history before the Oct 2024 relisting is another company: marked thin, date from memory UNVERIFIED. GEV and CEG spin-off dates are from memory, marked UNVERIFIED. The blind run restricts to the list and reports thin names (< 60 sessions before the test window).
7. Alberta is on UTC-6 all year since 2026-11-01. `crowd_data/calgary.py` is the one place for shown times; `tz_is_current()` is printed by the proof report (an old time database would show every time an hour off).
Test status: node 156 pass. Python: all new tests pass; the full sandbox suite shows 18 failures that are identical on main dbc7bd8 (test_checks_report, corpus, dolthub, generic_source, options_sources, schema, thetadata, training look-ahead: environment, Python 3.13 vs CI 3.11). CI on the PR decides.
STILL OPEN (Phase 1): freshness cause for 52/93 (needs the proof run), event dedupe wired into the live timeline (only the proof path has it), stack range fix, reader states, poison test + frozen blind feature list, Ckpt hash, prereg commit, arms A-E, hist-vs-exact parity, stale MAP text.

## Phase 2 queue (emci 2026-12-17 20:41Z; do NOT start before the PC proof, the Alpaca pilot and the Phase 1 blind run are done)
**B4 Pre-event Speaker / Witness Card and backtest ($0 only).**
1. Committed `calendars/speakers.csv`, about 15-25 recurring AI/policy speakers (Jensen Huang, Lisa Su, Hock Tan, Trump, Lutnick, Bessent, Warren, Powell, hyperscaler CEOs). Pre-event fields only: power_level (1 commentator, 2 influencer / committee chair / regulator, 3 decision-maker: President, Cabinet, Fed Chair, CEO); prior_stance (pro / neutral / anti / mixed, dated source set strictly BEFORE the event); style (bold / scripted, a pre-event trait). Live "confidence on tape" is a separate post-event flash tag and is NEVER a pre-event backtest feature.
2. Past appearance dates for those speakers from the Phase 2 Alpaca backfill (2015+) and critical_dates.csv. Measure 1d and 5d moves minus beta x SMH, strictly as-of.
3. Pre-register in BLIND-PREREG.md before testing: Test A (Size): does speaker_power beat event-only on paired Brier skill. Test B (Direction): pool (pro + power 3) vs (anti + power 3) across AI names; direction stays 50/50 unless n >= 30 and out-of-sample skill beats 50/50.
4. Phase 3 UI: Speaker Card on anchor days (Power, Prior Stance, Style, Past Reaction with exact n, "too few cases" if n < 15), as context even if direction stays 50/50.

## PC log, 2026-12-17 (emci ran, outputs pasted in the thread)
- Follow-up folder on head 4c5e8ac. Table rebuilt with the venv Python (crowd-work\.venv-crowd): 91,090 ticker-days. Data root C:\Users\lil_e\Desktop\stock\data.
- Coverage gate PASS. Table coverage, 2022-2026: headline 0/0/0/4%/100% (store has no 2022-24 news: NO SOURCE); analyst 0/0/0(a few rows)/1%/23%; put/call 0% every year, no source, DROPPED; IV 22/22/26/40/42%; surprise 51-54%; cone 0/6/7/7/3%.
- Consequence: 2025 has almost no headlines, so the news arm (D vs A) cannot be judged on 2025 until the Alpaca backfill lands.

## Delta log, 2026-12-18 (PR 87, head after this commit)
CHANGED
- Table: 96 names / 94,075 rows (was 93 / 91,090). ARM, ASML, TSM now have rows: the old page-universe filter at the end of the table build cut every name outside `universe.core` (fix `universe.shown` + test). 38 of 39 frozen names are in the table; ANT is thin (19 days).
- Headlines: TSM, ASML, ARM had one capped Finnhub reply (about 250 rows); `talk-fetch --walk` (7-day windows, split on a capped reply) now gives them a full year (3,173 / 2,786 / 2,161 rows). TSM 2026 headline coverage 3% -> 100%. Test: walk keeps every row where a single reply would keep 100.
- Size arms (frozen hash 709f5bb3ddc81c55, prereg Amendment 3): 2025 confirmatory A beats B (+0.0224, lower +0.0070) and C (+0.0083, lower +0.0007); E beats B; A vs D no (headlines start Dec 2025), A vs E no. 2026 (seen): no comparison passes. Within-date AUC 0.66 (2025), 0.65 (2026).
- Doors (report only, run 12-18): no class GREEN (earnings +0.002, leader 8-K +0.003, YELLOW; ALL RED). Same as PR 86; the door changes in step 7 (dedupe by ticker+landing, logistic recalibration, scaled bands) are NOT built yet.
- Stale MAP text (10a "needs key", 12a "no market cap stored") replaced with the real state.
SUPERSEDES: D2 (93 names) by the frozen 39 (36 scored after the thin rule). The Alpaca 2015+ backfill idea: Alpaca history only reaches about 2026-04-29 with these keys; GDELT skipped by emci.
STILL OPEN
- Booster parity (D1): exact vs hist on 20 sections, running on the PC since 09:24 Calgary 12-18; live booster does NOT switch until it passes.
- Doors step 7 changes; event dedupe in the live timeline; stack range (A6); reader states (A7).
- PC fixes pending emci: table overwrite by the old crowd-work tasks (7:15 and 17:30), 41-name price lag (old daily code, morning read 20-minute limit), event desk push 400 "cards over 2000". emci ruling 12-18: do not patch on the old 96-name code; cutting to 39 names on merge should clear them.
GAPS
- SMH-adjusted label is not in the table. TSM, ASML, ARM have no IV (DoltHub options end 2020-12; ARM none); forward Yahoo snapshots accrue. Alpaca/Finnhub licence for research use unverified. NBIS, GEV, CEG listing dates from memory (UNVERIFIED).
NEXT STEP: read the parity report; if it passes, report the numbers and ask before switching the live booster; if it fails, label blind results "hist proxy".

## Delta log addendum, 2026-12-18 (head 9e88e1f, PR 87 ready)
CHANGED
- Parity on arm A's 72 columns: PASS thin (corr 0.9804, Brier +0.00057); run 1 on 85 columns gave 0.9803 / +0.00060. emci: keep exact live.
- Scored model = arm E (66 columns, no cellx). 2025: E beats B +0.0225 (lower +0.0069), C +0.0084 (lower +0.0007). 2026 seen: no pass.
- Full blind run on E (36 names, 17,532 ticker-days): size boost +0.087 vs base rate GREEN, dumb_vol +0.077, boost does NOT clear the "adds over dumb volatility" bar. By year boost 2025 +0.066 / 2026 +0.106, dumb_vol +0.051 / +0.100. Direction RED. (PR 86 on 93 names: boost +0.093 vs dumb_vol +0.062 and it did clear; the universe cut changed that.)
- PR body rewritten, marked ready for review, post-merge pull steps listed (crowd-work at ac97b92 on branch claude/project-thread-rzqut7; main-work detached at 165a89c; config.local.yaml is ignored; .bak files are not).
STILL OPEN: live app still runs 96 names (the merge does not cut it to 39, so the 20-minute morning limit and the "cards over 2000" push error are NOT fixed by it); doors step-7 changes; live timeline dedupe; stack range; reader states.
NEXT STEP: emci merges PR 87, the pull steps run, then the consolidated Phase 2 brief on a fresh branch.

## Phase 2 (PR 89) delta log, 2026-12-18
- Merged earlier in PR 88: live 39-name cut (price list ~45 symbols incl. SPY/QQQ/SMH and pillars), Event Desk push trim to 2000 newest, yahoo_chain IV bridge (TSM/ASML/ARM accrue forward only).
- Prereg Amendment 4 written before any run; lists frozen d74d681d59a67bf5. Results in PHASE2-RESULTS.md: lean model not adopted (L vs E -0.0156, vs C -0.0072); market weather +0.0026 lower -0.0033 (no); witness trials 1 and 2 (events 18 then 34, no stances): no gain (-0.0004, lower -0.0009). All three stay context-only, per emci ruling 2026-12-18.
- Built: market_weather, institution_calendar, witness, relationships modules + tests; speakers.csv (16, locked), speaker_events.csv (34), relationships.csv (4 sourced rows, one secondary), weather-fetch (FRED VIXCLS), phase2-list, phase2.
- Hygiene done: blind run fits only the size head (identical output, tested); STALE badge on /signals (>1 weekday old, Calgary); stack range reports the chance of its worst/best corners; live timeline dedupes events by (ticker, story, landing) and never merges a pillar's event into the name's own.
- Hygiene NOT done (Later): reader state split on event cards (rule-based good vs reader-checked bad + mild vs don't-know-yet); next-session landing for after-the-bell items already exists in landing_day/land and was verified by tests, no change needed; price adjusted-close label only added as spec text (UI build is Phase 3).
- Known gaps: SMH price file ended 2026-12-09 (live cut refreshes it); `wit_track_*` and `wit_stance` blank (attach_track not wired, no sourced stances; emci skipped manual stance grading); Russell reconstitution dates unsourced (calendars/institution_calendar.csv empty); Celestica-Google link is a secondary source; Apple 44pt tap target unchecked.
- Emci next: review PR 89, then Phase 3 UI build on one PR per the spec (weather strip at the top, big move / quiet day + direction 50/50, sourced links only, speaker card quiet when empty).
