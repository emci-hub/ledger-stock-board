# crowd-data

Free historical data pipeline for Crowd Signal (research only, never trades). Plan: `docs/plans/crowd-data/PLAN.md`.

Data lives **outside** this repo. The repo is public and the data licences are personal use only.

## Set up (Windows PowerShell, Python 3.11), once
Use a venv so these packages never touch your other Python tools.
```
py -3.11 -m venv .venv-crowd
.venv-crowd\Scripts\Activate.ps1
python -m pip install -r crowd-data\requirements.txt
setx CROWD_DATA_ROOT "C:\Users\<you>\Desktop\stock\data"
```
`setx` saves the data folder for every new PowerShell window (open a new one after running it). It must be outside the repo. Each new session: `.venv-crowd\Scripts\Activate.ps1`, then run commands. Fast check: `python crowd-data\check.py`.

## Download options (chunk 1b)
```
python crowd-data\fetch.py lambdaclass
```
SPY, QQQ and IWM, about 1.3 GB. Re-running skips files already downloaded. Raw files stay untouched in `<data_root>\raw\`, with a `manifest.json` (url, size, sha256, time). Clean files go to `<data_root>\store\options\<source>\<TICKER>\<year>.parquet`. Single-stock options come from DoltHub (chunk 1d).

## Download stock prices (chunk 1c)
```
python crowd-data\fetch.py stocks --tickers NVDA
python crowd-data\fetch.py stocks
```
DoltHub raw daily OHLCV plus split and dividend tables, 2017 onward, about one request a second. Writes `<data_root>\store\stocks\<TICKER>.parquet` with raw and adjusted columns (raw stays because option strikes are unadjusted). Then cross-checks 5 random adjusted closes per ticker against lambdaclass (SPY/QQQ/IWM) or yfinance, check-only, and writes `<data_root>\reports\crosscheck_stocks.csv`. Gaps over 1% are printed.

## Earnings dates (chunk 1d)
```
python crowd-data\fetch.py earnings
```
DoltHub report dates plus EPS reported vs estimate, joined to the matching fiscal period. A few requests. Writes `<data_root>\store\earnings\<TICKER>.parquet`.

## Single-stock options (chunk 1d)
DoltHub's option table holds hundreds of rows per ticker per day, so the SQL API would take most of a day. A local copy is much faster:
```
winget install --id DoltHub.Dolt --exact
cd C:\Users\<you>\Desktop\stock
dolt clone --depth 1 post-no-preference/options dolt-options
cd crowd-work
python crowd-data\fetch.py options --clone-dir C:\Users\<you>\Desktop\stock\dolt-options
```
Open a new PowerShell after installing Dolt. The clone can be tens of GB: check free disk space first. `--depth 1` skips the database's change history. Run `stocks` first so the underlying close can be joined. Without `--clone-dir` it falls back to the SQL API (slow, but it resumes by year). Later, `cd dolt-options` then `dolt pull` updates the copy.

## Everything in one command (chunk 1e)
```
python crowd-data\run_all.py --clone-dir C:\Users\<you>\Desktop\stock\dolt-options
python crowd-data\run_all.py --skip-download
```
Downloads (skipping what's already there), checks, tags each ticker FULL / PARTIAL / NEW / NO_DATA, logs tier changes, and writes `<data_root>\reports\data_report.md`.
