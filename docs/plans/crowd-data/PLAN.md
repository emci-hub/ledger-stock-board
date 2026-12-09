# PLAN — crowd-data (Crowd Signal, Phase 1: free data pipeline)

Status: **Step 0 (plan only). Nothing is built until emci says go.**
Branch: `claude/crowd-data-plan` · One draft PR for all chunks.

## Goal
A local Python pipeline in `/crowd-data` that downloads FREE historical data, checks it, tags every ticker with a history tier, and saves clean Parquet files ready for backtesting and training the Crowd Signal model. Research only. It never places trades, never touches the live site, and never changes Ledger's board logic.

## Ground rules (apply to every chunk)
- **Data never goes in git and never goes on stocks.emgens.com.** The repo is public and the sources are personal/research use only. Data root is a config value, set on emci's PC (for example `C:\Users\<you>\Desktop\stock\data\`; the real path lives in a git-ignored local config, never committed) (outside the repo). `.gitignore` also blocks `*.parquet`, `crowd-data/data/`, `crowd-data/raw/`.
- **No keys or secrets.** No source below needs one.
- **No scraping.** Only published downloads and documented APIs, with rate limits.
- **Missing = null.** Never guessed, filled or interpolated.
- **No hard-coded numbers.** Paths, tickers, tier cut-offs, holdout dates, label rules and thresholds live in `crowd-data/config.yaml`.
- **Locked holdout: 2025-12-01 to 2026-11-30.** Downloaded and checked like everything else, but masked out of every train/test split. Only Phase 4 may read it, once.
- Python **3.11**. Dependencies pinned in `crowd-data/requirements.txt` (pandas, pyarrow, duckdb, requests, pyyaml, exchange-calendars or pandas-market-calendars, scikit-learn, lightgbm, pytest).
- **Where it runs.** Claude's cloud sandbox cannot reach DoltHub or the Parquet hosts, so chunks build and unit-test against small fixture files. The real download runs on emci's PC with one command.
- Ledger's `node` app, `server.js`, `db/`, `lib/`, `services/`, `public/` and `CLAUDE.md` are **not touched** by any chunk.

## Sources (free only)
| # | Source | What | Gaps / notes |
|---|---|---|---|
| S1 | **philippdubach/options-data** (`https://static.philippdubach.com/data/options/<ticker>/options.parquet` and `underlying.parquet`) | 104 US symbols, 2008-01-02 to 2025-12-16. Options: bid, ask, sizes, volume, open interest, IV, greeks. Underlying: OHLCV, adjusted close, dividends, splits | Found while checking lambdaclass: lambdaclass's SPY/QQQ/IWM files come from here. Covers map names AMD, AMZN, AVGO, GOOGL, META, MSFT, NVDA, ORCL, QCOM, TSLA, PLTR plus many non-map names for the control group. Licence not named ("educational and research purposes"); original vendor not named. Raw copies kept |
| S2 | **lambdaclass/options_portfolio_backtester release data-v1** | SPY, QQQ, IWM options + underlying (Parquet) | Mirror/backup of S1 for the three ETFs (source MIT per release notes). Underlying is NOT in the options file: join by date |
| S3 | **DoltHub post-no-preference/options** | Bid, ask, IV (column `vol`, renamed `iv`), greeks, ~3 expiries 2–7 weeks out, about 2019 onward | No open interest, no underlying. Pull only our tickers via SQL API if the DB is large |
| S4 | **DoltHub post-no-preference/stocks** | Raw daily OHLCV + split and dividend tables | Build split/dividend-adjusted OHLCV ourselves |
| S5 | **DoltHub post-no-preference/earnings** | Report dates, EPS reported vs expected, mostly 2020 onward | |

**Cross-check of adjusted closes:** against S1's `adjusted_close` where S1 has the ticker (independent source). yfinance is used **only** for tickers S1 lacks, as a validation read: never stored, never a feature. (Crowd Signal's plan otherwise says no yfinance; this is a logged, check-only exception.)

**Open interest features:** only where real OI exists (S1/S2). Never estimated for S3 rows.

## Tickers
SPY, QQQ, IWM + every US-listed name in Stock-Desk-Watch-List-v3 (layers L0–L11, story names, Rocket Watch). Context-ring foreign/private names are skipped and logged. Plus the **control group**: each year, the top 10 S1 symbols by options volume that are NOT on the map. Tickers with no data in a source are logged, never fatal.

## History tiers (computed from the data, stored in a `tickers` table, shown in the report)
- **FULL:** 3+ years of clean daily stock data AND options data inside the training window.
- **PARTIAL:** 1–3 years, or stock data with little/no options data. Backtestable; results flagged "thin sample".
- **NEW:** under 1 year of trading history (IPO, spin-off, new US listing). Expected examples: ANT, SPCX, SKHY's US listing; the data decides, not this list. Never used to train or test. Still downloaded and tracked daily. Auto-promotes to PARTIAL at 1 year and FULL at 3 years; every tier change is logged with date and reason. Any signal on a NEW name is labelled "NEW – no track record".
- Cut-offs (1 and 3 years, what "little options data" means) live in config.

## Clean options schema (one for all sources)
`date, ticker, expiry, strike, type (C/P), bid, ask, mid, volume, open_interest, iv, delta, underlying_close, dte, source`
`mid` = (bid+ask)/2 only when both are valid, else null. Every row keeps `source`. When two sources cover the same contract/day, both rows are kept; a priority list in config picks the one models read.

## Store layout (on emci's PC)
```
<data_root>/raw/<source>/...              untouched downloads (backup; sources can vanish)
<data_root>/store/options/<TICKER>/<year>.parquet
<data_root>/store/stocks/<TICKER>.parquet
<data_root>/store/earnings/<TICKER>.parquet
<data_root>/store/tickers.parquet          tier table + tier change log
<data_root>/reports/data_report.md
```

## Data checks (data_report.md)
Per ticker and source: tier, first date, last date, row count, missing trading days vs the NYSE calendar, expiries per day, % rows with bid=0 or ask<bid, crossed and stale quotes (same bid/ask for N days, N in config), adjusted-close cross-check gaps over 1%.

## Training prep (scaffolding only, no claimed results)
- Labels per crowd setup signal (strategies a–g — **waiting on emci**, see Open questions). Option label = sell-on-double target (+100%), stop −50% of premium (2:1), time-out at half the days to expiry. Entry at mid + half spread (= ask), exit at mid − half spread (= bid), plus a per-contract fee from config.
- Train on FULL only; PARTIAL as a separate out-of-sample check; NEW excluded.
- Time-based split only, holdout masked. No shuffling. A look-ahead test fails if any feature uses data dated after the signal date.
- Baselines: logistic regression and LightGBM as a meta-label scorer on top of the rule signals. Report win rate, average win vs loss, expectancy after spreads, train vs test gap, split by tier. Every run appends a row to a trial log.

## Chunks (one per session, in order)

### 1a — Scaffold, config, schema, tiers  [Sonnet]
- **In scope:** `crowd-data/` layout, `config.yaml`, `requirements.txt`, `.gitignore` lines, `schema.py` (clean options schema + validator), `tiers.py` (FULL/PARTIAL/NEW rules + promotion log), `tickers.py` (watch list → ticker table, US-only filter), `check.py` (fast check = pytest on `crowd-data/tests`), tests for schema and tier rules.
- **Not in scope:** any download, any model code.
- **Files:** `crowd-data/**`, `.gitignore`, `docs/plans/crowd-data/HANDOFF.md`.
- **Done check:** `python crowd-data/check.py` passes on 3.11.
- **emci checks after merge:** nothing to run; read config.yaml and confirm paths and tickers.

### 1b — Options: S1 + S2  [Opus]
- **In scope:** downloader for S1 (every ticker on our list that S1 has, plus control-group candidates) and S2 (all release assets); raw backup; cleaner to the schema; underlying join by date; dte; fixture-based tests.
- **Not in scope:** DoltHub, report, models.
- **Files:** `crowd-data/sources/philippdubach.py`, `crowd-data/sources/lambdaclass.py`, `crowd-data/clean_options.py`, `crowd-data/tests/**`, `crowd-data/tests/fixtures/**` (tiny synthetic files only), HANDOFF.md.
- **Done check:** fast check passes; schema test runs on both sources' fixtures.
- **emci checks after merge:** run `python crowd-data\sources\philippdubach.py --tickers NVDA` on the PC; confirm a file appears under `store\options\NVDA\`.

### 1c — Stocks: S4 adjusted OHLCV  [Opus]
- **In scope:** DoltHub DB size check, SQL API pull per ticker (rate-limited), split + dividend adjustment, NVDA 10:1 test (2024-06-07 raw 1208.88 ↔ 2024-06-10 raw 121.79), cross-check vs S1 adjusted_close (yfinance only where S1 lacks the ticker), gap log.
- **Not in scope:** options from DoltHub, earnings, models.
- **Files:** `crowd-data/sources/dolthub.py`, `crowd-data/adjust.py`, `crowd-data/crosscheck.py`, tests, HANDOFF.md.
- **Done check:** fast check passes, including the NVDA split test.
- **emci checks after merge:** run the stocks pull for NVDA; open the cross-check log.

### 1d — DoltHub options + earnings (S3, S5)  [Sonnet]
- **In scope:** pull our tickers, rename `vol` → `iv`, clean to schema with OI and underlying null (underlying joined from S4), earnings table.
- **Files:** `crowd-data/sources/dolthub.py`, `crowd-data/clean_options.py`, tests, HANDOFF.md.
- **Done check:** fast check passes.
- **emci checks after merge:** run for one ticker; confirm `iv` column and empty open interest.

### 1e — Checks, report, one command  [Sonnet]
- **In scope:** NYSE calendar gaps, quote-quality flags, tier computation from data, `data_report.md`, `run_all.py` (download → check → tier → clean).
- **Files:** `crowd-data/checks.py`, `crowd-data/report.py`, `crowd-data/run_all.py`, tests, HANDOFF.md.
- **Done check:** fast check passes; report renders from fixtures.
- **emci checks after merge:** `python crowd-data\run_all.py` on the PC; read `reports\data_report.md`.

### 1f — Training scaffold  [Opus]  — BLOCKED until strategies a–g are supplied
- **In scope:** labels script, time split with holdout mask, look-ahead test, baseline models, results table by tier, trial log.
- **Files:** `crowd-data/labels.py`, `crowd-data/split.py`, `crowd-data/train_baseline.py`, tests, HANDOFF.md.
- **Done check:** fast check passes, including the look-ahead and holdout-mask tests.
- **emci checks after merge:** run the baseline once; read the report. No result is a claim until Phase 2's gate.

## Open questions for emci
1. **Strategies a–g** from the Crowd Signals plan: paste them (name + entry rule each). Chunk 1f cannot start without them.
2. OK to use S1 (philippdubach, 104 symbols) as the main options source, with lambdaclass as the backup copy? It is a superset of what you found.
3. OK with the check-only yfinance exception above?
