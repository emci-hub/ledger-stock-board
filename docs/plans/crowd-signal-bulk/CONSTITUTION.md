# Crowd Signal Constitution (reference, emci 2026-12-13)

**Goal.** One unified emotion-pattern engine for the AI tech complex. It completes every factor, then paper-trades CALL / PUT / NO TRADE with sizing from all factors together, and learns only from its own graded paper trades.

## Rules
1. **Universe.** AI tech complex only. Non-tech is hidden, never deleted.
2. **Factors first.** Complete missing factors before unifying. A factor with no free source after a verified search is parked and does not block.
3. **History seeds, paper teaches.** History builds the starting model only (the training table is a seed, not a backfill). Only graded paper trades update or promote a model.
4. **Paper only.** Own ledger. Real daily bid/ask option snapshots going forward. Costs always. No real money, ever.
5. **Exits.** Sell on double. Expiry covers event + reaction.
6. **Honest logging.** Trades are logged before the outcome. NO TRADE days are graded against the actual move.
7. **Bankroll.** Fixed per model, rebuys inside it. Bust = model retired; the next challenger takes its seat; the bankroll resets only for the new model.
8. **Promotion.** Shadow challengers auto-promote only after 50+ closed paper trades and 4+ weeks, beating live P&L after costs plus calibration. Rollback exists. Every promotion and rollback is logged.
9. **No human dials, no silent flips.** (This replaces "ship behind a dial, default off" for this work.)
10. **Output.** Daily trade card (ticker, CALL/PUT/NO TRADE, strike, expiry, entry, exit, sizing). Scoreboard (P&L, win rate, calibration per model).
11. **Finish the reds/yellows.** Relationships/spillover, valuation, anchors/cones, put/call and crowd source checks. Verify company facts live (source + retrieval date).
12. **One pre-registered retest around Jan 8. Fail = parked.**
13. **Never.** Exam loops. Tuning on test data. Layer spam.

## Data source decisions
- Daily option chain: Yahoo via yfinance (emci yes, 2026-12-13), filtered (zero bid, wide spread, low OI, absurd IV dropped). Verified on emci's PC: 25 NVDA expiries, ask on all calls, bid on most (Sunday quotes). Cboe delayed quotes blocks scripts (Cloudflare 403): not used. Alpaca free = derived quotes: not used.
