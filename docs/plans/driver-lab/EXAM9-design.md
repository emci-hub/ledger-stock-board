# Exam 9: fresh confirm of the exam 8 cascade with the quote fix (emci card 23:44Z 2026-12-10)

Frozen 2026-12-11 before any exam 9 row is drawn.

## Why
Exam 8 (AI-race, 720 days, 20 real bad) came out NOT YET:
- CONFIRMED precision 89% (bar 90)
- CONFIRMED+WATCH recall 90% (pass)
- WATCH 42% of flags (bar 30)

Four of its 12 misses had grade 7+ and enough confidence, but failed the word-for-word quote check. The cause was
read from the stored answers and the cached text.

| Miss | What the model left out of its quote |
|---|---|
| SNPS 2025-05-29 | the "Inc. ('Synopsys')" aside |
| VRT 2022-02-23 | a "(1)" footnote marker |
| CSCO 2022-05-18 | bullet markers |
| MU 2022-09-29 | rebuilt a two-column table row (stays a fail under the fix) |

## Fix (plumbing, not a threshold)
`critic.quote_match: ordered`. Every word and number of the quote must appear in the same order, within 1.6x the
quote's length.
- A missing or changed word or number still fails.
- So does out-of-order text.
- The matcher is part of the label version (prompt id).

`quote_max_span` 1.6 was chosen before any re-score.

## Post-hoc look (not a pass)
`driver_lab.py filing-ai-requote --gold-file reports/exam8ai_all.csv` re-checks exam 8's stored critic answers with the
new matcher. It makes no API call, and the report is titled POST-HOC.

## Exam 9 = the test
Everything is identical to exam 8 except `quote_match: ordered`:
- Sonnet, prompt, critic, cascade, layers
- anchors and bars:
  - CONFIRMED precision >= 90%
  - CONFIRMED+WATCH recall >= 90%
  - WATCH <= 30% of flags
  - buried catches not below arm A
- cost reported

**The draw.**
- Fresh AI-race tuning days, with burned and holdout days skipped.
- Same draw settings, seeds 20261260-69, outputs exam9ai_*_gold.
- Hand-graded sheet by sheet before the next is drawn.
- Stop at 20 days graded 7+, cap 10 sheets. Fewer than 20 = void.

**Hand grading uses the same rubric**, plus emci's ceiling calls.

**If the AI-race tuning pool runs dry before 20,** report it. The branch-out names and the holdout are never used for
this exam.
