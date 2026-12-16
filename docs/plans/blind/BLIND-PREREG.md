# Blind walk-forward over 2025-2026 (frozen 2026-12-15, BEFORE any result)
Requested by emci 2026-12-15: the core training does not wait for anything live. The app pretends it does not know the future, guesses each session using only what existed that morning, then learns from the actual close, session by session, through the whole period. Measurement only, paper only, $0 Anthropic API.

## Rules (all values live in config `league.blind`, none in code)
- Test window: `league.blind.start` (2025-01-02) to the newest row with a known outcome. Earlier rows (table starts 2022-11-30) are training only.
- Same engines, same refit rule, same horizon embargo as PREREG.md: a test session may train only on rows whose 5-session outcome ended before it (date index <= session minus horizon). Poison test already covers it; the blind task is re-tested.
- Heads: DIRECTION (stays 50/50 until a lean is earned), SIZE (main), TRUST (meta on earlier out-of-sample leans). Same bars as PREREG/Amendment 1-2; alpha split as before.
- Reported per calendar year and per half-year as well as pooled, so a result that exists only in one year is visible. Slices are descriptive; verdicts come from the pooled window only (no slice-picking).
- Feature availability audit per year: share of rows where each news/talk/reader/IV column is missing. Missing is flagged, never filled. Known gap: stored Finnhub headlines start 2025-12-16, so every headline-derived column is missing for 2025. Those columns are not imputed; the report says which heads ran with them missing.
- No tuning after seeing a score. Any change to a setting after a result is a new dated trial.

## Not in this file
Both-doors calibration, per-type decay, pillar dose and stacking replays: BLIND-PREREG Amendment 1 (written before those run). Options judge on 2025-26: Amendment 2.

## Amendment 1 (frozen 2026-12-15, BEFORE any door result): blind both-doors calibration
- Code `crowd_data/league_doors.py`, CLI `league_run.py --task doors`, config `league.blind_doors` (every number there).
- Event classes: earnings (store/earnings) and 8-K item classes from store/filings (results 2.02; deals 1.01/2.01; leader change 5.02; distress 1.03/2.04/2.06/3.01/4.02; other 7.01/8.01). Landing = first session the event is public at the open (same rule as event_decay). Move = market-adjusted (vs SPY) close-to-close % on the landing session.
- For each event landing on or after `start`: door chance = share of strictly earlier same-class events (all names pooled) that closed up; expected move each way = mean of earlier up / down moves; needs `min_prior` earlier events or no door is stated.
- Calibration toward 50/50: stated chance = 0.5 + k (raw - 0.5). k = `k_default` until `k_min_rows` strictly earlier scored events exist, then least squares through the origin on those events only, clipped 0..1. Never fitted on the event being graded or later ones.
- Score: Brier of the stated chance vs a coin (0.25), skill = 1 - Brier/0.25, lower 90% from a weekly block bootstrap of the paired loss difference. GREEN lower > 0; YELLOW mean > 0 but lower <= 0; RED mean <= 0. A class under `min_n` scored events: "too few, no verdict". Also: reliability table, expected-move error vs a naive same-size guess, middle-half coverage.
- Headline-type doors (Finnhub keyword tags) cannot be blind-scored over 2025: stored headlines start 2025-12-16. They stay "too few" until Alpaca history lands (B5) or forward days accrue.
