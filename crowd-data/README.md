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
