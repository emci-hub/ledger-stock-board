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
