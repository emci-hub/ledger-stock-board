# Coach round 2 (2026-12-09, trial 3, settings 24f2d03f34a4)

Dials on: strict check, luck bar 0.05, near-money 10, model suite, EV take rule, tiers.

## What worked
- The EV take rule did its job mechanically: models now take trades (7-14: boosting 200, logistic 148; 30-45: boosting 172, counted 581).
- Boosting still wins both buckets on calibration (Brier skill +1.9% / +1.4%, AUC 0.53-0.54).
- Trigger 4 now names real gaps only: UMC (42% zero bids near the money) and SAP (5.6%).

## What failed
- **Every engine's taken trades lose** (7-14: boosting -3.8%, logistic -2.7%; 30-45: boosting -6.6%, counted -0.9%). Better calibration is not the same as profit: the edge in the odds is too small to beat costs.
- volume_breakout loses in both buckets (30-45: -20.6% on 136; 7-14: -8.0% on 90). It is the biggest single drag.
- iv_spread 7-14 with boosting: -16.9% on 65.
- Tiers: only High 30-45 had trades, and it is the same put/call row. Cause: fixed cuts at 40% / 25% double chance **plus** a positive-expected-profit floor on every tier. Almost no setup had both, so Low and Medium stayed empty. The tiers read P(double) correctly; the cut points were the problem.
- Tier luck bar counted 1 row (t >= 1.96) for an edge already tried among 13 rows: double counting.

## Luck check
Best row: put_call_extreme 30-45, +21.5% on 51, t 2.30. The bar for 13 rows tried is 2.89. Runners-up: put_call_extreme 7-14 +18.2% (n 52), capitulation 30-45 +15.8% (n 52), each about one-in-six of the rows, none past the bar.
**Verdict: NOT YET. Paper only.** The same setup family (put/call extreme) is top in both buckets, which is mildly encouraging, but it runs on 3 correlated ETFs.

## Fixes (not the round's change: bugs)
- Tiers split by thirds of past setups' chance of a double (`signals.tiers.split: quantile`), High = lowest third. No profit floor by default (`min_expected_profit_pct: null`): every bet is a paper bet, so each tier builds a record. Cut points print in tier_backtest.md and in each run.
- The tier luck bar now counts the baseline rows tried plus the tier rows.

## The one change for round 3
`strategies.retired: [cp_volume_breakout]`. Its code and settings stay; an empty list brings it back.
Caveat: this choice used the test years, so it is one more try on the trial log, and the next run's numbers are slightly flattering. The holdout stays locked.

## Next run
`python crowd-data\run_all.py --skip-download` then `python crowd-data\train.py`. Paste data_check.md, model_suite.md, coach_report.md, tier_backtest.md.
