# Options-trader review: recommendations 1, 4, 5 (plus the settings-id fix)

Source of truth: the review doc "Crowd Signal: options-trader review and recommendations" (2026-12-10,
https://claude.ai/artifact/J5kQ9Cy7nv5XQhYANP7AMv). Recs 2 and 3 shipped in PR 65. emci asked for "everything,
plan and assess so there's no drift". Every chunk lists the review line it answers and the check that proves it.

Rules for every chunk: a changed number ships behind a dial, **default off**. Missing input = null, never 0.
Same error twice in one chunk = stop and log it in HANDOFF.md. Fast check: `python crowd-data/check.py` (3.11),
and `npm test` when site files change.

## Order and why
A first (small bug; every later report's id depends on it). B next (the main learning change). C then (more
data for B and the ETFs). D last (display only, reads what C and the quote already carry).

## Chunk A [Opus]: settings id counts config.local.yaml
- **Review / round 4:** the trial id ignored dials, so round 3 and round 4 looked like the same settings.
- **In scope:** `trial_settings(cfg)` hashes every result-changing section (list in config `trial_settings`),
  skipping `signals.push`.
- **Assess:** flipping a dial in a local copy changes the id; changing the push target does not (test).
- **Files:** `crowd_data/train_baseline.py`, `config.yaml`, `tests/test_move_model.py`.

## Chunk B [Opus]: split brain (rec 1, dial `move_model`)
- **Review line:** "Forecast the stock move, then price the option ... label = did the stock move more than the
  option's implied move over 5, 10, 20 days ... the option part becomes arithmetic."
- **In scope:** one row per ticker-day with a chain: z = ln(S[t+H]/S[t]) / (ATM IV x sqrt(H/252)) for H in
  config horizons. Pooled model (centre + spread + training residual shape). Each rule-signal ticket priced at
  its check-in day with Black-Scholes at the same IV, minus haircut and fee. Walk-forward, judged against counted
  odds with Brier and AUC. `reports/move_model.md`. **Report only**: tickets keep counted odds.
- **Not in scope:** wiring it into live tickets (only after it beats counted by `min_brier_skill` and emci says go).
- **Assess:** z matches the hand formula; no look-ahead (future prices changed, past rows equal); Black-Scholes
  matches textbook values; model finds a planted pattern; report has counted vs split-brain rows.
- **Files:** `crowd_data/move_model.py`, `crowd_data/pricing.py`, `train.py`, `config.yaml`,
  `config.local.example.yaml`, `tests/test_move_model.py`.

## Chunk C [Opus]: QQQ/IWM refill (rec 4)
- **Review line:** "Check the full Dolt clone first ... then add ThetaData free (EOD options, about one year back,
  20 req/min) ... and start saving our own daily chain snapshot."
- **In scope:** `fetch.py freshness` (newest quote per ticker and source, STALE / MISSING). `fetch.py thetadata`
  adapter for the free Theta Terminal (v3 EOD endpoint; bid/ask; IV solved from the mid because free EOD has
  none). **Dial:** models read it only when `thetadata_options` is added to `options_schema_source_priority`.
- **Not in scope:** Alpaca. Its free feed is "indicative" (not real OPRA quotes) and has no historical bid/ask,
  which the labels need. Moved to Later. Own daily snapshot: the ThetaData pull run daily is that snapshot.
- **Assess:** adapter asks with expiration=*, max_dte, strike_range; IV round-trips; empty answer = skipped;
  not read until listed; freshness flags a stale and a missing ticker.
- **Files:** `crowd_data/sources/thetadata_options.py`, `crowd_data/clean_options.py`, `fetch.py`, `config.yaml`,
  `tests/test_thetadata_freshness.py`.

## Chunk D [Sonnet]: trader ticket (rec 5, dial `signals.trader_ticket`)
- **Review line:** "Delta, theta in dollars per day, vega, expected move from the straddle (± $ and %), open
  interest and volume, spread badge (green under 5%, amber 5-10%, red over 10%)."
- **In scope:** `checker.trader()` on the stored quote + IV; block `checker.trader` on CALL/PUT tickets only when
  the dial is on; /signals "Trader's view" tiles with plain words and ⓘ tips in `public/glossary.js` (PR 66
  pattern); says whether breakeven sits inside the expected range. Samples carry the block for the preview.
- **Note:** expected move uses the ATM IV (1 standard deviation), not the straddle price: the straddle needs both
  legs quoted at one strike, which DoltHub often lacks. Same number in practice; said in the tip.
- **Not in scope:** earnings / ex-dividend calendar on the card (review "UX gaps"; Later).
- **Assess:** greeks match the pricing module; badge follows config cuts; missing IV gives nulls; dial off = no
  block; page draws nothing when the block is absent; screenshot at phone width.
- **Files:** `crowd_data/core/checker.py`, `crowd_data/core/specialists.py`, `public/signals.js`,
  `public/glossary.js`, `scripts/makeCrowdSignalSamples.js`, `data/crowd-signal-samples.json`, `config.yaml`,
  `tests/test_trader_ticket.py`.
