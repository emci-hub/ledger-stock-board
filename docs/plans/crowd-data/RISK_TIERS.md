# Risk tiers: High / Medium / Low paper bets

Dial: `signals.tiers.enabled` (on since 2026-12-09). Paper only, forever.

## What it does
- Every CALL/PUT ticket gets a `risk_tier` from its counted odds (chance of a double, expected profit after costs), split by thirds of past setups' chance of a double (`signals.tiers.split: quantile`; High = lowest third). Fixed cut points (`split: fixed`, `levels`) left Low and Medium empty in round 2. No profit floor by default, so every bet counts.
- Every tiered ticket is that tier's paper bet, picked or not. The judge still makes one headline pick per ticker; that record is unchanged.
- `train.py` backtests the same tiers on the test years (odds from training years only) into `reports/tier_backtest.md` and the scoreboard.
- /signals shows each specialist's tiers: test record beside the live paper record, never mixed, plus a tier icon on each ticket.

## Honest limits
- Not exponential. Paper bets learn only from what the market does next, and history already "bets" every signal (that is the backtest).
- It adds a separate live record per risk level, so the direction to evolve shows up sooner.
- Three tiers per specialist = more chances to be fooled. The backtest applies a Bonferroni luck bar over the tier rows; "positive, could be luck" is not an edge.

## YOLO (4th tier, emci 2026-12-09)
- `signals.tiers.yolo: true`. Every CALL/PUT signal is a YOLO paper bet, whatever its tier and whatever its odds (thin history included). Tickets carry `yolo: true`.
- It is the **control group**: Low/Medium/High only earn their place if they beat YOLO. If YOLO matches them, the filters do nothing.
- Every tier now shows its risk (test years, same-size bets in date order): worst losing streak, deepest drop of the running total (in % of one bet), and how often a bet lost 90%+.
- Expect YOLO to lose: it pays the spread on every signal, including the ones history says lose.
