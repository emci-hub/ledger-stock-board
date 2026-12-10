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

## Amendment 1 (emci 19:10Z 2026-12-10), frozen before any exam 8 row was drawn

**What came before it (disclosed, because it shaped this amendment):**
- Exam 7 is closed as void: only 11 real bad (gate needs 20). It is not being finished.
- emci's 14-row ceiling sheet vs the hand labels: 10/14 (71%, kappa ~0.44). Clear rows 4/4, borderline 6/10.
  - emci sided with the reader on both of its "errors" on the sheet (HON 2024-12-02 bad, OXY 2020-05-21 not bad).
  - emci called two earnings slumps bad (CAT 2025-04-30, CVX 2024-08-02). That is why a graded scale is added.
- Exam 7 vetoes were 23 of 23 right. So a veto now maps to CLEAN, not WATCH.
  - This mapping was chosen after seeing exam 7, so exam 8 is its first fair test.
  - It changes no threshold.

**Grade.** The certifier (critic) also gives a 0-10 badness grade on fixed anchors. These are in config
`driver_lab.filing_ai.critic.cascade.anchors` and shared by the prompt and the hand rubric:
- 0 = no new bad news
- 1-2 = decoy (exit with a named successor, known case step, chosen sale or exit)
- 3-4 = borderline
- 5-6 = contained bad (ordinary slump, macro guide withheld)
- 7-8 = event (company-reason guide cut, clear miss vs own guide, large new charge)
- 9-10 = severe (going concern, missed payments, material weakness, massive reset)

**Arm B tiers (dial `critic.cascade.enabled`):**
- **CONFIRMED** = upheld + grade >= 7 + verbatim quote + confidence >= conf_hi (0.8).
- **WATCH** = upheld with grade 4-6, OR grade 7+ missing the quote or the confidence, OR no critic answer.
- **CLEAN** = grade <= 3, a veto, or the exit-with-successor pre-filter.

**Arm A** = the exam 7 rule (`tier == event`), computed from the SAME critic answers.
- That is one run, not two. The only difference from exam 7 is the added grade field.

**Hand labels.**
- Each filing day gets a hand grade 0-10 on the same anchors. real_bad = grade >= 7 (17:42Z ruling: slumps are watch-tier).
- emci's ceiling calls are used as calibration examples.
- emci double-grades a fresh blind sample (about 12 rows) for the graded ceiling, scored as band agreement.

**Sample.**
- Fresh sheets of 90 days on the 26 exam tickers. Every earlier exam day is excluded.
- Enriched: shock_share 0.4 (shock_min_x -2), then neg_share 0.6.
- Sequential stop: draw, hand-grade and count. Stop once real bad >= 20, with a hard cap of 6 sheets (540 days).
- The AI runs only after every sheet is hand-graded.
- Precision is also reported re-weighted to all filings by sampling stratum (enrichment changes the base rate).

**Bars (unchanged from 18:31Z):**
- CONFIRMED precision >= 90%
- CONFIRMED+WATCH recall >= 90%
- WATCH <= 30% of stage-1 flags
- buried catches not below arm A
- cost per 1,000 reported

Fewer than 20 real bad after 6 sheets = void again, reported as such.

**Decay loop (emci proposal 2): roadmap phase 5, no exam 8 code.**
- The reader's text grade (expected magnitude) and the tape (realized abnormal move + decay span) are separate fields.
- The gap is a feature, never a label.
- Decay curves by class x grade band x regime are measured on 2021-23 only (year budget). Grades are pooled into the
  5 anchor bands, with minimum cases per cell.

## Amendment 2 (2026-12-10 19:2xZ), before any exam 8 row was graded or read by AI

The 26 exam tickers have no enriched days left. Exams 2-7 spent 1,298 filing days, and the remaining 616 hold 0 shock
and 0 negative-keyword days. Sheet 1 (seed 20261230) came out all random, so it is set aside unseen and ungraded.

Exam 8 moves to fresh tickers, chosen by a fixed rule before any text is read:
- **Who is eligible:** every name in the data store that has stored prices and stored 8-K filings.
  - Not the 26 exam tickers, and not AMD, MU or NVDA.
  - US filers only (8-Ks present).
- **How they're ranked:** by the number of 8-K filing days followed by a big down move (excess vs SPY <= -2x normal,
  the same rule the sampler uses). Ties go alphabetically.
- **Top 25 are taken.** Their 8-K text is fetched and keyword-scored: free SEC pulls at <= 5 requests/s, no AI.
- **Then the draw:** sheets are drawn exactly as Amendment 1 specifies. Same seeds 20261230-35, renamed outputs
  exam8n_*.

The bars, the anchors and the stop rule are unchanged.

## Amendment 3 (emci 19:27Z 2026-12-10): AI-race home exam first, branch-out exam later

Written before any exam 8 row was drawn on these names, graded, or read by AI.

- **Exam 8 = the home exam, on AI-race tech.**
  - The universe is `driver_lab.ai_race.tickers` (56 names, frozen in config before reading any of their text).
  - Names with no 8-Ks (foreign filers) drop out.
  - Missing 8-K text is fetched into the corpus first: free SEC pulls at <= 5 requests/s.
- **Locked AI-race holdout.**
  - 30% of AI-race filing days, chosen by a seeded hash of ticker + day (seed 20261210). The split never moves.
  - Sheets skip holdout days unless `--holdout`, which is used only for the final pre-paper reader test.
- **Burned registry.**
  - Every day any sheet has ever drawn (graded or not, void folders included) never re-enters a test.
  - That covers exams 2-7, the void all-random sheet, and AMD/MU/NVDA's earlier days.
- **Enriched draw as in Amendment 1.**
  - shock 0.4 at <= -2x, then neg 0.6. Sheets of 90, seeds 20261240-45, outputs exam8ai_*.
  - Stop at 20+ grade >= 7, capped at 6 sheets.
  - All years 2020-25 are eligible, so 2022 tech-winter filings are in scope.
- **Branch-out exam (later).**
  - The 25 general large caps chosen by Amendment 2's rule are RESERVED: text cached, no sheet drawn.
  - That exam runs only after the home exam passes, on the same bars.
- **Scope label until branch-out passes:** "validated AI-race regime only".
- **Bars, anchors, tiers, band scoring and the decay loop (2021-23 only) are unchanged.**

## Amendment 4 (emci 19:32Z 2026-12-10): layer-aware reader

Written before any exam 8 AI-race row was graded or read by AI.

**What the reader gets.** With the dial `filing_ai.layers.enabled` on, the stage-1 reader and the critic both receive,
in the user message, three things:
- the ticker's AI-Complex layer
- that layer's bad-news taxonomy
- like-for-like anchors on the same 0-10 scale

The layer context is part of the prompt id.

**The layers:**
- anchor chips
- custom chips
- memory
- chip tools
- analog semis
- networking
- servers/storage
- power/cooling
- landlords
- model labs (none listed yet)
- AI software
- buyers

Every AI-race name sits in exactly one layer. The assignments were made by Claude at 19:4xZ, because no stored AI
Complex Map was found in the repo. emci may swap a name before the AI run; after that they are frozen.

**Examples stay generic, with no real dated events.** A real event in the prompt could be an exam or holdout row.

**Hand grading uses the same layer anchors.** Each sheet row shows its layer.

**Reporting.** Precision and recall are reported per layer, next to per class. Arm B is shown by layer as well.

**Unchanged:** the bars, the tiers and the stop rule.

## Amendment 5 (emci 22:31Z 2026-12-10, decision card): cap raised to 10 sheets

Written after 6 graded sheets (14 real bad) and BEFORE any AI label exists on the exam 8 AI-race set. No reader output
has been seen, so a bigger sample cannot bias the reader's score.

- Sheets 7-10 use seeds 20261250-53 (20261249 is the ceiling sample) and outputs exam8ai_g/h/i/j_gold. Same draw
  settings, burned and holdout days skipped.
- The stop rule is otherwise unchanged: stop as soon as grade >= 7 reaches 20.
- If 10 sheets still give fewer than 20, the exam is void and the AI run happens only as labelled diagnostics.
- The 12-row ceiling sample stays as drawn (from sheets 1-6).
