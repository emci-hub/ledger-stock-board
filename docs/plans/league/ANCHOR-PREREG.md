# Anchor-day direction + headline-type study (FROZEN 2026-12-14, before any run)
Cost rule (emci 2026-12-14): no Anthropic API spend. Everything reads stored data: `store/driver_lab/events/event_objects.parquet` (labels already made by the reader or by rules), `store/stocks/<T>.parquet` (open/high/low/close), `store/earnings`, `calendars/`. No new model calls. Measurement only; nothing wired.

## Signed dose and timing (rules, config `league.anchor`)
- Dose sign: tier `good` = +, `confirmed`/`watch` = -. Size = grade/10 (missing grade = `default_grade`). Unscheduled-type or unsigned items are counted but excluded from direction.
- Timing from filing date vs Day 0: Day 0 == filed date -> before the bell / intraday; Day 0 later than filed -> after the bell (effect lands on Day 0, the next session). `accepted` time is not in the label table, so before-bell vs intraday cannot be split (stated, not guessed).
- Tape (daily bars only; intraday is not stored): close location = (close-low)/(high-low) in thirds; gap = open/prior close-1; intraday = close/open-1; next-day gap = next open / Day 0 close-1.
## Direction test (b)
- Rows: events with a sign, a Day 0 bar, 2026 only (primary) and AI-race era (secondary, labelled).
- Targets (4, alpha split): abnormal Day 0 sign, gap sign, intraday sign, close in top vs bottom third (middle third excluded).
- Score: share of rows where sign(dose) matches the target. Bar = max(majority share of the target in the same rows, 0.5). Wilson interval; verdict GREEN lower bound > bar, RED upper bound < bar or point <= bar, YELLOW otherwise, THIN below `min_n`. Report accuracy by timing class.
## Headline-type study (c)
- Type = the reader/rule `category`. Per type: n, mean Day 0 move (x-normal), mean abs move, close-location mean, follow-through (share where days 1-5 moves continue the Day 0 sign), pre-event drift. n beside every average; thin flagged below `min_n_type`.
- Keyword types not in the store (e.g. "senators demand", "downgrade", "hearing") are listed as NOT STORED, never invented.
## Stacking
- Same ticker, 2+ signed events within `stack_window` sessions. Compare single vs stacked-same-direction vs stacked-mixed: mean signed move per dose, n each; sub-additivity ratio.
## Coverage
- Share of 2026 big-move days (abs abnormal move >= `big_x` x normal) within +-1 session of a stored anchor (event, earnings, macro date). Finnhub headline coverage = tickers with talk files / total (0 until the key lands).

# Amendment 1: keyword tagging + unified columns (FROZEN 2026-12-14 on emci's go, before any tagged count)
Cost rule: $0, no model calls. Input = stored Finnhub headlines `store/talk/finnhub_news/<T>.parquet` (about one year, 190 tickers). Rules live in `league.anchor.keywords` (10 types, regex, lower case) and were written before counting.
- Each headline may match several types. Per ticker-day-type counted once (headline count kept). Sign: +1 good, -1 bad, 0 binary (scheduled, direction unknown: hearing, earnings tonight). Binary rows are excluded from the direction test but count for coverage and feed size/stack columns as a binary flag.
- Timing from the headline timestamp in America/New_York: before 09:30 = before bell, 09:30-16:00 = intraday, after 16:00 = after bell (effect lands the next session); weekends/holidays roll to the next session. Day 0 = the session the effect lands on.
- Coverage gate (emci): measured on the same window for BEFORE (reader events + earnings + macro) and AFTER (adding tags): share of big-move days (>= `big_x` x normal, 2026 and inside the Finnhub window) within `near_sessions` of an anchor. If AFTER stays under 20%, direction head is parked and effort goes to size + the forward options test.
- New columns in one stock-day table (`league/anchor_columns.parquet`, not joined to any live model): `anchor_dose` (signed, own items), `anchor_binary_n`, `stack_dose` (cap * tanh(sum over `stack_window` sessions / cap)), `stack_n`, `spill_dose` (sourced edges only, edge treated both ways), `spill_dose_hyp` (all edges incl. unverified, hypothesis), `close_loc_proxy` (close-low)/(high-low) from daily bars and its lag-1, `range_pos_252` (position in the trailing 252-session range). Labelled PROXY: daily bars are not tape shape.
- Direction re-run uses the same targets, bars, Wilson bands and verdict rules as above, on (i) tags alone, (ii) reader events + tags, 2026 slice primary.
- Limits said now: headline keywords catch wording, not truth (a "downgrade" headline can be old news); a headline time is when the story ran, not when the event happened; Finnhub free history is about one year; the sign of "senators" and "lock-up" is a frozen prior (-1), tested here, not assumed.

# Amendment 2: selectivity + after-publication direction (FROZEN 2026-12-14, after the first tag run, so this is a NEW trial, labelled as such)
Why: the first tag run passed the frozen 20% coverage gate (5.2% -> 53.9%), but 49.8% of ALL ticker-days also had a tag nearby, so the tags are nearly everywhere and barely point at big moves. And the first direction GREEN (53.5% vs 50.3%) measured moves that may already have happened before the headline ran, and counted 7,761 rows that are only 5,503 distinct ticker-days. Both were flaws in Amendment 1's rules; this fixes them. The Amendment 1 numbers stay in the report as run.
- Coverage must be SELECTIVE: lift = share of big-move days with an anchor within `near_sessions` / share of all ticker-days with one. Direction stays alive only if lift >= `min_lift` (1.5, config `league.anchor.selectivity`). Same window, before and after tagging.
- One row per ticker-day: net sign = sign of the sum of that day's tag signs; net 0 (mixed) or binary only = excluded from direction.
- Direction measured only AFTER the headline is public, market-adjusted (stock minus SPY over the same span): headline before the open or after the close -> Day 0 open-to-close; headline during the session -> next session close-to-close (first clean span from daily bars). Also reported for every row: next-session close-to-close. Never the whole-day move or the gap for a before/intraday headline.
- Uncertainty: weekly-block bootstrap across dates (`bootstrap_reps`, seed from `league.bootstrap`), not Wilson on rows, because many tickers share a day. Alpha split across the signed types plus the pooled row (`selectivity.alpha_rows`).
- Per signed type results are reported with n; verdict rules as before (GREEN lower > bar, RED upper < bar or point <= bar, THIN below min_n distinct days).
- Gate (emci): GREEN pooled after-publication direction AND lift >= min_lift -> direction head stays; otherwise it parks and effort goes to size + the forward options test.

# Amendment 3: pillar-to-complex dose propagation (FROZEN 2026-12-14 on emci's structure-audit go; measurement only, nothing feeds a live number)
- Weights are measured per (pillar, name) pair from stored prices: on the pillar's big days (|abnormal move| >= `pillars.big_x` x its normal, AI-race era) the name's move, market-adjusted AND sector-adjusted (minus SMH), in the pillar's direction. A weight exists only if the same-direction share has Wilson lower bound > 0.5 with >= `pillars.min_days` big days; otherwise weight 0 and the pair is flagged "no measurable drag". Raw (market-only) weights are reported beside it for comparison and never used as the dose.
- Dose to name B from an anchor on pillar P = anchor sign x anchor size x capture(P,B) (median of B's sector-adjusted move per unit P move). Capture already carries the pillar's strength; it is NOT multiplied again. Binary anchors (earnings tonight, hearing) propagate an unsigned flag with |capture|. Timing is carried: the dose lands on the anchor's Day 0 (after-bell = next session).
- Pillars: the named list, those with at least `min_days` big days (ANT is thin and excluded, said so). Manual forward anchors live in `league.anchor.pillars.manual_anchors`, labelled manual, until a free earnings calendar is stored.
- Output: `prop_dose`, `prop_binary` columns beside the other anchor columns, plus tonight's dose table and the count of names reached. Never read by a live head.

# Amendment 4: leave-one-out sector adjustment (FROZEN 2026-12-14 before the run; fixes Amendment 3's NVDA flaw)
Why: Amendment 3 removed the SMH move, but SMH holds the pillar itself (NVDA, AVGO, MSFT), so the adjustment deleted part of the effect it was meant to measure (NVDA reached only 1 name). Rule now:
- Primary adjustment for name B on pillar P's big days = B's move minus the equal-weight mean of B's own LAYER PEERS excluding both P and B (layers from the day-cell table `layer`; at least `pillars.min_peers` = 3 peers, else fall back to SMH and say so in the `adjust_used` column). Leave-one-out by construction: the pillar never sits inside its own adjustment.
- Reported beside it: raw (market only) and the old SMH-adjusted capture, so the effect of the change is visible. Weight rule unchanged: Wilson lower bound of same-direction share > 0.5 on the PRIMARY adjustment with >= `min_days` big days, else weight 0 and flagged.
- Known limit, said now: peers also react to the pillar, so the peer adjustment can understate a real drag on same-layer names; the raw column shows the upper bound.
- Roles (rule, config `pillars.roles`): complex hub = reaches >= `hub_min_names` names on the primary adjustment; cluster driver = `cluster_min_names` to hub_min-1; watch = fewer; thin history = fewer than `min_days` big days (ANT). Roles come from the measurement; the named list is not trusted.

# Amendment 5: one joined row, heads read it (FROZEN 2026-12-14; dial `league.join_columns.enabled`, default OFF)
- The anchor columns (anchor_dose, anchor_binary_n, stack_dose, stack_n, spill_dose, prop_dose, prop_binary, close_loc_proxy_lag1, range_pos_252) are joined onto the day-cell table by ticker-date, built from the AI-race start. `tag_missing` = 1 on dates before the Finnhub headlines begin (missing is flagged, never guessed; reader-event columns have the full history).
- Excluded as non-causal or hypothesis: same-day `close_loc_proxy` (an outcome-time value), `spill_dose_hyp`, `spill_binary_n_hyp`. A test asserts every joined column is read by the feature set, and no excluded column is.
- Plumbing only. No league re-run is a result; scoring against baselines waits for emci's go.
