# Pre-registration: the one retest (Constitution rule 12)
Frozen in `crowd-data/config.yaml` `paper_desk.retest` and `paper_desk.models` before any result exists. Changing a number after seeing a score is a new trial, not this one.

- **What is tested:** the frozen seed models (`seed_ridge`, `shadow_boost`; `shadow_counted` is the base-rate yardstick) trained once on rows up to 2025-11-30.
- **On what:** the locked holdout 2025-12-01 to 2026-11-30, read exactly once, on or after **2027-01-08** (the code refuses earlier and refuses a second run; the result file is final).
- **Question:** is P(up) for the forward 5-session abnormal move better than always saying the base rate?
- **Pass bars (all three):** Brier skill vs the base rate above 0; AUC at least 0.52; the 5th percentile of a weekly block bootstrap (2,000 resamples, fixed seed) of the Brier skill above 0.
- **Verdict:** PASS if any real model (not the base-rate yardstick) passes. Otherwise **FAIL = parked**: the unified engine is parked and nothing is retuned.
- **Not done, by rule:** no exam loops, no tuning on holdout or test data, no new layers for this test, no real money.
- **What this retest does NOT decide:** whether the paper trades make money. That is judged only by the live paper ledger: promotion needs 50+ closed paper trades and 4+ weeks (C5).
- **Run:** `python crowd-data\paper_desk_day.py --retest <day-cell table parquet>` on the PC.
