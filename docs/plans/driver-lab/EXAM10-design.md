# Exam 10: seeded anchor calibration (emci desk ruling 09:04Z, go 15:17Z 2026-12-11)

Frozen before any AI call on any row below.

## Why
"Bad" news is common and "really bad" is rare. Exam 9 graded 630 days blind and found 10 real bad; the old 56 names
went 0 for 143. Hunting for 20 blind would only keep proving a rarity we have already measured. So the test changes
shape: plant known disasters (recall) and use the held blind days (false alarms).

## Sets
- **Anchors (recall):** 30 known bad 8-Ks from 2020-25, listed below. About a third are buried or quiet. Each one
  - is the 8-K matching the event, filed within 3 trading days of the listed date;
  - is hand-graded blind on the frozen anchors, and an anchor graded below 7 is dropped and logged, not swapped;
  - is checked against the burned registry, earlier exam sheets, and the prompt-change history. A hit means
    `seen = 1`: it is reported and not scored;
  - is checked against the locked AI-race holdout. A holdout day is never unlocked: it is replaced by the next
    reserve, in order, and the swap is logged.
- **Blind (precision / false alarms):** the 630 exam 9 days (`exam9ai_*_gold`), hand-graded and never read by the AI.
- **Seen anchor row:** CORZ 2022-10-26 (going concern), which emci named. It shaped earlier prompts, so it is
  reported, not scored. The same goes for any CAT-style write-down that turns up in earlier exams.

## Reader (identical to exam 8/9 except redaction)
- Sonnet, v5 stage 1, defence critic, cascade 0-10, layers, `quote_match: ordered`, `watch_bar: junk`.
- **New: `filing_ai.redact.enabled: true`.** Company name, ticker, filing date, dates and bare years are blanked in
  every filing, anchors and blind days alike, so the reader judges the text rather than remembering the outcome.

## Bars (`filing_ai.anchors.bars`)
| measure | bar |
|---|---|
| scored anchors CONFIRMED (grade 7+, quote, confidence) | >= 90% |
| blind false CONFIRMED on days hand-graded 3 or less | <= 1% |
| junk in WATCH (blind) | <= 20% |
| blind CONFIRMED precision, with 95% band | informs, not a gate (only about 10 real bad) |
| blind recall on the 10 wild bad days, with band | informs |
| memory check: anchor recall minus wild recall | reported; a large gap is flagged |

Every anchor must get an AI label; any unlabelled anchor = NOT YET.

**Deadline rule (emci):** no exam loop.
- **Pass:** the reader graduates as a labelled input. Any trading claim still needs its own pre-registration.
- **Fail on anchors:** the reader's judgment is fixed, not the sample.

**Cost:** about 660 filings at roughly $25 per 1k, so about $17, with a hard stop at $25. The SEC text fetch is free,
at 5 requests/s or less.

## Anchors (proposed by Claude, emci "ok for all", veto open)
| # | ticker | date (approx) | type | event |
|---|---|---|---|---|
| 1 | BA | 2024-10-11 | headline | preliminary Q3: ~$5B program charges, 10% layoffs |
| 2 | TGT | 2022-06-07 | headline | Q2 margin guide cut, inventory markdowns |
| 3 | UNH | 2025-05-13 | headline | 2025 guidance suspended, CEO out |
| 4 | CVS | 2024-05-01 | headline | guidance cut on Medicare cost trend |
| 5 | EL | 2023-11-01 | headline | outlook cut (Asia travel retail) |
| 6 | NKE | 2024-06-27 | headline | FY25 sales guide cut |
| 7 | DG | 2024-08-29 | headline | full-year guide cut |
| 8 | MRNA | 2024-08-01 | headline | 2024 sales guidance cut |
| 9 | NVDA | 2025-04-15 | headline | ~$5.5B H20 export-licence charge (holdout check) |
| 10 | WE | 2023-08-08 | distress | going-concern doubt in Q2 results |
| 11 | BBBY | 2023-01-05 | distress | going-concern doubt, bankruptcy considered |
| 12 | SIVB | 2023-03-08 | distress | $1.8B loss on securities sale, emergency capital raise |
| 13 | FRC | 2023-04-24 | distress | Q1: deposits down ~40% |
| 14 | NKLA | 2025-02-19 | distress | Chapter 11 |
| 15 | RAD | 2023-10-15 | distress | Chapter 11 |
| 16 | PLUG | 2021-03-16 | accounting | 4.02 non-reliance, restatement |
| 17 | EBIX | 2021-02-19 | accounting | auditor (RSM) resigns citing irregularities |
| 18 | SMCI | 2024-10-30 | accounting | auditor (EY) resigns (holdout check) |
| 19 | RIDE | 2021-06-14 | accounting | CEO and CFO out after special-committee review |
| 20 | TTCF | 2022-11 | accounting | 4.02 non-reliance, restatement |
| 21 | WBD | 2024-08-07 | buried | ~$9B TV-networks write-down inside Q2 results |
| 22 | PARA | 2024-08-08 | buried | ~$6B cable-networks impairment inside Q2 results |
| 23 | WBA | 2024-01-04 | quiet | dividend cut ~48% inside Q1 results |
| 24 | FIS | 2023-02-13 | buried | ~$17.6B goodwill impairment inside Q4 results |
| 25 | LUMN | 2022-11-01 | quiet | dividend eliminated inside Q3 results |
| 26 | AAP | 2023-05-31 | quiet | guide cut plus dividend cut |
| 27 | HBI | 2023-02-02 | quiet | dividend eliminated inside Q4 results |
| 28 | NWL | 2023-02-10 | quiet | dividend cut inside Q4 results |
| 29 | LNC | 2022-08 | buried | ~$2B charge (actuarial review) inside Q2 results |
| 30 | SI | 2023-03-01 | quiet | delays 10-K, going-concern review |

**Reserves, used in this order:** INTC 2024-08-01 (dividend suspended, layoffs), AMD 2025-04-16 (~$800M export
charge), MPW 2023-08-08 (tenant write-off), HE 2023-08 (wildfire liability), ILMN 2023 (GRAIL impairment),
VFC 2023-10 (guide withdrawn).

Dates are approximate. The PC run finds each 8-K by event and logs the real accession.

## Amendment 1 (2026-12-11, before any AI call)

**Redaction leak fixed.** The PC leak scan found the ticker in 412 of 677 filings and a YYYYMMDD date in 398. They came
from document file-name labels, `ticker-YYYYMMDD` file names, company XBRL prefixes (old tickers too, e.g. `disca:`),
compact dates, CIKs and accession numbers. All of these are now blanked. Standard XBRL prefixes (us-gaap, dei, srt)
are kept. The leak scan must show 0 before the AI run.

**Anchor top-up.** After the checks, 16 anchors remain scored, 6 are seen, 6 were dropped for a hand grade under 7,
and 3 have no EDGAR 8-K. At 16, the 90% bar means 15 of 16, which is fragile. Before any AI call, these were added
under the same rules (find the 8-K, check holdout/burned/seen, hand-grade blind, drop if under 7):

| ticker | date (approx) | type | event |
|---|---|---|---|
| HTZ | 2020-05-22 | distress | Chapter 11 |
| JCP | 2020-05-15 | distress | Chapter 11 |
| CHK | 2020-06-28 | distress | Chapter 11 |
| AMC | 2020-06-09 | distress | going-concern doubt in Q1 results |
| PACW | 2023-05-03 | distress | exploring a sale amid deposit flight |
| PFE | 2023-10-13 | headline | ~$5.5B COVID-product write-off, 2023 guide cut |
| MPW | 2023-08-08 | buried | tenant (Prospect) write-off inside Q2 results |
| VFC | 2023-10 | headline | outlook withdrawn |
| HE | 2023-08 | distress | Maui wildfire liability disclosure |
| ILMN | 2023-08 | buried | GRAIL goodwill impairment inside results |

The bar stays at >= 90% of whatever number ends up scored.

## RESULT and RULING (2026-12-11, emci confirmed 17:26Z)

Ran once on emci's PC: 686 filings, body-only strip, frozen bars, API spend $17.13 (the $983 the program printed was a display bug, fixed in 211d7ab).

| Bar | Result | Verdict |
|---|---|---|
| Anchors confirmed >= 90% (21 of 23) | 22 of 23 (96%); only miss Paramount Aug 2024, landed on WATCH | PASS |
| False CONFIRMED on blind days <= 1% | 0 of 547 | PASS |
| Junk in WATCH <= 20% | 17 of 57 (29.8%) | FAIL |

Memory hint (not proof, 10 days): 96% on famous disasters vs 7 of 10 on ordinary bad days.

The 17 junk WATCH rows are near misses (AI grade 4-5, hand grade about 3): weak guide after a good quarter (6), executive or pay changes (5), loans or breach at small companies (6). The best single post-hoc rule, "WATCH needs AI grade >= 5", gives 10 of 49 = 20.4%, still over the bar, and was chosen after seeing the answers, so it is NOT adopted and is not in the code.

**Ruling (emci):** the reader graduates on the two bars it passed. The CONFIRMED tier is a trusted labelled input. WATCH is a soft list, labelled as such everywhere it is shown, and is graded on new days as they come in. No exam 11. Any trading claim still needs its own pre-registration. Any change to how WATCH is cut ships behind a config dial, default off, and is judged only on days it has not seen.
