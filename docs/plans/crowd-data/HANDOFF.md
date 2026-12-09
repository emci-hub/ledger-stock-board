# HANDOFF — crowd-data

## Chunk status
| Chunk | Status |
|---|---|
| Step 0 plan | done (approved 2026-12-09) |
| 1a Scaffold, config, schema, tiers | done — fast check 17 passed (3.11) |
| 1b Options (lambdaclass) | done — fast check 23 passed (3.11); philippdubach dropped (host gone) |
| 1c Stocks S4 | done — fast check 31 passed (3.11); fixed after first real run (API timeout) |
| 1d DoltHub options + earnings | done — fast check 37 passed (3.11) |
| 1e Checks, report, run_all | done — fast check 41 passed (3.11) |
| 1f Training scaffold | done with placeholder strategies — fast check 53 passed (3.11); real strategies a–g still needed |
| 1g Vendor overlap check + 8c data check | done — fast check 56 passed (3.11) |
| 1g fix: stocks fetch progress + weekly checkpoint | done — fast check 57 passed (3.11); emci's 2018 download looked frozen with no output |
| 1g fix: options progress + checkpoint, status.py | done — fast check 60 passed (3.11) |
| 1i Fast stock prices: Twelve Data main, DoltHub clone backup | done — fast check 79 passed (3.11); DoltHub API ran ~2.5 min per week of data |
| 1h Claude-proposed strategies a–g | done — fast check 73 passed (3.11); emci said go with recommendations (2026-12-09) |

## Done
- PLAN.md written.
- emci approved (2026-12-09): philippdubach main options source, lambdaclass backup; yfinance check-only for gaps, never stored; at future forks Claude researches and goes with its recommendation.
- 1a: `crowd-data/` scaffold. `config.yaml` (tickers from Watch List v3, tier cut-offs, holdout, source priority), `config.local.example.yaml`, `crowd_data/config.py` (refuses a data folder inside the repo), `schema.py` (clean options schema, mid only on valid quotes, nulls never filled), `tickers.py` (ticker table, non-US names skipped and logged), `tiers.py` (FULL/PARTIAL/NEW/NO_DATA + change log), `check.py`, 17 tests. `.gitignore` blocks data, local config and all Parquet.
- Tier detail chosen in 1a: FULL also needs 3 years of options inside the training window (config `full_min_option_years`); more than 5% missing trading days caps a ticker at PARTIAL; tickers with no stock data at all get NO_DATA and are logged, not tiered.
- Correction: ANT listed on Nasdaq in Nov 2026, so it is a US-listed L0 name tagged NEW, not Context ring.

- 1b: `crowd_data/download.py` (polite, atomic, resumable downloads; raw files untouched; `raw/manifest.json` with url, bytes, sha256, time), `crowd_data/clean_options.py` (batch cleaner, one Parquet per year, source priority reader), `crowd_data/sources/philippdubach.py`, `crowd_data/sources/lambdaclass.py`, `fetch.py` CLI, 7 new tests on synthetic fixtures (built in a temp folder, never committed).
- 1b decisions: store layout is `store/options/<source>/<TICKER>/<year>.parquet` (a source folder level added so SPY from two sources never overwrites); the read side picks by `options_schema_source_priority`. Underlying is joined on the **raw** close because strikes are unadjusted. S1's underlying file is also saved to `store/underlying/philippdubach/` for the 1c cross-check. Options before `options_store_start` (2017) stay in raw only. VIX skipped (index). Source code lives under `crowd-data/crowd_data/sources/` (the plan said `crowd-data/sources/`; moved so it imports as a package).
- Not verifiable from Claude's sandbox: the real hosts are blocked there, so column names come from the publisher's README. If a real file has other column names, the cleaner stops with the actual list (no guessing), and that is a one-line alias fix.

- Requirements are minimum versions now (pandas kept below 3), so installing never downgrades other tools. Checked on pandas 2.3.3 / pyarrow 26 / requests 2.34: 24 passed.

- 1b fix after emci's first real run: `static.philippdubach.com` returned 404. The original host and repo went offline in 2026 (lambdaclass DATA_NOTICE.md). The philippdubach adapter and its tests are deleted; lambdaclass is now primary for SPY/QQQ/IWM; DoltHub becomes the only free single-stock options source; the control-group rule now picks by stock dollar volume.

- 1b verified on emci's PC 2026-12-09: SPY 18.1M, QQQ 12.9M, IWM 9.2M option rows, 2017–2025, 0 failed.
- 1c: `crowd_data/dolthub.py` (SQL API client: date-paged so no page hits the row cap, 1 s between requests, retries with back-off on 429/5xx, stops loudly on any non-Success status), `crowd_data/adjust.py` (backward split + dividend adjustment, raw columns kept), `crowd_data/sources/dolthub_stocks.py`, `crowd_data/crosscheck.py`, `fetch.py stocks`, 7 tests. Table and column names confirmed live on DoltHub 2026-12-09 (`ohlcv`, `split`, `dividend`, `symbol`). NVDA test uses the real rows: 2024-06-07 raw 1208.88 adjusts to 120.888, lining up with 2024-06-10 raw 121.79; the 2021 4:1 split compounds to 1/40.
- 1c decisions: a dividend on the same day as a split is skipped with a note (units are ambiguous); implausible dividends (factor outside 0–1) are skipped with a note. yfinance added to requirements as a check-only reference (never stored).

- 1c fix after emci's first real run: the API timed out ("context deadline exceeded") on a ticker-only query. `ohlcv` is keyed (date, act_symbol) (confirmed with SHOW CREATE TABLE), so a ticker filter scans the whole table. Reads are now a 7-day date window plus a list of up to 100 tickers (about 500 rows max); a window that is too big or times out is halved automatically; connection errors retry with back-off. All tickers download together, and finished past years are saved raw per year and skipped on a re-run.

- 1d: `crowd_data/sources/dolthub_options.py` (local `dolt` clone reader, recommended; or SQL API reader at one day per request; both date-first; raw kept per year, finished years skipped; `vol` renamed `iv`; open interest and volume stay null; underlying joined from the stocks store on raw close), `crowd_data/sources/dolthub_earnings.py` (earnings_calendar + eps_history joined by latest fiscal period within 120 days; surprise and surprise %), `write_clean` shared cleaner, symbol-list halving on RowLimit for small tables, `fetch.py earnings|options --clone-dir`, 6 tests. Table layouts confirmed live 2026-12-09: option_chain keyed (date, act_symbol, expiration, strike, call_put); earnings_calendar (act_symbol, date, when); eps_history (act_symbol, period_end_date, reported, estimate).
- 1d decision: options default to a local `dolt clone --depth 1` because the SQL API would need tens of thousands of requests (hundreds of rows per ticker per day). The API path stays as a resumable fallback. Source name in the store is `dolthub_options`.

- 1e: `crowd_data/checks.py` (NYSE calendar via exchange_calendars; missing days; per source rows, days, days inside the training window with the holdout excluded, expiries per day, bid=0 %, crossed %, stale % = same bid/ask 5+ days running), `crowd_data/report.py` (data_report.md: tiers, stocks, options, cross-check, tier changes, skipped, flags, missing-by-design), `run_all.py` (download → check → tier → report; a failed download does not stop the report), tier table `store/tickers.parquet` and append-only `store/tier_log.parquet`, 4 tests.

- 1f: `crowd_data/strategies.py` (pluggable registry; two placeholder strategies, volume breakout and trend continuation, from PROJECT_CONTEXT's detector line), `features.py` (stock features known at the close; IV and open interest of the nearest-the-money contract, OI only for SPY/QQQ/IWM), `labels.py` (entry next trading day at ask + fee, marks at bid − fee, +100% target / −50% stop / half-DTE time-out, max multiple "if held" for the 2x/3x/5x line), `split.py` (train = labels exiting before 2024-01-01; test from 2024-01-01; holdout dropped), `train_baseline.py` (logistic + scikit-learn gradient boosting as a meta-label filter; FULL trains, PARTIAL is out-of-sample, NEW excluded; win rate, avg win/loss, expectancy after costs, train vs test; trial log), `train.py`, 12 tests including look-ahead tests for every registered strategy and the features.
- 1f decisions: scikit-learn's gradient boosting instead of LightGBM (one fewer install, same family). The 7–14 day bucket will be thin because DoltHub only carries expiries about 2–7 weeks out.
- Easy-add: tickers are one line in `config.yaml`; a new options source is one `extra_sources` entry (generic adapter, CSV or Parquet, local or URL, column map); a strategy is one decorated function. See crowd-data/README.md "Adding data later".

- 1g: `crowd_data/vendor_check.py` compares lambdaclass vs DoltHub on SPY/QQQ/IWM (same day, expiry, strike, type): overlap count, how often bid/ask/IV agree within config tolerances, verdict per ticker. `run_all.py` writes `reports\vendor_check.md` and saves `store\checks.json`. `crowd_data/data_check.py` is the built-in "do we need the $600" check (PROJECT_CONTEXT 8c): coverage, signals per bucket, learning curve still rising, holdout second source, quality gaps; no edge after costs on free data overrides to DON'T BUY. `train.py` writes `reports\data_check.md`. All thresholds in config (`vendor_check`, `data_check`).

- Stocks fetch now prints one line per finished week (rows, requests, clock time), prints each retry, and saves a checkpoint after every week (`raw\dolthub_stocks\ohlcv_<year>.partial.*`). Ctrl+C and the same command resumes at the last finished week. Every request already had a 120 s timeout with 3 retries.

- Options download (clone or API) now reads each year in `dolthub.options_progress_days` slices (14), printing a line and saving a checkpoint after each, so Ctrl+C resumes there too. `python crowd-data\status.py` lists finished years, years in progress (with checkpoint date), store counts and the last write time. Read-only, safe while a download runs.

- 1h: the two stubs are replaced by seven **Claude-proposed** (`cp_`) crowd setups, each from published research: a volume breakout, b near 52-week high, c capitulation in an uptrend, d post-earnings drift, e pre-earnings run-up, f call-minus-put IV spread, g put/call volume extreme (contrarian; only where option volume exists, so SPY/QQQ/IWM on free data). Sources are in `crowd_data/strategies.py`. Strategies now get `ctx` (options + earnings for the ticker); the look-ahead test changes future stock, options and earnings for every strategy. DoltHub `when` values checked live: "After market close", "Before market open", or null (counted as same day). emci's originals can be swapped in at any time.

- 1i: `fetch.py stocks` now uses Twelve Data (`sources/twelvedata_stocks.py`): one request per ticker from 2017, `adjust=none` (raw), rolling 8-a-minute window plus a 300/day research budget kept in `raw\twelvedata\usage.json`. Splits and dividends still from DoltHub. DoltHub stays as backup: `stocks-dolthub` (API) or `stocks --clone-dir` (local `dolt clone`, one query per year). Ready-made bulk packages were checked and not used: Stooq's bulk zip is adjusted prices behind a manual download (option strikes need raw), and Kaggle / Hugging Face dumps have unclear licences and are usually yfinance copies (not allowed in Crowd Signal).

- 1i (same day): both stock sources can run at once. Twelve Data is primary (`stocks_primary`); DoltHub always writes `store\stocks_backup\dolthub_stocks\` and only fills the main store where Twelve Data has no file. Files are written temp-then-swap. Each run keeps its own raw split/dividend copy. The DoltHub run's cross-check compares Twelve Data against DoltHub (a vendor is never checked against itself).

- 1j: DoltHub's SQL API refused emci's PC (403). Every DoltHub read now has a local-clone path (`--clone-dir` for stocks, earnings, options; `--splits-clone-dir` for the Twelve Data run's splits). New backup earnings source `earnings-av` (Alpha Vantage EARNINGS, 10/day research slice, resumes daily, same store shape; report time mapped to before/after market, missing = null). 86 tests.

## emci checks (chunk 1i)
`python crowd-data\fetch.py stocks --tickers NVDA` then check the first date printed is 2017 (if Twelve Data's free plan gives less history, use the clone backup).

## emci checks (chunk 1h)
After the downloads: `python crowd-data\train.py`. `reports\baseline_results.md` lists results per cp_ strategy and bucket. Expect most to show no edge after costs; that is an honest result, not a bug.

## emci checks (chunk 1g)
After the downloads: `python crowd-data\run_all.py --skip-download`, open `reports\vendor_check.md` (expect agreement verdicts for SPY/QQQ/IWM, or "no overlap" until the DoltHub clone is in). Then `python crowd-data\train.py`, open `reports\data_check.md` (BUY / DON'T BUY / NOT YET with reasons).

## emci checks (chunk 1f)
After `run_all.py --skip-download`: `python crowd-data\train.py`, then open `reports\baseline_results.md`. Numbers come from placeholder strategies: they test the plumbing, not the idea.

## emci checks (chunk 1e)
Once the downloads are done (venv active, in `crowd-work`, after `git fetch origin` + `git checkout origin/claude/crowd-data-plan`):
```
python -m pip install -r crowd-data\requirements.txt
python crowd-data\run_all.py --skip-download
```
Open `reports\data_report.md` in your data folder.

## emci checks (chunk 1d)
After `fetch.py stocks` finishes, in `crowd-work` (venv active):
```
git fetch origin
git checkout origin/claude/crowd-data-plan
python crowd-data\fetch.py earnings
winget install --id DoltHub.Dolt --exact
```
Then open a new PowerShell, check free disk space, and follow "Single-stock options" in crowd-data/README.md.

## emci checks (chunk 1c)
In `crowd-work`, PowerShell, one per line (first time only: the venv + setx lines from crowd-data/README.md):
```
git fetch origin
git checkout origin/claude/crowd-data-plan
.venv-crowd\Scripts\Activate.ps1
python crowd-data\fetch.py stocks --tickers NVDA
```
Expect `ohlcv 2017: ...` lines per year, then `NVDA: ... days 2017-... to 2026-...` and a cross-check line with 0 flags. It walks 2017 to today one week at a time (about 500 requests, 10–15 minutes) whatever the ticker count, so run the full list right away: `python crowd-data\fetch.py stocks`. A re-run skips finished years.

## emci checks (chunk 1b)
In `crowd-work`, PowerShell:
```
git pull
$env:CROWD_DATA_ROOT = "C:\Users\<you>\Desktop\stock\data"
python crowd-data\fetch.py lambdaclass
```
About 1.3 GB. Expect `SPY: ... option rows`, then QQQ and IWM lines.

## emci checks (chunk 1a)
On the PC, in the repo folder (PowerShell, one per line):
```
git fetch origin
git checkout claude/crowd-data-plan
py -3.11 -m venv .venv-crowd
.venv-crowd\Scripts\Activate.ps1
pip install -r crowd-data\requirements.txt
copy crowd-data\config.local.example.yaml crowd-data\config.local.yaml
notepad crowd-data\config.local.yaml
python crowd-data\check.py
```
Set `data_root` to a folder outside the repo, then expect `17 passed`.

## Next
- Optional: emci's original a–g, if they exist, go in beside or instead of the cp_ set.
- emci runs: full stocks fetch, earnings, dolt clone + options, then run_all --skip-download and train.py. Read the three reports for the Phase 1 gate.

## Split fix (1k, 2026-12-09)
- Cross-check flagged 55/381: DoltHub's split table double-listed AMZN/GOOGL/APH splits, stored TSLA's 5-for-1 wrong, and missed POET's 1-for-10.
- `fetch.py stocks` now asks Twelve Data for raw + split-adjusted + fully adjusted series (3 credits per ticker, cached) and reads the factors off them. No split table.
- DoltHub backup uses its table only for splits that the raw prices confirm (`adjust.split_gap_tolerance_pct`).
- `adjust.history_start_overrides`: DELL starts 2018-12-28.
- Library files written before the fix are redone automatically (missing `adjust_basis`).
- Recency weighting dial `model.recency_weighting` (default off) adds `<model>+recency` rows beside the unweighted ones.
- Known gap: spin-offs (WDC/SanDisk 2025, HPE 2017) are not split-adjusted by any free source here. Cross-check keeps flagging them.

## CI, spin-offs, daily script (1l, 2026-12-09)
- `.github/workflows/crowd-data.yml` runs `python crowd-data/check.py` on 3.11 for PRs that touch crowd-data/.
- Spin-offs: config `adjust.spinoffs` (WDC→SNDK 1/3, DELL→VMW 0.440626). Applied after every stocks run as `spinoff_factor`, recomputed each time so a rerun never doubles it. Skipped and noted when the child's prices are missing or the vendor already adjusted for it. HPE's 2017 spins are before the 2019 window and its 1-year warm-up, so they're left alone.
- `crowd-data/daily_run.ps1`: fetch → signals → push (dry run unless -Push). Not scheduled. It wasn't run here (no PowerShell in the sandbox), so emci's first manual run is the test.

## Daily updates + FMP fallback (1m, 2026-12-09)
- Library tickers fetch only the newest days (1 credit). A full download happens every `twelvedata.full_refresh_days`, or when a new day moves more than `split_check_move_pct`.
- When the TD research budget runs out, `fmp_stocks` (FMP_API_KEY, 100/day slice) does the same three series. Finnhub candles aren't on its free plan and Alpha Vantage full daily history is premium, so neither is a fallback.
- Unverified: FMP free-plan symbol coverage and history depth. emci tests with `fetch.py stocks-fmp --tickers NVDA` (writes a backup copy only).

## Dividend fix (1n, 2026-12-09)
- emci's cross-check (yfinance on): 32/386 flags. KLAC (10:1 split, 2026-06) was 3.5x low in 2017, and APH (2:1, 2026-09) was 20% low. Cause: Twelve Data hadn't rescaled dividends paid before those recent splits. `_fix_unscaled_dividends` compares dividends on each side of a split and scales back the ones that are k times too big. The basis is now vendor_factors_v3.
- WULF history starts 2021-12-14 (it was IKONICS before).
- Left as is: 1–3% gaps on ADRs (ASX, UMC, TSM, SAP), ETN, AVGO and HIMX. These are vendor differences in dividend adjustment (ADR fees, withholding, specials). HPE 2017-03 is before both 2017 spin-offs and is warm-up only.

## Dividend guard (1o, 2026-12-09)
- After #48, KLAC was fixed but WDC went 2.8% high: the v3 rule took WDC's real dividend cut (2020 $0.50, then 2025 $0.10) across the small x1.323 spin-off for a vendor slip. The rule now only applies to events of x1.5 or more, with dividends within 400 days on both sides and within 40% of k (`adjust.dividend_check`). Basis is vendor_factors_v4.
- Residual flags are dividend drift of about 1%/yr (APH before 2021, ETN, HIMX, ADRs) plus HPE 2017 before its spin-offs. That's benign for 7–45 day option labels: a smooth drift moves a month's return by under 0.1%. Splits and spin-offs, which are jumps, all line up now.
- Earnings: ETFs and brand-new listings (no dates in DoltHub) are now "skipped", not "failed".

## SPAC history (1p, 2026-12-09)
- config adjust.history_start_overrides adds VRT 2020-02-10, CIFR 2021-08-30, BBAI 2021-12-08 (first day under the new company; dates from the companies' own releases/8-Ks). The shell years (flat ~$10) are dropped.
- A store file that starts before its ticker's override is redone from the saved raw files on the next `fetch.py stocks` (no credits while raw is fresh), so adding an override later needs no --force.
- emci checks: after the next stocks run, VRT/CIFR/BBAI store files start on those dates.

## Quiet daily run (1q, 2026-12-09)
- daily_run.ps1 is silent when all is well. On a failure it writes a Desktop note (`CROWD SIGNAL - daily run FAILED.txt`, which the next good run deletes) and pushes a run with no tickets plus `health.run_failed` (`push_signals.py --failed STEP --reason ...`); /signals shows a red banner for it. It reads user-level variables itself, so a hidden S4U task works. `setup_schedule.ps1` (admin, once) does the whole setup: user variables (hidden prompt for a missing key), venv check, S4U task, `-Test`, `-Uninstall`, `-Push`.
- emci scheduled it with a yes on 2026-12-09: weekdays 6 PM, dry run (no -Push) until training looks good, no -OptionsCloneDir until `dolt pull` on a --depth 1 clone is confirmed.

## Stricter data check (1r, 2026-12-09)
- First real train.py (ETFs only): BUY. That was premature. Triggers 2–5 fired because single-stock options weren't loaded yet. Trigger 1 fired on noise (test AUC 0.47 → 0.50, a coin flip). The edge counted any positive test row, including rows with 4–16 trades.
- Dial `data_check.strict` (default off): an edge row needs `min_test_trades` (50) and, if `require_train_profit`, a profit for the same strategy/bucket/model in the train years. "Still learning" only counts once test AUC ≥ `learning_curve_min_auc` (0.52). data_check.md now lists each edge row with its n (always on, display only).
- emci flips `strict.enabled: true` after merge if they agree.

## Options load fixes (1s, 2026-12-09)
- First DoltHub options load from the clone: 36 ok, but 20 tickers failed on "expiry before quote date" (AMKR APH ASML CDNS CEG CIEN COHR DLR EQIX ETN FIX FN HPE KLAC LITE MPWR PWR SAP SNPS TSM UMC). The whole ticker was rejected for a few impossible rows.
- Now those rows are dropped and counted (logged per ticker, `bad_rows_dropped` in the result). A ticker fails only if they are over `options_bad_row_max_pct` (1%) of its rows; then the old store files stay as they were.
- "no options in DoltHub" is now skipped, not failed (same as earnings). fetch.py prints a ready `--tickers ...` rerun line for real failures.
- Rerun of only those tickers re-cleans from the saved raw years. Only the current year is read from the clone again.

## Model suite, scoreboard, teacher loop (1t, 2026-12-09)
- Plan and evidence: MODEL_SUITE.md. Dial `model.suite` (default off): pooled per-specialist engines (counted, counted_shrunk, L2 logistic, regularised boosting, sigmoid-calibrated), yearly purged walk-forward, chosen by Brier with a 1% skill bar. Output: reports/model_suite.md.
- reports/scoreboard.json is always written; `push_signals.py --scoreboard` sends it through /api/signals/sync (schema crowd-signal-scoreboard/1, same token, new append-only table crowd_signal_scoreboards). /signals shows a 🤖 Model scoreboard. No site-gate change.
- Crash fix: on the 57-ticker data, gradient boosting crashed on an all-missing feature column (open interest exists only for SPY/QQQ/IWM). Boosting now drops columns that are empty in its training rows (`DropEmptyColumns`) in the baseline, model suite and data-check learning curve.
- reports/coach_report.md = facts for the teacher loop (TEACHER_LOOP.md): one change per round, behind a dial.

## Coach round 1 + go live (1u, 2026-12-09)
- Write-up: coach/round1.md. Verdict NOT YET (best row borderline after the luck check). Paper only.
- New dials (default off): `model.take_rule: expected_value`, `data_check.strict.multiple_testing_alpha`, `checks.quality_near_money_pct`.
- /signals bug: the scoreboard was hidden while samples showed. The summary now always returns the latest scoreboard.
- `signal_run.py --date latest` and `push_signals.py --date latest` use the newest quote day in the store. daily_run.ps1 uses them, and with -Push also pushes reports/scoreboard.json.
- setup_schedule.ps1 `-OptionsCloneDir` passes the dolt clone to the daily run (checks for a .dolt folder). Untested on Windows from here. `dolt pull` on a `--depth 1` clone is unverified: test by hand first.

## Risk tiers (1v, 2026-12-09)
- RISK_TIERS.md. Dial `signals.tiers.enabled` (default off). Tickets get `risk_tier` (Low/Medium/High from config levels); every tiered ticket is a paper bet. train.py writes reports/tier_backtest.md and scoreboard tiers with a luck bar. /signals shows tiers per specialist + ticket icon (not visually checked).
## Daily options refresh (1w, 2026-12-09)
- `dolt pull` on a `--depth 1` clone fails on emci's PC ("Ghost commit encountered unexpectedly"). DoltHub's documented way to stay current is a full clone + `dolt pull` (dolthub.com/blog/2024-09-27-dolt-post-no-preference). daily_run.ps1 now tries `dolt pull`; if it fails, it re-clones shallow beside the old clone (`<dir>.new`), swaps it in and deletes the old one. `-OptionsRepo` overrides the repo. Untested on Windows from here. Full clone size unknown (DoltHub doesn't publish it).

## Local dials (1x, 2026-12-09)
- **Approved protected change (emci, 2026-12-09, "why cant you put all those enabled already?")**: config.yaml now ships ON: data_check.strict.enabled, multiple_testing_alpha 0.05, checks.quality_near_money_pct 10, model.suite.enabled, model.take_rule expected_value, signals.tiers.enabled. Tests now pin the dials they need instead of relying on defaults.
- Personal overrides go in git-ignored `config.local.yaml` (deep-merged by config.py); `config.local.example.yaml` lists these dials. A test checks every example key exists in config.yaml.
- Fix: the near-money dial no longer crashes on option files without `underlying_close` (counts all strikes there).

## Coach round 2 (1y, 2026-12-09)
- coach/round2.md. Verdict NOT YET. Round 3 change: `strategies.retired: [cp_volume_breakout]` (config.py drops retired names from enabled).
- Tier fix: `signals.tiers.split: quantile` (thirds of past setups' double chance, `quantile_names` lowest first), no profit floor by default; run docs carry `risk_tier_cuts`. Tier luck bar counts baseline rows + tier rows. Tests pin their own strategy list (fixtures.all_strategies_cfg).

## YOLO tier (1z, 2026-12-09)
- `signals.tiers.yolo` (on): every CALL/PUT is also a YOLO bet (control group). Backtest + scoreboard payload carry it (tier UI = UI thread) beside Low/Medium/High, with risk numbers (worst losing streak, deepest drop, lost 90%+). See RISK_TIERS.md.

## Later (ideas, not in scope)
- Live tickets use the suite's winning engine (save the fitted model per run; ticket names its engine). Only after the suite picks a model on unseen years.
- Finnhub option-chain daily snapshot to build forward options history (if its free plan allows).
- Twelve Data bars as a second stock-price source (shares the site's quota; needs its own budget slice).
- Alpha Vantage HISTORICAL_OPTIONS as the top paid candidate if the data check says BUY.
- Ledger's CLAUDE.md still lists the old revamp as the current job; updating it belongs to the Stock Desk plan PR, not this one.
