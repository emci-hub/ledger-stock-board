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

## Amendment 1 (2026-12-11, after the exam 8 post-hoc, BEFORE any exam 9 row is drawn)

**Halt.** The pool count before sheet 1 showed 1,118 drawable AI-race tuning days, but only 35 shock days (-2x).
One sheet takes 36. Forecast: about 10 real bad at the 10-sheet cap, so the exam would be void and would burn about
900 fresh days. Nothing was drawn, no day was burned, no API call was made. emci chose (card, 02:03Z) to hold and fix
the WATCH bar first.

**Post-hoc diagnosis of WATCH** (exam 8, stored answers, `reports/exam8ai_watch_diagnosis_POSTHOC.md`, not a pass):
- 65 WATCH days out of 160 flagged days.
- 58 of the 65 are upheld with grade 4-6.
- By hand grade: 8 are 7+, 50 are 4-6, and 7 are 3 or less.

WATCH is not leaking. The 30% share-of-flags bar punishes correct 4-6 calls whenever an exam has many middling days.

**Bar change (emci card, 03:04Z).**
- New WATCH bar = "junk in WATCH": of the WATCH days, those hand-graded at or below `watch_min_grade - 1` must be at
  most 20% (`cascade.bars.watch_junk_max_share`). Exam 8 post-hoc: 7 of 65 = 11%.
- Dial `cascade.watch_bar: share | junk`, default `share`. Both numbers are always printed.
- The other bars are unchanged.
- This change was made after seeing exam 8, so it is proven only by a fresh exam.

Also fixed: `filing-ai-requote` printed "591 quotes now match", counting NaN != NaN. It now counts only newly passing
quotes (9 on exam 8).

**Pool refill: open, waiting on emci's choice.** Exam 9 does not start until the pool can plausibly reach 20 real bad.
