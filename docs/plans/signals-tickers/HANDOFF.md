# Signals ticker list + coverage gaps — HANDOFF

## Status
emci said go for everything (2026-12-10 01:56Z): the stock list plus the coverage gaps (a) bear, (b) shock + filing,
(c) emci's originals, (d) earnings big move. All built in this PR. Every new thing is behind a dial, default off.

| Piece | Status |
|---|---|
| Stock list, PC side | done: run `health.checked` (status + per-setup reading), scoreboard `ticker_stats` (per ticker x setup x expiry, pre-holdout only, totals without trial setups). Dial `signals.ticker_board.enabled` |
| Stock list, site | done: `lib/signalTickers.js`, `GET /api/signals/tickers` and `/api/signals/tickers/:ticker`, `public/signal-tickers.js`, section in `signals.html`, `window.SignalCards` in `signals.js` reuses the pick card. Dial `CROWD_SIGNAL_TICKERS` (`config/signalsTickers.json`). Screenshots `live-desktop.png`, `live-iphone.png` (SAMPLE data) |
| Trial dial | done: `strategies.trial` joins `enabled`, judge never picks, no risk tier, excluded from tier backtest |
| (a) bear | done: `cp_near_52w_low` (puts), `cp_trend_break` (puts; calls optional) |
| (b) shock + filing | done: `cp_news_shock` + `fetch_filings.py` (SEC EDGAR, env `SEC_USER_AGENT`) |
| (c) emci's originals | `em_trend_continuation` built. emci's written a–g were never found anywhere (project files, repo, original chat); the only originals on record are "breakouts on unusually heavy volume" (= cp_volume_breakout, retired after losing) and "trend continuation" |
| (d) earnings big move | done: `cp_earnings_vol` (call AND put when past report moves ≥ the at-the-money straddle's priced move) |

Checks: `python crowd-data/check.py` 201 passed (local Python 3.13, not 3.11), `npm test` 135 pass + 1 existing todo.

## emci checks after merge
1. Render: set `CROWD_SIGNAL_TICKERS=1`. Open `/signals?sample=1`, tap a stock (phone + desktop).
2. PC: `git pull`, then in `crowd-data\config.local.yaml` add `signals: ticker_board: {enabled: true}` and
   `strategies: trial: [cp_near_52w_low, cp_trend_break, cp_news_shock, em_trend_continuation, cp_earnings_vol]`.
3. PC: `$env:SEC_USER_AGENT = "Ledger research <your email>"` then `python crowd-data\fetch_filings.py`.
4. PC: `python crowd-data\train.py` (new labels + coach report incl. trial rows), `python crowd-data\push_signals.py --scoreboard`,
   then the day's `signal_run.py --date latest` and `push_signals.py --date latest`.
5. Coach round: a trial setup moves to `enabled` only when its rows clear the luck bar.

## Later
- Strangle as one ticket (both legs priced and closed together) instead of two linked legs.
- `cp_news_shock` with the EDGAR event date (8-K item date) as well as the filing date.
- Mark trial tickets on the "Not picked today" rows (signals.js, after PR 67 merges).
