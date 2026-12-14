# Options judge replay + stability + within-ticker: pre-registration (frozen 2026-12-14, BEFORE any of these results)
emci approved (2026-12-14): run both checks, three amendments. Measurement only. Paper only. No live number changes. Carry **boost only** on SIZE; the **dumb volatility baseline stays as a permanent control**; **counted past cases are demoted to explainer/context** (shown, not ranked, not carried).

## Check 1: is boost's size edge steady? (from the saved size predictions, no refits)
- Month by month: for each calendar month with at least `league.stability.min_month_rows` scored rows, skill of boost and of dumb_vol vs the base rate, and the difference.
- STABLE if boost beats dumb_vol in at least `league.stability.min_month_share` of the months that have enough rows; otherwise ONE STRETCH (say which months carry it).

## Check 2: timing vs name-picking (emci amendment 1)
- Within-ticker size skill: for every ticker remove that ticker's own average from the truth (big or not) and from each engine's P(big) (full test-window average, a diagnostic that is never a prediction), then score exactly like the main table against the same de-meaned base rate. Same weekly-block bootstrap, same alpha.
- Reported: overall skill, within-ticker skill, and within-ticker skill of boost minus dumb_vol with its lower bound. Plus the mean per-ticker rank correlation of P(big) with big.
- Verdict: TIMING if the within-ticker skill lower bound > 0 AND boost beats dumb_vol within-ticker (lower bound of the difference > 0); NAME-PICKING ONLY if overall skill > 0 but the within-ticker lower bound <= 0; otherwise UNDECIDED.

## Check 3: options judge replay (emci amendment 2: strangle or NO TRADE only)
Direction and trust are flat, so there is no CALL, PUT or directional sizing in this replay. One question: when boost says BIG, are the real option prices (real bid/ask) cheap enough that a strangle makes money after costs?

Everything below is frozen here, nothing is tuned.
- **Data:** the stored option history under `<data_root>/store/options` (clean schema: bid, ask, strike, expiry, type, underlying_close, iv). Real bid and ask only. No model prices. A day with no usable quote is NOT SCORED and counted in coverage (never filled in).
- **Signal (SELECTED):** on each session, the top `league.judge.top_frac` of tickers by boost's P(big) that same session (cross-section of that day; uses nothing from later days). Every other day is a NO TRADE day and is scored too.
  - Variant `boost_top`: the rule above.
  - Variant `boost_top_iv_cheap`: the same, and only if the ticker's IV percentile (table column `iv_pct`) is at or below `league.judge.iv_cap` (IV not already charging for the storm). Missing IV percentile = not selected (flagged missing).
- **Controls:** `all` = every priceable ticker-day (what the strangle earns with no signal); `dumb_top` = the same top share chosen by the dumb_vol baseline (permanent control).
- **Entry:** the close of session d (the decision day), same-day EOD quotes, 1 strangle (1 call + 1 put).
- **Expiry:** the earliest expiry at least `min_dte` calendar days out, where `min_dte = ceil(trader.reaction_sessions * 7 / 5) + trader.expiry_buffer_days` (= 14 with today's config: covers the 5 sessions plus the buffer).
- **Strikes:** the nearest listed strike strictly above spot for the call and strictly below spot for the put. Spot = the chain's `underlying_close` (put-call-parity at-the-money estimate if it is missing). Both legs need a real ask; a missing ask on either leg = NOT PRICEABLE.
- **Exit:** the close of session d + `league.horizon` (5), at the bid of the same two contracts. If a bid is missing or zero, the leg is valued at intrinsic value. No exit quote for the ticker that day = NOT SCORED. No "sell on double" in this replay (fixed 5-session hold).
- **Costs (always, from `paper_desk.trader`):** pay the ask in, receive the bid out, plus `slippage_spread_fraction` x (ask - bid) per share each way, plus `commission_per_contract` per leg per side, contract multiplier 100.
- **Return per strangle:** net profit after all costs / cash paid in.

**Score and bars:** weekly-block bootstrap of the mean net return per strangle (same resample for every set), alpha = `league.alpha` / number of variants (2).
- JUDGE PASSES: mean net return of SELECTED > 0 with lower bound > 0, AND SELECTED minus `all` > 0 with lower bound > 0, with at least `league.min_n` priceable selected strangles.
- EMPTY AFTER COSTS: mean net return of SELECTED <= 0. **Per emci's ruling this ends linking: stop, and fix the inputs (Finnhub talk, relationships, anchors). No layers added to rescue it.**
- UNDECIDED: fewer than `league.min_n` priceable selected strangles.
- PROMISING, NOT PROVEN: mean > 0 but the lower bound crosses 0.
Also reported: SELECTED minus `dumb_top` (does boost pick better days than plain volatility), the NO TRADE days' average return, win rate, median, average premium, share of the premium eaten by costs, coverage.

**Honest limits, said now:** overlapping 5-day holds on the same ticker are correlated (weekly blocks soften, do not remove it); EOD quotes are not tradable fills; the same-day close entry is slightly generous. If the result is thin or has low coverage it is reported as such.
