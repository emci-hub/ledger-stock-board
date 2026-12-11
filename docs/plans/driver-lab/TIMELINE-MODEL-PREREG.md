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

## Amendment 1 (2026-12-11, same hour, still BEFORE any result): emci spec + coordinator rules
- **Purge/embargo:** 20 trading days dropped at the train/test boundary and before every walk-forward quarter (labels look 5 and 20 sessions ahead).
- **Error bands and the luck bar** use a block bootstrap by calendar week (2,000 resamples), not i.i.d. days. GREEN needs: model log loss beats coin, base rate and counted odds on the point estimate, AND the weekly-bootstrap 95% interval for (model minus counted odds) log loss lies below 0, AND the confident-day hit-rate bootstrap band (same weeks) excludes 50% with at least 30 confident days. YELLOW and RED as before (point estimates).
- **Decay:** our measured per-pool decay (config `timelines.decay_days`, step-0 measurements) is primary. emci's priors (good news ~2 sessions, bad news ~5) are the fallback only for pools with no measured value.
- **Repeat novelty:** a second event in the same ticker and pool within 5 sessions of the previous one counts at weight **0.2** (frozen here).
- **Earnings surprise enters once:** the raw surprise feature is set to 0 (and flagged) when a good-results event (the tag that already uses the surprise) is within the last 10 sessions of that ticker.
- **IV percentile** enters as a value plus a missing flag (0 when missing, never imputed); the flag carries the information.
- **Paper-vs-talk slot:** column exists, empty, not in the model until the paper/talk tag is built.
- Predictions also reported for the 20-session horizon (not gated).

## Amendment 2 (2026-12-11, before any result): poison / antidote framing (emci)
- Bad event dose = grade x decay (poison); stacked poison saturates (0.56 rule, same cap as timelines); a good event is an antidote that cancels net pressure; both present = a fight; quiet = poison fully faded.
- Adds ONE feature: `net_dose` = good pressure minus bad pressure per day (sign level, not pooled down). Nothing else changes; bars unchanged.

## Amendment 3 (2026-12-11): regime blocks (emci). Written after the FIRST PC run of the base model was started and before its score was read by Claude; disclosed here.
- The base model above (amendments 1-2) is trial 1 and keeps its bars unchanged. Regime reporting below is added on top of it and does not change its rating.
- **Blocks (dated start, end by a rule written now, no hindsight):** COVID start 2020-02-20; rate shock start 2022-01-03; tariff war start 2025-04-03; AI race start 2022-11-30 (open, the primary era). Each closed block ends at the first session when SPY closes within 5% of its highest close in the 20 sessions before the start, or after the session cap (COVID 120, rate shock 250, tariff war 120), whichever comes first. Blocks may overlap; the AI race is the era filter, not a covariate.
- **Covariate rule:** a block flag enters the model only if the training span has at least 60 flagged sessions for it. Otherwise it is reported, not modelled (in the AI era that means probably none: COVID is pre-race, rate shock and tariff war have little or no AI-era training span). Stated plainly on the page.
- **Reporting on the unchanged test span:** model, coin, base rate and counted odds log loss (a) with all test days, (b) in block days only, (c) excluding block days (the sensitivity check), each with the weekly block-bootstrap interval for model minus counted odds.
- **Chart:** blocks shade a strip along the top of each ticker chart; the colour map gets row 8c: GREEN if the model beats the coin flip AND counted odds with and without block days; YELLOW if it holds in one view only or a view has too few days (< 100); RED if it fails the coin flip in both, or the blocks cannot be built.
- No probability is a certainty; outputs stay probability of direction plus a size estimate with bands.

## Amendment 4 (2026-12-11): block end rule fixed after the first regime run showed it ended blocks in 2 to 7 days
- The rule as written in amendment 3 ("first session within 5% of the pre-start peak") is satisfied on day 2, because the benchmark starts at the peak. That ended COVID after 2 days, rate shock after 2, tariff war after 7, so the first regime views (8c, run at 4196836) are void and not a trial of the model.
- Corrected rule, same intent: recovery only counts AFTER the benchmark has first closed more than 5% below that peak; otherwise the session cap ends the block. Starts, caps and the covariate rule are unchanged. The base-model score (RED, no regime) was computed before this and does not depend on the end rule except through the tariff-war covariate; the regime run is repeated once at the fixed rule and reported with both versions disclosed.

## Trial 2 (2026-12-11): the emotion layer. Written BEFORE any trial-2 result. Trial 1 (RED) is not re-tuned and its score stays as reported.
Thesis (emci): the stock moves on feelings about events, not numbers alone. The mood gauge adds, per ticker-day, only data we already hold ($0):
- **Fear:** IV percentile (prior sessions only), IV run-up into the next earnings (IV now over IV 10 sessions ago, only when earnings are within 10 sessions), put/call volume ratio from our stored option rows (put volume over call volume, log), each with a missing flag (0 when missing, never imputed).
- **Attention:** abnormal volume (already in trial 1) and filing bursts (count of the ticker's SEC filings in the last 5 sessions).
- **Storm:** any regime block active (flag; enters only with 60+ training sessions, as before).
- **Sector mood:** SMH trend and SMH minus SPY 20-day (already in trial 1).
- **Novelty:** 1 when the latest event in the last 5 sessions is the first of its pool for that ticker, 0 otherwise.
- **Interactions (frozen list):** bad_p x fear (bad news when fear is already high), good_p x (1 - fear) (good news when complacent), net_dose x fear, bad_p x storm, net_dose x sector trend. Fear for interactions = IV percentile, 0.5 when missing (so a missing IV neither adds nor removes pressure).
- **Not available, parked RED:** crowd bullish %, analyst Buy %, sentiment momentum, paper-vs-talk (empty slot).
- **Same split, 20-session embargo, quarterly refit, weekly block bootstrap, same settings as trial 1** (C, ridge, pool penalty unchanged).
- **Bars:** quick test on NVDA, AMD, SMCI first. RED = does not beat a coin flip on log loss, or does not beat trial 1's log loss on the same rows: parked, no full run. If the quick test is not RED, run the full test once. GREEN = the trial 1 GREEN bars AND beats trial 1 log loss. YELLOW otherwise. A RED or YELLOW result stays on the map as reported.
- A 2025+ test span has been looked at by trial 1; that is disclosed. Trial 2 is therefore a second look at the same days and carries that caveat on the page.

## Trial 3 (2026-12-11): talk and analyst layer. Registered BEFORE any talk data exists; not run until the Finnhub cache is filled.
- Features (frozen): headlines in the last 3 sessions (`talk_n`), headlines on days with no SEC filing that day or the day before (`talk_only`, paper vs talk), `talk_missing` (1 outside the span the cache reaches), analyst Buy % from Finnhub recommendation trends with a 31-day lag (`buy_pct`) and `reco_missing`. Missing = 0 plus the flag, never imputed.
- Trial 2's mood terms and interactions stay; only these five columns are added. Same split, embargo, settings and bars. Dial `timeline_model.mood.talk` (off).
- It must beat trial 2's log loss on the same quick-test rows to avoid RED (parked, no full run). Headline history is only about one year, so only the last stretch of the 2025+ test span carries the feature; the page says so. ApeWisdom (forward-only) cannot enter any test until it has months of history; StockTwits and MarketAux stay parked (terms and free-plan size).
