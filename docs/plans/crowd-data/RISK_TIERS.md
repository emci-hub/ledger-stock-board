# Risk tiers: High / Medium / Low paper bets

Dial: `signals.tiers.enabled` (default off). Paper only, forever.

## What it does
- Every CALL/PUT ticket gets a `risk_tier` from its counted odds (chance of a double, expected profit after costs), using `signals.tiers.levels` in config (first match wins). Draft levels: Low = 40%+ double chance; Medium = 25-40%; High = under 25% and needs 5%+ expected profit.
- Every tiered ticket is that tier's paper bet, picked or not. The judge still makes one headline pick per ticker; that record is unchanged.
- `train.py` backtests the same tiers on the test years (odds from training years only) into `reports/tier_backtest.md` and the scoreboard.
- /signals shows each specialist's tiers: test record beside the live paper record, never mixed, plus a tier icon on each ticket.

## Honest limits
- Not exponential. Paper bets learn only from what the market does next, and history already "bets" every signal (that is the backtest).
- It adds a separate live record per risk level, so the direction to evolve shows up sooner.
- Three tiers per specialist = more chances to be fooled. The backtest applies a Bonferroni luck bar over the tier rows; "positive, could be luck" is not an edge.
