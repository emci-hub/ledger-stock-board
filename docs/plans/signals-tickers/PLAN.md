# Signals: every ticker + its performance — PLAN (Step 0)

emci's ask (2026-12-10): "why does our site not show nvidia?? ... We should be able to click a list of them and see
performances." Diagnosis of NVDA: `DIAGNOSIS.md`. Mockup (sample data): `mockup.html`, `mockup-desktop.png`,
`mockup-iphone.png`. Paper only. Nothing here picks or trades.

## What emci gets
A section on `/signals` "📋 Every stock we watch": one row per tracked ticker with today's status
(🎯 signal today · 😴 sat out · ⚠ no option data), past cases, doubled %, average after costs, live paper picks.
Filter pills per status. Tap a row → detail card:
- status in plain words ("checked, data fine, no setup fired")
- **How close each setup came today**: each setup's own trigger reading vs its config threshold (bar), or why it's
  off (not in an uptrend / no report due / no option volume / retired)
- **Past cases by setup** (backtest from `labels.parquet`): cases, doubled %, average after costs, per expiry
  bucket; fewer than `min_cases` → "too few to say"
- **Live paper**: that ticker's real tickets and outcomes (from the site's stored tickets)
- **Latest pick card**: the newest real pick for that ticker, reusing the existing card renderer
Plain words first, ⓘ tips from `public/glossary.js`. Samples tagged SAMPLE (PR 63 rule). Owner-only like /signals.

## Decisions (Claude's recommendations, emci can overrule)
- T1 The run doc gains an optional `checked` block: per ticker `{status, setups: [{name, reading, trigger, off_reason}]}`.
  Readings are the same numbers the setups already compute (no new maths, just reported). Old runs without it still
  validate; the list then shows only picks + data problems.
- T2 Backtest stats are computed on the PC by `train.py` from `labels.parquet` (rows with no exit data excluded) and
  pushed with the scoreboard as `ticker_stats`. The site never recomputes them.
- T3 "Doubled" = `reached_2x`; "avg after costs" = mean `return_pct` (labels already include fees and spread).
- T4 New numbers ship behind dials, default off: `signals.ticker_board.enabled` (PC) and `CROWD_SIGNAL_TICKERS`
  (site, `config/signalsTickers.json`), `min_cases` in config.
- T5 PR 67 (trader view) is open and touches `public/signals.js`, `public/glossary.js`, the samples JSON and
  `crowd-data/config.yaml`. To avoid conflicts the UI lives in new files (`public/signal-tickers.js`) with a one-line
  mount in `signals.html`; glossary terms are added in chunk 3 after #67 merges (or in a small separate block).

## Chunks
### Chunk 1 [Opus] — PC side: checked block + ticker stats
- In scope: `engine.run_day` records every checked ticker's status and per-setup readings (strategies expose a
  `reading()` beside each rule); `train.py` writes `ticker_stats` into the scoreboard; dial off = no new fields.
- Not in scope: site changes, new setups.
- Files: `crowd-data/crowd_data/strategies.py`, `crowd-data/crowd_data/core/engine.py`,
  `crowd-data/crowd_data/scoreboard.py`, `crowd-data/config.yaml`, `crowd-data/tests/`.
- Done check: `python crowd-data/check.py`.
- emci checks after merge: set `signals.ticker_board.enabled: true` in `config.local.yaml`, next daily run.

### Chunk 2 [Opus] — site: store + API
- In scope: sync accepts `checked` and `ticker_stats` (bad shape = 400); `GET /api/signals/tickers` (list) and
  `GET /api/signals/tickers/:ticker` (detail: status, readings, stats, live tickets, latest pick); samples for both.
- Files: `services/crowdSignals.js`, `services/crowdSignalSamples.js`, `server.js` (routes only),
  `config/signalsTickers.json`, `test/crowdSignalTickers.test.js`.
- Done check: `node --test test/crowdSignalTickers.test.js test/crowdSignals.test.js`.

### Chunk 3 [Sonnet] — page
- In scope: `public/signal-tickers.js` (list, filters, detail card, reuse pick card), CSS in `ui-kit.css` style,
  glossary terms, phone + desktop screenshots.
- Files: `public/signal-tickers.js`, `public/signals.html`, `public/glossary.js` (after #67), docs screenshots.
- Done check: targeted node test + Playwright screenshots at 1280 and 440 wide.
- emci checks after merge: Render `CROWD_SIGNAL_TICKERS=1`, open `/signals?sample=1` on phone and desktop.

## Added after emci's go (2026-12-10): coverage gaps, same PR
emci: "include everything". Decisions (Claude's call under the standing rule):
- G1 New setups ship **on trial** (`strategies.trial`, empty by default): labelled, backtested, shown, never picked.
- G2 (a) bear: `cp_near_52w_low`, `cp_trend_break`. (b) `cp_news_shock` + SEC EDGAR filing dates (`fetch_filings.py`).
  (c) `em_trend_continuation` (the only emci original on record besides the retired volume breakout).
  (d) `cp_earnings_vol`: a call and a put, both legs tracked; a single strangle ticket is on the Later list.
- G3 Filings script is separate from `fetch.py` so PR 67 (which edits fetch.py) merges cleanly.
