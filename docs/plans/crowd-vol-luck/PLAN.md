# Crowd Signal: volatility features + overlap-honest luck bar

From the options-trader review (2026-12-10), recommendations 2 and 3. emci's standing rule (research, then go with
Claude's pick) covers the go. Recommendations 1, 4 and 5 (stock-move labels, QQQ/IWM refill, trader ticket) wait for emci.

Both changes alter how a number is calculated, so each ships behind a dial, **default off**. emci flips them after merge.

## Chunk A [Opus]: volatility features (dial `features.vol_set`)
- **Why:** the brain only sees ATM IV and OI from the chain. The best-known option predictors are IV vs realized vol
  (Goyal & Saretto 2009), the put skew (Xing, Zhang & Zhao 2010), the IV term slope (Vasquez 2017), and earnings.
- **In scope:** `iv_rv_gap`, `iv_pct` (IV percentile over 252 chain days, 60 minimum), `term_slope` (ATM IV ~45d minus
  ~14d), `skew` (put IV 10% below the stock minus ATM put IV), `days_to_earnings`, `earnings_in_life` (next report on or
  before the contract's expiry). Signal day and earlier only. Missing input = NaN, never 0.
- **Not in scope:** VIX (not in the store; Later), live tickets (odds stay counted history), new strategies.
- **Files:** `crowd-data/crowd_data/features.py`, `labels.py`, `train_baseline.py`, `model_suite.py`, `data_check.py`,
  `config.yaml`, `config.local.example.yaml`, `tests/test_vol_and_overlap.py`.
- **Done check:** `python crowd-data/check.py` on 3.11.
- **emci checks after merge:** see HANDOFF.md.

## Chunk B [Opus]: overlap-honest luck bar (dial `data_check.strict.overlap`)
- **Why:** signals on the same week ride the same market move, so 51 trades may be ~15-25 real bets. The plain t
  treats them as 51 and flatters the best row.
- **In scope:** trades are grouped into `block_days` (20) windows by signal date; t = mean / cluster-robust standard
  error (CR1). Data check and the tier backtest use it when on, and print the number of independent blocks.
- **Not in scope:** changing the Bonferroni count, sample weights in training (Later).
- **Files:** `crowd-data/crowd_data/train_baseline.py`, `data_check.py`, `core/risk_tiers.py`, `config.yaml`, tests above.
- **Done check:** same fast check.
