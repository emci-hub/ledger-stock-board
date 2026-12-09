# HANDOFF — crowd-data

## Chunk status
| Chunk | Status |
|---|---|
| Step 0 plan | done (approved 2026-12-09) |
| 1a Scaffold, config, schema, tiers | done — fast check 17 passed (3.11) |
| 1b Options S1 + S2 | not started |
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
- Chunk 1b (options from philippdubach + lambdaclass).

## Later (ideas, not in scope)
- Finnhub option-chain daily snapshot to build forward options history (if its free plan allows).
- Twelve Data bars as a second stock-price source (shares the site's quota; needs its own budget slice).
- Alpha Vantage HISTORICAL_OPTIONS as the top paid candidate if the data check says BUY.
- Ledger's CLAUDE.md still lists the old revamp as the current job; updating it belongs to the Stock Desk plan PR, not this one.
