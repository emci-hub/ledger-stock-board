# League table pre-registration (frozen 2026-12-14, BEFORE any result)
Measurement only. No live number changes. Any change to a rule below after seeing a score = a new dated trial, never an edit.

## Question
Which of our engines, each on its own, predicts the 5-session outcome better than the plain base rate, and which ones just repeat another?

## Data and outcome
- Table: the prepared day-cell table already on emci's PC (`paper/day_cells_table.parquet`). No new pulls, no AI, no spend.
- Outcome `y`: forward 5-session abnormal move in "x-normal" units (the table's own label). Direction = `y > 0`; size = `y`.
- Test window: first session of 2026 to the newest row whose `y` is known. (`league.start` in config.)

## No peeking (the walk-forward rule)
- For a test session `d`, an engine may train only on rows with date <= `d` minus 5 sessions. Their `y` already ended before `d`. (Horizon embargo: `y` looks 5 sessions ahead.)
- The window expands as the year goes on, so every engine keeps learning. Refit every 5 sessions (`league.refit_every`).
- Feature values for `d` are the table's own values for `d`. A test poisons all `y` after `d` and demands identical predictions.

## Engines in this table
| id | what it is | trained on |
|---|---|---|
| base_rate | share of up days in the training rows (the bar to beat) | past rows |
| ridge | the paper desk's seed logistic spec (same spec as `paper_desk.models`, refit rolling) | past rows |
| boost | the paper desk's boosting spec, refit rolling | past rows |
| counted | Event Desk style: up-rate of past cases with the same event key (`last_key`); needs >= `min_cell_n` past cases, else it abstains and falls back to base rate | past rows |
Cannot be replayed (no stored history, so forward-only): watchlist grade, face-card lit-driver count, old Crowd Signal specialists (graded on option P&L, not this outcome), options check (a gate, tested in the blend/gate/funnel step).

## Score (same rows for every engine)
- Brier skill vs base_rate: `1 - Brier(engine) / Brier(base_rate)`. Positive = better than the base rate.
- AUC of P(up) vs the real direction; rank correlation (Spearman) of P(up) with `y`.
- Confident-call hit rate: calls when P(up) >= `paper_desk.trader.p_call` or <= `p_put`, share right, and how many calls.
- Counted also reports Brier skill on its non-abstain rows only, and coverage.
- 90% CI from a weekly-block bootstrap (resample whole calendar weeks, `league.bootstrap`), same resample for every engine.

## Verdicts (bars frozen here, read from config)
- Under `league.min_n` scored rows: UNDECIDED.
- GREEN: Brier-skill CI lower bound > 0 at alpha = 0.05 / (number of engines compared), and AUC lower bound > 0.5.
- YELLOW: Brier skill > 0 but CI crosses 0.
- RED: Brier skill <= 0 with enough rows.
- Ranking = Brier skill, high to low; a RED or UNDECIDED engine is never promoted by ranking above the base rate.

## Overlap (reported, nothing dropped yet)
- Correlation of P(up) between every engine pair, and the share of confident calls where two engines agree.
- Rule for the next step (not run here): drop an engine if its skill <= pair-correlation x the other engine's skill (blend-math rule) and the other is ranked higher.

## What this step does NOT do
No blend, gate, funnel, no wiring into any screen. Those need emci's yes after he sees this table.
