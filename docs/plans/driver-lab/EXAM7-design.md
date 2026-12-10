# Exam 7 design (written 2026-12-10 ~11:27 CST, BEFORE exam 6 results were seen)

Source: emci 18:25Z. Used ONLY if exam 6 (two-stage threshold dial) misses the precision bar. If exam 6 fails,
the threshold dial is NOT re-tuned; the architecture changes as below.

1. **Stage 1 flagger unchanged.** Its 100% recall (exam 5) is the asset; it flags, stage 2 decides.
2. **Critic pass on positives only.** A second call re-reads the source text plus stage 1's rationale in a defence
   role, with explicit veto clauses for the three named false-alarm classes: officer exit with a successor named,
   loss from a business the company chose to sell or exit, step in an already-known case or settlement.
   Different prompt role; a smaller model if it is cheaper and passes.
3. **Evidence quote required.** Every surviving flag quotes the exact sentence carrying the surprise negative; code
   checks the quote appears verbatim in the text sent. No quotable sentence = auto-downgrade to watch tier.
4. **Deterministic pre-filters.** Safe shapes checkable by code (e.g. successor named in the same 5.02 text) are
   vetoed before any model judgement, with the rule and hit logged.
5. **Confidence calibration.** On labelled exam data, check whether stated confidence matches hit rate (e.g. 0.9 flags
   right ~90%). Recalibrate or drop the number. Two thresholds with an abstain / watch band between them.
6. **Per-class precision** reported every exam (by category and earnings vs non-earnings), not one blended number;
   critic clauses target the classes that bleed.
7. **Human ceiling check.** Double-label the borderline band (emci spot-check + the hand labeller). If human agreement
   is about 80%, the 75% precision bar sits near the ceiling and the doc says so.
8. **Sample discipline.** Fresh filings, 20+ real bad minimum, borderline cases oversampled. Small samples are for
   plumbing checks only, never pass/fail. No tuning on the exam set; no offline alternative cut-offs.
9. **Cost ruling.** Precision is bought with recall because false labels poison training data; a miss only loses one
   event. The exchange rate is written in the exam report (how much recall each point of precision cost).

If exam 7 still misses precision: earnings filings leave the bad-news class (existing fallback); the system shrinks
to what it can label cleanly.

## How exam 7 is judged (emci 18:31Z, frozen before exam 7 results)
Built as: stage 1 = v5 flagger (recall mode) -> code pre-filter -> defence critic -> tiers event / abstain (watch) /
watch, thresholds conf_hi 0.8, conf_lo 0.6, quote >= 20 chars verbatim (commit 4d87c6a). Judged on the PAIR:
- PASS = precision >= 75% AND recall >= 80% at once. A new dial point (e.g. 80/60) is not progress.
- Compared against exam 5 (v5) and exam 6 (two-stage) ON THE SAME FILINGS: v5 = stage-1 columns of this run;
  two-stage = a separate run of the exam 6 reader on the same sheet.
- Also reported: per-class precision; buried catch rate (precision bought by killing buried catches is a bad trade);
  watch/abstain band size as a share of stage-1 flags; cost per 1,000 vs exam 5's $20.72; human agreement on the
  borderline rows (emci spot-check vs hand labels) = the ceiling.
