# HANDOFF — crowd-data

## Chunk status
| Chunk | Status |
|---|---|
| Step 0 plan | done (approved 2026-12-09) |
| 1a Scaffold, config, schema, tiers | done — fast check 17 passed (3.11) |
| 1b Options (lambdaclass) | done — fast check 23 passed (3.11); philippdubach dropped (host gone) |
| 1c Stocks S4 | not started |
| 1d DoltHub options + earnings | not started |
| 1e Checks, report, run_all | not started |
| 1f Training scaffold | blocked: needs strategies a–g (not in any earlier chat or project file) |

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
- Chunk 1c (DoltHub stocks: split/dividend-adjusted OHLCV + NVDA split test + cross-check).

## Later (ideas, not in scope)
- Finnhub option-chain daily snapshot to build forward options history (if its free plan allows).
- Twelve Data bars as a second stock-price source (shares the site's quota; needs its own budget slice).
- Alpha Vantage HISTORICAL_OPTIONS as the top paid candidate if the data check says BUY.
- Ledger's CLAUDE.md still lists the old revamp as the current job; updating it belongs to the Stock Desk plan PR, not this one.
