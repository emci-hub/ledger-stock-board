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

## Amendment 3 (dated 2026-12-18, written BEFORE any arm, parity or diagnostic result): size arms A-E, universe, leak rules
Requested by emci 2026-12-16 (steps 2-4) and 2026-12-17 (lock 3, audit approval). Code `crowd_data/league_arms.py`, tasks `league_run.py --task arms-list | arms | parity`, config `league.arms`. Measurement only, paper only, $0.

**Supersedes D2.** The universe is the frozen AI-only list `calendars/universe_ai.csv` (39 names, one source and retrieval date per name; CBRS pending). Names with fewer than 60 sessions before the test start are shown on the board and kept out of this model (listed in every report). The 93-name run of PR 86 stays as the old record.

**Windows.** Confirmatory = 2025-01-02 to 2025-12-31. 2026 is "seen" (read on 2026-12-14) and reported as descriptive only; nothing is tuned on it.

**Same everything except the columns.** Each arm is one column set of the same as-of table, the same histogram booster (`impl: hist`), refit every 5 sessions, expanding window, 5-session embargo, big = |y| above the training rows' 0.75 quantile. The dumb volatility baseline and the base rate are fitted in every arm.

**Arms (lists are computed by rule and hashed; the hash is frozen in config `league.arms.frozen_hash` after `--task arms-list` prints them and BEFORE any fit; a changed list is a new dated trial, the run refuses):**
- A full: every numeric column except meta, hindsight regime blocks (`storm`, `bad_x_storm`, COVID, RATE_SHOCK, TARIFF_WAR: named after the fact), and dead columns (all blank, or one single value, over the whole table; listed in the report). A column blank only in the early years (headlines before Dec 2025) stays: the booster holds an all-blank training column constant in each refit, so it cannot leak. First draft of this rule used pre-window values and wrongly dropped headline and bad-news columns; corrected 2026-12-18 before any fit.
- B vol-only: recent_move_x, prevol20, volume_x, iv_pct, iv_missing, beta_smh, momentum20, semis_up.
- C = B + calendar: to_next_earn, since_last, filing_burst, fil_have.
- D = A minus news/reader columns: good_p, bad_p, net_dose, stack_dose, stack_n, pool pressures (p_*, prop_*), headline and analyst columns (talk_*, buy_pct, reco_missing, news_*_lag1), tags, and their interactions (net_x_*, good_x_calm, bad_x_*).
- E = A minus the full-history cellx columns: spill, spill_x_fear, spill_dose, chain_step, chain_recent, cone_p50_d5, cone_missing.

**Pass rules (2025 only).** Gain = paired Brier skill gain of A over the other arm, SE_other minus SE_A summed over the same rows, divided by the base-rate SE. Lower bound from a weekly block bootstrap (2000 resamples, seed 20261214) at alpha_each = 0.05 / 4 comparisons (A vs B, C, D, E; Bonferroni).
- Size adds value: A beats B AND A beats C (lower bound > 0).
- Because E exists to catch leakage: the size verdict also reports whether E beats B; if A passes but E does not, the verdict reads "size signal depends on full-history cellx columns, not accepted".
- News adds value: A beats D. Headlines exist only from December 2025, so 2025 is mostly blank for them; the 2026 version is exploratory and labelled "seen".
- Block length sensitivity 1, 2, 4 and 8 weeks is reported; the verdict uses 1 week.
- Direction stays 50/50 regardless. No arm leans any call.

**Leak rules.** (1) Leak screen before any fit: a column whose single-column AUC for "big" is at least 0.85, or whose rank correlation with |y| or y is at least 0.95, fails the run. A unit test builds a poison column from the answer and requires it to fail. (2) Unknown stays unknown: a value whose own `*_missing` flag says missing is NaN for the histogram booster, never 0. (3) The checkpoint key hashes every value of the feature matrix and the git commit; saved sections are never reused across a changed table or code, and a test requires resume == fresh. The verdict run starts with empty sections.

**Diagnostics (no pass or fail, report only).** Within-date AUC; skill against the same-date realized big share; Murphy decomposition; ex-earnings slice (no earnings within the horizon); constant universe (listed before 2025-01-01); big share per half-year; one row per ticker-day with no gaps against the trading calendar. GAP: the SMH-adjusted label is not in the table, so it is not computed here.

**Booster parity (D1).** On 20 refit sections spread evenly over the window, fit the exact and the histogram booster on the same training rows and compare predictions on that section: mean correlation at least 0.98 and the pooled Brier difference no larger than 0.002 in absolute value. Pass = the live app may switch to the histogram booster. Fail = live keeps the exact booster and every blind result is labelled "hist proxy". The parity numbers are reported before anything switches. Nothing live is switched by this amendment.

**Parked (stop new work, keep code), with the evidence line from the 2026-12-16 results.** Direction heads (AUC 0.498, RED), trust meta (nothing), counted sniper (no edge, spoke on 2.8% of days), door percentages (no class GREEN), timeline trials 2-4 (all RED), magnitude (RED), spill and edge features (0 edges survive SMH removal), put/call (no source: columns 100% missing, dropped) and paper-vs-talk. Direction stays 50/50 until an anchor-day test earns a lean.

**Frozen lists (2026-12-18, before any fit).** `arms-list` on the PC at commit 1fe61de printed hash 709f5bb3ddc81c55: A 72, B 8, C 11, D 40, E 66 columns on the as-of table (96 names, 36 after the thin-name rule; ANT, SNDK, CRWV thin). Dropped as dead (blank or constant everywhere): fil_have, layer_ai_software, layer_analog_semis, p_OTHER, paper_vs_talk, pcr, spill_dose, vol_have. Dropped as hindsight: COVID, RATE_SHOCK, TARIFF_WAR, bad_x_storm, storm. The full lists are in `arm_lists.md` on the PC and in config hash form here; the leak screen passed on all 72 columns. The verdict run refuses to start if the lists differ from this hash.

**Parity record (2026-12-18).** Run 1 used every numeric column of the table (85, including the 13 the arms drop as hindsight or dead) and took about 3 minutes: mean correlation 0.9803 (min 0.9339), pooled Brier difference hist minus exact +0.00060, so it passed the D1 thresholds only just. Because the verdict run uses arm A's 72 columns, run 1 does not answer the D1 question for the model that is actually scored. The registered parity is therefore the re-run on arm A's 72 columns (code: `parity(..., cols=arm A)`), same 20 sections, same thresholds. That re-run, whatever it shows, replaces run 1 and is the number reported. Both are kept in the log. The exact booster fills a missing value with 0 and the histogram booster keeps it unknown, so parity measures the live switch as it would really happen (the exact live model versus the histogram model with unknowns kept), not only the tree algorithm.

**Ruling 2026-12-18 (emci, after the arms and parity results, stated here so nothing is hidden): the scored model is arm E.** The full-history cellx columns (spill, spill_x_fear, spill_dose, chain_step, chain_recent, cone_p50_d5, cone_missing) are out of the frozen blind feature list. This does not change the frozen lists or hash (E was registered), but it is a choice made after seeing that A did not beat E (gain -0.0002, lower -0.0016 in 2025) and that E beat B. What the code now does: `league.arms.scored: E` and `league.blind.use_scored_arm: true`; the `blind` task reads only arm E's 66 columns and prints them. The arms report adds two comparisons that were NOT in the original four, written after seeing A's results: E vs B and E vs C on 2025 (same alpha_each as the registered four, same bootstrap) so the scored model carries its own pass or fail. They are labelled "added after A's result" in every report. Live booster: exact stays live (emci 2026-12-18, parity passed thin: correlation 0.9804, Brier +0.00057).
