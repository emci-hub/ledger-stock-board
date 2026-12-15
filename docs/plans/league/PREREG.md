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

---
# Amendment 1 (2026-12-14, written AFTER the direction table was seen, BEFORE any size or trust result)
emci's architecture: three questions, not one. The direction table (above) came out at no skill. This amendment adds the other two, scored in the same no-peek replay. Disclosure: the questions were chosen after seeing that direction fails, so they count as 2 more tests (alpha is split across both tables, `league.alpha_families`).

## SIZE (the question we expect to be strong)
- Truth: `big` = |y| above the `league.size.quantile` quantile of the TRAINING rows' |y| (re-estimated at each refit, never from future rows).
- Engines: base_rate (share big in training), recent_vol (logistic on the table's own recent-move column only: plain volatility persistence), ridge, boost, counted (share big in the same event cell, abstains when thin).
- Bar: Brier skill over base_rate (same bootstrap, same Bonferroni). Extra honest bar: skill over recent_vol. An engine that only matches recent_vol adds nothing from our event work: reported as "adds over recent volatility: no".
- Also: rank correlation with |y|, and the hit share in the top `league.size.top_frac` of scores vs the base share.

## TRUST (meta-label)
- Truth: the direction engine's lean (`league.trust.lean`: P(up) above or below its own base rate) turned out right.
- Meta engine: logistic on the table's features plus the lean strength, trained only on EARLIER out-of-sample leans whose outcomes were over (same horizon embargo). Needs `league.trust.min_meta_rows` of history first; rows before that are not scored.
- Bar: the lean's own strength (own_confidence) is the benchmark. Meta must have AUC lower bound > 0.5 AND beat own_confidence's AUC (bootstrap lower bound of the difference > 0). Also the hit-rate of the top `top_frac` by trust minus the overall hit-rate.

## Same rules
Verdicts GREEN/YELLOW/RED/UNDECIDED as above, alpha = `alpha` / (`alpha_families` x engines compared). One run each. Changing any setting after seeing a score = a new dated trial.
Not in this step: the options judge (expected move vs IV), CALL/PUT/STRANGLE/NO TRADE, any blend/gate/funnel, any wiring.

---
# Amendment 2 (2026-12-14, emci's Unify Instruction; written BEFORE the final size result)
Disclosure: a first version of the SIZE run (Amendment 1 engines, benchmark = recent volatility only) was started on the PC before emci's baselines arrived and could not be stopped from here. If its output is read before the final run, it is treated as a draft: no setting below was chosen from it. The OFFICIAL size result is the run of the commit that carries this amendment.

- **Dumb volatility baseline** (emci's bar). SIZE adds two engines using only the table's own columns: `iv_pct` (IV percentile + its missing flag) and `dumb_vol` (recent realized volatility + IV percentile together). `league.size.bench` = `dumb_vol`: "adds over the dumb baseline" is judged against it (lower bound of the skill difference > 0 at alpha). recent_vol stays as a third baseline.
- **Calibration per engine**: equal-count bins (`paper_desk.models.calibration_bins`), mean predicted vs actual rate, summarised as ECE. Reported for direction and size.
- **Coverage per engine**: share of days an engine speaks (100% except counted).
- **Sniper check** (for the counted engine, direction AND size): graded ONLY on the days it spoke, skill vs the base rate on those same days, weekly-block bootstrap, alpha = `alpha` / `alpha_families`. Verdict: SNIPER WINS (lower bound > 0 with `min_n` calls) / NO EDGE ON ITS CALLS / UNDECIDED / NO CALLS. Direction also reports its lean hit rate vs the base rate's lean on the same days. A sniper win means "rare-event trigger", never a general engine.
- **20-day**: not scored. The day-cell table carries only the 5-day outcome; a 20-day label needs a table rebuild (Later). No new data.
- Counted as 3 more tests (iv_pct, dumb_vol compared; sniper), alpha handled as above.
