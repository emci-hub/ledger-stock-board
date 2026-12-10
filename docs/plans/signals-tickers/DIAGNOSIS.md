# Why NVDA had no real pick on 2026-12-08 (read from emci's PC store, 2026-12-10)

Source: `data/signals/runs/2026-12-08.json` and NVDA store files on emci's PC, re-run through
`crowd_data/strategies.py` with `crowd-data/config.yaml` (same code as the run).

## Verdict: rules working as designed + a coverage gap. Not a data gap.
- **Data was fine.** The run checked 75 tickers. 25 had no option quotes (TSM, ASML, ARM, QQQ, IWM, ...). NVDA was
  NOT one of them: 106 NVDA option rows for 2026-12-08 and a 2026-12-08 close ($129.86).
- **No setup fired for NVDA.** The run made 6 tickets on 3 stocks (EQIX put, MRVL call, NFLX call), all from the
  IV-spread setup. Picks: MRVL and NFLX (30–45 day).

| Setup | NVDA on 2026-12-08 | Why it stayed quiet |
|---|---|---|
| IV spread (option buyers lean) | z = 0.92, needs ±2.0 | Closest call was Dec 2 (z 1.98). Fired Oct 15, Nov 5, Nov 12, Nov 23. |
| Panic dip in an uptrend | 3-day drop 2.3× range, needs 3.0×; volume 0.59× normal | Also needs an uptrend: NVDA $129.86 vs 200-day average ~$200.6, so it's off. |
| Near 52-week high | 47% below the high ($243) | Bullish only. |
| Pre-earnings run-up | no report scheduled in the store | Last report 2026-11-17. |
| Post-earnings drift | last reaction day was Nov 18 | Only fires on the reaction day. |
| Put/call fear extreme | can't run | DoltHub chains carry no option volume for single stocks (only SPY/QQQ/IWM). |
| Volume breakout (puts on breakdowns) | retired (coach round 2) | Wouldn't have fired anyway: Dec 4 volume 0.91× its 20-day average (needs 2.0×). |

- **Coverage gap:** no setup reads filings or news. The Dec 4 drop (−7.8%, reports NVDA would miss its 10-Q deadline,
  first late 10-Q since 2006, material weakness) is invisible to every setup except through price/IV.
- **Direction gap:** 4 of the 6 live setups only ever say CALL. A stock falling hard and below its trend can only be
  caught by IV spread (either way) or post-earnings drift (on a report day).

## NVDA's own history in the store (labels.parquet, 2019–2026)
133 past setup cases, 70 with a known exit. Doubled 6% of the time; average −0.8% after costs. Best row IV spread
30–45 days (28 cases, +1.9%); worst IV spread 7–14 days (50 cases, −9.1%).

## Fix options
1. Ticker list (this PR's plan): NVDA shows as "Sat out" with how close each setup came, so it's never invisible.
2. New candidate setup "shock move" (Claude-proposed): a 1-day move ≥ N× normal range on news days, both
   directions, plus an SEC late-filing / 8-K tag from EDGAR as context. Must pass the backtest and coach round like
   every other setup before it can pick; ships retired (dial off). Needs emci's yes: separate PR.
