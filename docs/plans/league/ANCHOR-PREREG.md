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
