# Stock Desk Phase 6 — PLAN (options data)

Source: `docs/stock-desk-handoff.md` Section A Phase 6 ("options_quotes + Desk-owned iv_series from day 1 (one series definition, printed). OI labelled prior session."), Part 1 §8 IV discipline and liquidity, §10.8 boxes, §2.9 stamps. Built while the real chains download; everything runs on synthetic chains in tests and drops real data in unchanged.

## What ships
- **`POST /api/desk/options`** (`DESK_PRICE_TOKEN`, same uploader as prices). Rows use the crowd-data option columns: `date, ticker, expiry, strike, type C/P, bid, ask, mid, volume, open_interest, iv, delta, underlying_close`. Sources: `yfinance`, `crowd_store`.
- **`options_quotes`** holds the chains. Only the newest 10 quote sessions per ticker are kept, to protect Turso's size.
- **`iv_series`** is Desk-owned: one row per ticker per day, computed at push time from that day's chain and never pruned. That means the percentile history belongs to the Desk from day 1 and survives a vendor switch.
- **`scripts/push_desk_options.py`** runs on your PC:
  - yfinance by default (strikes within ±30% of the close, expiries up to 800 days);
  - or `--from-store <CROWD_DATA_ROOT>` to read the newest day from `store/options/<source>/<TICKER>/<year>.parquet`.
- **Dial `DESK_OPTIONS_DATA`** (default off). When it's on, three things happen:
  1. A record that names a contract (`assessment.optionsUnder1yr.contract` / `optionsOver1yr.contract` = `{expiry, strike, type}`) gets that contract's newest quote. The box becomes priced at the quote's date, and goes Stale once a newer session opens.
  2. The >1yr premium and years-to-expiry feed the spec's rent formula.
  3. The Desk IV percentile replaces the record's IV percentile for the IV gate, when there's enough history.
  The card prints:
  - contract, quote date and source;
  - bid/ask/mid and spread as a % of premium;
  - premium as a % of price, and breakeven;
  - volume and "open interest (prior session)";
  - the IV line, with its definition on hover.
- Locked records (the fixtures) are never touched by live data.

## Decisions (Claude's, per emci's "go with recommendations"; numbers in `config/deskOptions.json`)
- **O1 Series.** 30-day ATM IV:
  - ATM is the strike nearest the underlying close, with call and put IV averaged.
  - The value interpolates total variance (IV² × days) between the two expiries that bracket 30 days.
  - No bracketing pair means no value that day (never extrapolated).
  The spec says "30-day ATM or blended — pick one, print which"; this picks ATM.
- **O2 Percentile.** The share of the previous ≤252 observations below today's value. Under 60 prior observations it prints "unknown" with the count, never a guess.
- **O3 Contract choice stays judgment.** The record names the contract; code only prices it. Phase 2's flagship rule pick stays behind its own dial (`flagshipPDoubleModel.enabled`, off).
- **O4 Retention.** 10 sessions of full chains; the IV series is kept forever.
- **O5 Quote time.** An EOD quote is stamped at that session's close.
- **O6 One token.** The option push reuses `DESK_PRICE_TOKEN`: same PC, same uploader, no new secret to set.
- **O7 Liquidity.** Spread and OI are printed, not graded. Spec §8's "skip spread >5% or OI <1,000" is a judgment call for the assessment, not an automatic NO-GO.

## Tests
- `test/ivSeries.test.js`: ATM pick and averaging, the variance-interpolation number, no extrapolation, percentile definition and minimum history, lookback cap.
- `test/deskOptions.test.js`:
  - token, shape, IV point per push, pruning keeps the IV series;
  - dial off ignores quotes;
  - dial on prices the boxes, with rent arithmetic and the OI label;
  - enough history feeds the IV gate.

`npm test`: 111 pass, 1 todo (F2).

## emci after merge
1. `python scripts\push_desk_options.py --dry-run`, then without `--dry-run`. It uses the same `$env:DESK_PRICE_TOKEN` as the price push.
2. To have a card use quotes: name the contract in the record (`contract: {expiry, strike, type}`), then set `DESK_OPTIONS_DATA=1` on Render.
3. The IV percentile appears after about 60 trading days of pushes. A daily push starts the clock.
