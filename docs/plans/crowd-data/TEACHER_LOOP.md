# Teacher loop (emci's "newbie + textbook + AI teacher", 2026-12-09)

A round-by-round coaching process. It is **not** an autonomous self-changing loop: a person flips every dial.

1. **Train.** emci runs `train.py`. It writes the reports, appends one row to `reports/trial_log.csv` (every attempt counts), and fills the facts in `reports/coach_report.md`.
2. **Coach.** emci pastes `coach_report.md` (plus `model_suite.md` if the suite is on). Claude writes the four plain sections: what worked and why it might be real, what failed and why, a luck check (how many tries so far, and would the best row survive that many coin flips?), and **one** change for the next round.
3. **One change per round.** The change ships behind a config dial, default off, in its own PR, with a line saying what result would prove it wrong. emci merges and flips it.
4. **Repeat.** Compare against the previous round's report. A change that doesn't beat the old settings on unseen years gets switched back off.
5. **The holdout is opened once, at the very end** (Phase 4). Nothing in the loop reads it before then.

Guards against fooling ourselves:
- The trial log counts tries. More tries means a higher bar: the coach says so in the luck check.
- Thin rows (under `data_check.strict.min_test_trades`) never headline in the facts.
- The model suite judges with Brier/ECE on walk-forward years, not with the best-looking expectancy.
- Strategies stay Claude-proposed (cp_) until emci's own a–g turn up. The coach says which ones it is judging.
