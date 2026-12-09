# Coach round 1 (2026-12-09)

Run: trial 2, 8,649 labelled signals, 57 tickers, model suite on.

## What the run says
- Boosting won both buckets on Brier skill (7-14 days +1.9%, 30-45 days +1.4%). AUC about 0.53-0.54, calibration error 0.8-1.5%. Small, real-looking, not big.
- **Taken trades = 0.** The probability of a double never reaches 0.5 (base rate about 31-35%), so the "take if p >= 0.5" rule never fires, even though a 2:1 payoff can be worth taking at 35%.
- Data check said BUY, but only through trigger 4 (30 tickers flagged for data quality).
- Best edge row: put_call_extreme 30-45 days, +21.5% on 51 trades. ETFs only (SPY/QQQ/IWM move together, dates cluster).
- volume_breakout loses everywhere (136 trades, -20.6%).

## Luck check
About 14 test rows had 50+ trades. With 14 tries, the bar for "not luck" at 5% is a t of about 2.9 (Bonferroni). The best row's t is about 2.7: borderline. Verdict: **NOT YET. Paper only.**

## Trigger 4
Far out-of-the-money strikes with a zero bid are normal market structure, not bad data. $600 of data would not change that. New dial `checks.quality_near_money_pct` counts zero-bid / crossed quotes only within that % of the stock price.

## The one change for round 2
`model.take_rule: expected_value` (default `probability`). Take a ticket when p x average win + (1 - p) x average loss > `model.take_min_expected_pct`, with the win/loss sizes from that setup's training rows.

Also set (reporting only, not a model change):
- `data_check.strict.multiple_testing_alpha: 0.05` (luck bar; borderline = NOT YET)
- `checks.quality_near_money_pct: 10`

Then rerun `run_all.py --skip-download` and `train.py`, and paste data_check.md, model_suite.md, coach_report.md.
