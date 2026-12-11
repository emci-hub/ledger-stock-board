# Timeline model: pre-registration (written 2026-12-11 BEFORE any result; frozen)

Question: does putting the reader's tagged timeline into a model beat the counted odds, the base rate and a coin flip on days it has not seen? Paper only, $0, no AI at run time, no exam loop.

**Unit.** One row per ticker-day (event days and quiet days), AI-race era (from 2022-11-30), AI tickers in the frozen list.

**Features (known at that day's close; pressure uses only events with Day 0 <= that day, so no look-ahead).**
- Per pool: decaying news pressure (grade/10 x linear decay over the pool's decay days, strongest counts fully, others 0.56, same rule as the timelines). Good pools and bad pools kept apart; mixed = both sides present.
- Sign level: summed good pressure and summed bad pressure (the shared part). Pool columns are the deviation from the sign (partial pooling: pool columns are penalised 4x harder than sign columns, so thin pools fall back to the sign, the sign falls back to the global).
- Sessions since the last event (capped 20), sessions to the next known earnings date (capped 30), recent |move| over its own quiet baseline (5-day mean), abnormal volume (today vs 20-day median), last earnings surprise (0 and a missing flag when unknown), SMH above its 50-day average, SMH minus SPY 20-day return.

**Labels.** y5 = sum of the next 5 sessions' abnormal returns (stock minus SPY) in multiples of the ticker's quiet baseline (x-normal). Direction label = y5 > 0. Same for 20 sessions (reported, not gated).

**Split.** Train 2022-11-30 .. 2024-12-31; test 2025-01-01 onward; no row of the last 5 training sessions before the cut is used (label overlap); walk-forward by refitting each quarter of the test span on everything before it. Quick test = NVDA, AMD, SMCI only (train and test on those three). Full run = all AI-race tickers.

**Model.** Regularised logistic (direction) + ridge (size), additive so every prediction splits into per-feature contributions for the Explainer. No sequence model until ~300 bad + mixed events exist.

**Baselines (all computed from training data only).** (a) coin flip 0.5; (b) train base rate of up days; (c) counted odds: the most recent event within 5 sessions looks up its (pool, tier) cell's up-share if that cell has n >= 30 closed outcomes, else base rate.

**Bars (frozen).**
- GREEN: test log loss beats coin, base rate AND counted odds, AND on confident days (p outside 0.45..0.55, every 5th day to avoid overlap, n >= 30) the hit-rate 95% Wilson band excludes 50%.
- YELLOW: beats the coin flip and base rate on log loss but not both other tests (or n < 30 confident days).
- RED: does not beat the coin flip on test log loss. Section parked, no tuning loop.
- A single re-fit with different settings after seeing the test score is a new trial and needs its own entry here first.

**Default?** Never. Stays a paper-only panel until GREEN on the full run and the luck bar holds on live paper days.

**Known weak spots stated up front.** Bad events: 28 current-reader (too few to learn from); good side showed no edge in the counted odds; most days have no event. A RED or YELLOW result is the expected outcome and is reported plainly.
