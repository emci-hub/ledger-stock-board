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

## Download stock prices
Main source: Twelve Data, one request per ticker (about 7 minutes for the whole list). Uses the site's key from the environment, never a file:
```
$env:TWELVE_DATA_API_KEY = "<the site's Twelve Data key>"
python crowd-data\fetch.py stocks --tickers NVDA
python crowd-data\fetch.py stocks
```
Raw prices (strikes are unadjusted) plus Twelve Data's own split-adjusted and fully adjusted series; the split and dividend factors are read off those (3 credits per ticker, cached in raw/twelvedata/). DoltHub's split table is only used by the DoltHub backup, and only for splits the prices confirm. A daily research budget (`twelvedata.daily_budget`) leaves the site's quota alone; a rerun skips tickers already up to date.

Backup and cross-check: DoltHub. It can run at the same time in a second window. Twelve Data stays the main copy (`stocks_primary` in config); DoltHub keeps its own copy in `store\stocks_backup\dolthub_stocks\`, fills in only tickers Twelve Data doesn't have, and when it finishes it writes `reports\crosscheck_stocks.csv` comparing the two vendors day by day. (Slow over the internet; fast from a local clone.)
```
python crowd-data\fetch.py stocks-dolthub
winget install --id DoltHub.Dolt --exact
dolt clone --depth 1 post-no-preference/stocks C:\Users\<you>\Desktop\stock\dolt-stocks
python crowd-data\fetch.py stocks --clone-dir C:\Users\<you>\Desktop\stock\dolt-stocks
```

### When Twelve Data's credits run out
If `FMP_API_KEY` is set (the site's key), `fetch.py stocks` carries on with Financial Modeling Prep on its own research slice (`fmp.daily_budget`, 100 of the free 250). Every row records which vendor it came from. To see what FMP's free plan covers without touching the library:
```
python crowd-data\fetch.py stocks-fmp --tickers NVDA
```
That writes `store\stocks_backup\fmp\` and cross-checks it against the library.

## Earnings dates
Three ways, same result in `store\earnings\`:
```
python crowd-data\fetch.py earnings
dolt clone --depth 1 post-no-preference/earnings C:\Users\<you>\Desktop\stock\dolt-earnings
python crowd-data\fetch.py earnings --clone-dir C:\Users\<you>\Desktop\stock\dolt-earnings
$env:ALPHA_VANTAGE_API_KEY = "<the site's Alpha Vantage key>"
python crowd-data\fetch.py earnings-av
```
The first uses DoltHub's website (can be refused when busy), the second a small local copy, the third Alpha Vantage (10 tickers a day so the site keeps its quota; run it again each day until done). Report time missing means unknown, never guessed.


## SEC filing dates (free, for the shock-move setup)
Form and date of every 10-Q, 10-K, 8-K and late-filing notice (NT 10-Q) from SEC EDGAR. Only dates, never text.
SEC asks for a name and contact in the User-Agent; set it for the window first:
```
$env:SEC_USER_AGENT = "Ledger research you@example.com"
python crowd-data\fetch_filings.py
python crowd-data\fetch_filings.py --tickers NVDA
```
ETFs (SPY, QQQ, IWM) are "skipped": they don't file like companies.

## New setups on trial and the stock list (dials, default off)
In `crowd-data\config.local.yaml`:
```
strategies:
  trial: [cp_near_52w_low, cp_trend_break, cp_news_shock, em_trend_continuation, cp_earnings_vol]
signals:
  ticker_board: {enabled: true}
```
A trial setup is labelled, backtested and shown on the coach report and as shadow tickets, but never picked and
never given a risk tier. Move a name to `strategies.enabled` only once its rows clear the luck bar.
`ticker_board` makes the daily run record every stock it checked (and how close each setup came) and makes
train.py add per-stock results to the scoreboard. Then run train.py, push the scoreboard, and run the day.

## Single-stock options (chunk 1d)
DoltHub's option table holds hundreds of rows per ticker per day, so the SQL API would take most of a day. A local copy is much faster:
```
winget install --id DoltHub.Dolt --exact
cd C:\Users\<you>\Desktop\stock
dolt clone --depth 1 post-no-preference/options dolt-options
cd crowd-work
python crowd-data\fetch.py options --clone-dir C:\Users\<you>\Desktop\stock\dolt-options
```
Open a new PowerShell after installing Dolt. The clone can be tens of GB: check free disk space first. `--depth 1` skips the database's change history. Run `stocks` first so the underlying close can be joined. Without `--clone-dir` it falls back to the SQL API (slow, but it resumes by year). A `--depth 1` clone cannot `dolt pull` later; for daily updates make a full clone (see Go live).

## Everything in one command (chunk 1e)
```
python crowd-data\run_all.py --clone-dir C:\Users\<you>\Desktop\stock\dolt-options
python crowd-data\run_all.py --skip-download
```
Downloads (skipping what's already there), checks, tags each ticker FULL / PARTIAL / NEW / NO_DATA, logs tier changes, and writes `<data_root>\reports\data_report.md`.

## Training scaffold (chunk 1f)
```
python crowd-data\run_all.py --skip-download
python crowd-data\train.py
```
Runs the enabled strategies on FULL and PARTIAL tickers, labels each signal with a real option contract (entry the next trading day at the ask, exits at the bid, fees both ways; +100% target, −50% stop, time-out at half the days to expiry), then trains logistic regression and gradient boosting as a "take it or skip it" filter. Writes `reports\baseline_results.md` (train vs test by tier, plus the 2x/3x/5x "if you'd held" odds) and appends a row to `reports\trial_log.csv`. The seven strategies (`cp_` names) are **Claude-proposed** crowd setups from published research, listed in `crowd_data/strategies.py`. They are hypotheses to test, not claims.

## Vendor check and "do we need to buy data" check (chunk 1g)
`run_all.py` also writes `reports\vendor_check.md`: lambdaclass vs DoltHub on SPY/QQQ/IWM, same contracts on the same days, and how often their prices agree. `train.py` also writes `reports\data_check.md`: BUY / DON'T BUY / NOT YET on the ~$600 paid data, with the reasons (coverage, samples per bucket, learning curve, holdout source, quality). No edge after costs on free data always means DON'T BUY. Thresholds live in `config.yaml` under `vendor_check` and `data_check`.

## Is it still going? (safe while a download runs)
```
python crowd-data\status.py
```
Shows finished years, the year in progress and the date it has reached, and the last write time. Stock and options downloads also print a line after every slice. No new line and no "retry" line for 10 minutes means it is stuck: press Ctrl+C and run the same command again. It resumes at the last saved slice.

## Daily signals (paper only)
```
python crowd-data\signal_run.py --date 2025-11-28
python crowd-data\push_signals.py --date 2025-11-28 --dry-run
```
Checks the day's data (missing data means no signals, shown as a data problem), runs the strategies, lets each specialist (7-14 and 30-45 days) write a ticket with the odds line and the 🔥 line counted from past cases, and lets the math judge pick one per ticker or nothing. Also closes earlier tickets once their exit is known. Push sends the day to the site's owner-only Signals page; it needs `CROWD_SIGNAL_SYNC_TOKEN` set. A new specialist is one class in `crowd_data/core/specialists.py` plus one line under `signals.specialists` in config.

## Daily run
```
powershell -ExecutionPolicy Bypass -File crowd-data\daily_run.ps1
```
Fetches today's stock prices, runs the signals and does a push dry run, logging to `<data_root>\logs\daily_<date>.log`. Add `-Push` to really send to /signals. Add `-OptionsCloneDir <folder>` to `dolt pull` your options clone and load it first. A failed step stops the run, so bad data is never pushed. A daily update costs 1 Twelve Data credit per ticker. A full 3-credit download happens weekly, or straight away when a new day looks like a split.

**Quiet unless it breaks.** When a step fails, the run drops `CROWD SIGNAL - daily run FAILED.txt` on your Desktop, saying which step failed and where the log is. It also sends a run with no tickets and `health.run_failed`, so /signals shows a red banner (needs `CROWD_SIGNAL_SYNC_TOKEN`). The next good run deletes the Desktop note.

**Scheduling it (one script, admin PowerShell, one time).**
```
powershell -ExecutionPolicy Bypass -File C:\Users\<you>\...\crowd-data\setup_schedule.ps1 -Test
```
It saves `CROWD_DATA_ROOT` and the keys as user variables. It asks, with hidden input, only for a key that's missing, and it never prints one. It checks the `.venv-crowd` Python and registers the hidden weekday 6 PM task "Crowd Signal daily". `-Test` also runs it once and shows the log. Other switches: `-Uninstall` removes the task, `-Push` really sends to /signals (default is a dry run), and `-DataRoot`, `-Venv` and `-At` change the defaults. Re-running it is safe.

## Go live (paper only)
1. Make a **full** options clone once (no `--depth`), so the daily run can `dolt pull` just the new days. A `--depth 1` clone can't pull ("Ghost commit encountered unexpectedly"); the daily run then rebuilds it shallow every day instead (~10 GB, ~30 min). Keep the old clone until the new one works:
```
cd C:\Users\<you>\...\stock
dolt clone post-no-preference/options dolt-options-full
cd dolt-options-full
dolt pull
```
2. The recommended dials are already on in config.yaml. To change one, put it in `config.local.yaml` (copy `config.local.example.yaml` once; it is git-ignored, so updates never clash). Then run `python crowd-data\run_all.py --skip-download` and `python crowd-data\train.py`.
3. Admin PowerShell, once:
```
powershell -ExecutionPolicy Bypass -File C:\Users\<you>\...\crowd-data\setup_schedule.ps1 -Push -OptionsCloneDir C:\Users\<you>\...\dolt-options-full -Test
```
This registers the hidden weekday task with real pushes, runs it once (newest quote day, real picks + scoreboard) and shows the log.
4. Once real picks show on /signals, remove `CROWD_SIGNAL_SHOW_SAMPLES` on Render (samples already hide when a real run exists).

## Model suite and scoreboard
`train.py` always writes `reports/scoreboard.json` (each specialist's job, the stocks it covers, its test record) and `reports/coach_report.md` (facts for the teacher loop). Send the scoreboard to /signals with `python crowd-data\push_signals.py --scoreboard`. Set `model.suite.enabled: true` to also compare odds engines walk-forward (`reports/model_suite.md`). See docs/plans/crowd-data/MODEL_SUITE.md and TEACHER_LOOP.md.

## Spin-offs
`adjust.spinoffs` in config lists the parent, the child and the ratio from the company's filing (WDC→SanDisk, DELL→VMware). The child's prices must be in the store. SNDK already is. For VMware, run `python crowd-data\fetch.py stocks --tickers VMW` once; if Twelve Data has no VMW history, DELL stays unadjusted and the log says so. The ex-date is matched from prices within `adjust.spinoff_search_days`.

## Adding data later (no code)
- **A ticker:** add it to a list under `tickers` in `crowd-data\config.yaml`, then `python crowd-data\run_all.py`. It's fetched from every source, tiered from its own data (a new listing starts as NEW and promotes itself), and shows in the report.
- **A new options source** (free or paid files): add an entry under `extra_sources` in `config.yaml` (name, ticker → file or URL, any column renames), then `python crowd-data\fetch.py extra`. It lands in `store\options\<name>\` in the same format, and models read it by `options_schema_source_priority`.
- **A new strategy:** one function in `crowd-data\crowd_data\strategies.py` with `@strategy("name")`, plus its name under `strategies.enabled`. The look-ahead test checks it automatically.
