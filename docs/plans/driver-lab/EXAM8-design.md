# Exam 8 design: cascade A/B (emci 18:31Z, frozen before exam 7 results)

One fresh filing set, two arms, no tuning on the set. 20+ real bad minimum, borderline oversampled. Small samples are
plumbing checks only, never pass/fail.
- **Arm A:** the best single strategy from exams 5-7 (chosen by the exam 7 judging rules, named before exam 8 runs).
- **Arm B: cascade.** Stage 1 wide net (recall mode) -> stage 2 certifier (precision mode: re-reads source + stage-1
  rationale, veto clauses for exits with a named successor / sold or exited businesses / known settlements) -> three
  tiers: CONFIRMED event / WATCH / CLEAN.
- Evidence quote required on CONFIRMED (verbatim in the text, checked by code); none = no confirmation.
- Deterministic pre-filters for safe shapes code can check, before any AI judgement.
- Confidence calibrated against labelled outcomes; two thresholds with the watch band between.
- **Pre-registered success bars (Arm B):** CONFIRMED precision >= 90%; CONFIRMED + WATCH recall >= 90%; WATCH <= 30% of
  flags; buried catches preserved (not below Arm A); cost per 1,000 reported.
- Use: CONFIRMED trains at full weight; WATCH at light weight or held out, and feeds the human spot-check queue.
- Cost ruling: precision is bought with recall because false labels poison training data; a miss loses one event.

Decision rules (emci): if exam 7 passes both bars, adopt it and run exam 8 as confirmation the cascade does not beat
it. If exam 7 only slides the dial, no more threshold tuning: the cascade is the main path. If the cascade's CONFIRMED
precision holds >= 90% while WATCH rescues the missed borderline without importing false alarms at full weight,
labelling reliability is solved as tiering and phase 1 can lock the schema. If all fail, earnings filings leave the
bad-news class (fallback).
