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
