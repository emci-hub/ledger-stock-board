# Stock Desk Phase 3 — PLAN (prices + chart)

Source: `docs/stock-desk-handoff.md` Section A Phase 3, rulings B5 and F8. Stacked on Phase 2.

## Chunk 3a [Opus] — price push
- `desk_price_closes` table (ticker, date, close, **source**, pushed_at). This is a separate table from `price_history_log`, so Yahoo and Twelve Data closes never mix unlabelled. Re-pushing a day replaces that day's close for that source only.
- `POST /api/desk/prices` and `GET /api/desk/tickers`, both on `DESK_PRICE_TOKEN` (unset = 503).
- `scripts/push_desk_prices.py` runs on emci's PC (yfinance), pulls the tickers that have a live record, and pushes their closes. The server never runs yfinance (B5).
- **Dial `DESK_LIVE_PRICES` (default off).** When on, a pushed close newer than the record's price becomes the card's price. It's stamped with its source and close date, and gets a Stale flag once a newer session has closed. When off, the card prices from the record exactly as before.
- Call made: an end-of-day close counts as fresh until the next session closes (16:00 ET, or 13:00 on early-close days).

## Chunk 3b [Sonnet] — drawn chart
- `public/stock-chart.js` (SVG): real history on the left (pushed closes, else the record's dated points), branches on the right, a dashed anchor line across the whole chart, the all-good branch in two stages (the leg at the next gate, then the climb), band + chance at each branch end, and a date axis from the record.
- A branch draws only when the record gives numeric `low`/`high` (and `legLow`/`legHigh`). Text-only branches stay as the text list below the chart. Nothing is guessed.

## emci after merge
1. On Render, add `DESK_PRICE_TOKEN` (use **Generate**).
2. On the PC: `pip install yfinance`, set `$env:DESK_PRICE_TOKEN`, then run `python scripts/push_desk_prices.py`. It only pushes tickers that have a live record, so it does nothing until one exists.
3. To have cards price from pushed closes, set `DESK_LIVE_PRICES=1`.
