# Assessment: why the exam loop keeps looping (2026-12-11, no scans, no API calls)

Written at emci's request (16:07Z) before exam 10 runs. Exam 10 is paused. The PC session was stopped before any AI
call; its last report said $0 spent.

## 1. Every issue so far

| # | Issue | Status | Why it recurs |
|---|---|---|---|
| 1 | Keyword labels were mostly false alarms (E2) | Fixed by the AI reader, E2 withdrawn | Keyword rules leak on boilerplate. We stopped keyword rounds. |
| 2 | Reader precision/recall gate missed on exams 3-7 | Fixed in design: critic + 0-10 grade + tiers (exam 8: confirmed prec 91%, C+W recall 90%) | Each exam changed the reader and re-ran. |
| 3 | Quote check too strict (4 of 12 exam 8 misses) | Fixed (ordered matcher, f2d956b). MU table row still fails, accepted. | The model tidies a quote; exact match punished it. One cause, fixed once. |
| 4 | WATCH share 41% vs bar 30% | Bar replaced by "junk in WATCH <= 20%" (ec491d7). Proven only on a fresh exam, so still OPEN. | The bar measured honest 4-6 calls as junk. Bar was set before we knew the grade mix. |
| 5 | Really-bad rarity (1.6% of days; exam 9: 10 of 630; old 56 names 0 of 143) | OPEN. Anchors fix recall; the sample stays rare. | Every exam was built as "draw until 20 real bad". The pool of shock days runs dry, so each exam burns days. |
| 6 | Sample pool exhausted (shock pool 35 days, then 9) | Partly fixed (50 new names, 37 drew). Burned days are permanent. | Same cause as 5. |
| 7 | New-name blind spot: all 10 exam 9 bad days were on the new names (software, power, miners), 0 on the old 56 | OPEN, unexplained. Do not read it as reader failure: the old names may just have few bad days. | Unknown. emci raised an "AI-software blind spot"; I have no separate evidence beyond this and the per-layer table. |
| 8 | Hand grading noise (kappa ~0.44 vs emci on borderline) | OPEN, accepted: bars use bands, borderline never removed | Borderline is borderline. |
| 9 | Redaction leaks, three in a row (ticker/date in file names; names with "&"; joined names in URLs and emails) | OPEN. Fix 832dcfc not yet scan-tested. | Each leak was found by scanning 686 filings AFTER the fix. We blacklist patterns instead of cutting the text to what the reader needs. |
| 10 | Exam rules amended after seeing results (junk bar, new names, anchors) | Disclosed in design docs each time | Fair, but it is a forking-paths risk. The next exam must freeze everything first. |

**The loop, in one line:** exam -> miss -> fix -> new prompt id -> re-read everything -> new miss. Items 5 and 9 are the
expensive ones. Item 9 is the only one that cost nothing in credit but cost three PC restarts and plan tokens.

## 2. Cache state

- **Text:** every fetched filing is stored once by accession under `store/filings_text/raw` (and the corpus manifest).
  SEC is never re-read for a filing we have. Gaps: some earnings days lack Ex-99.1 (IBM, NTAP, TSLA examples).
- **Labels:** stored per ticker in `store/filings_ai/<ticker>.parquet`, one row per (accession, prompt_id). Old prompt
  versions are kept. Hand labels are versioned in `hand_labels.parquet`. Burned days are in `burned.parquet`.
- **Where re-reads happen:** the label key is the WHOLE prompt id (system prompt, schema, model, critic, layers, cascade,
  quote mode, redaction). Any change makes every filing look "not yet labelled" and re-pays stage 1 AND the critic.
  - Tier rules, quote mode and bars do NOT need the API: `filing-ai-requote` and `cascade_report` recompute from
    stored critic answers. That is the pattern to extend.
  - Stage 1 (the flagger) is not cached on its own. A critic-only change repays stage 1.
  - The local leak scans on the PC are free. The AI re-reads were exams 3-8, each on mostly the same days.
- **No-silent-rescan rule (not built yet):**
  1. Cache key = accession + stage (flagger / critic) + that stage's own version.
  2. Before any AI call the CLI prints: filings to read, how many are already cached, which component changed, and the
     estimated cost. It refuses to run when nothing changed or when the reason is empty.
  3. Changes to tiers, quote match, bars or report layout never call the API.
  4. A label version is retired only by a logged card.

## 3. Credit budget per exam

**Measured:** Sonnet reader about $19-25 per 1,000 filings (exam 8: $25.09/1k, $18.52 spent). No surprise per-call cost.

**Actuals so far (API credit, from per-1k rates; the exact figure is in the Anthropic Console):**

| exam | filings | spend |
|---|---|---|
| 1-2 | 59 + 68 | about $1 |
| 3-5 | 180 each | about $3.5 each |
| 6 | 270 | about $5 |
| 7 | 270 + partial arm | about $8 (credit ran out mid arm 2) |
| 8 | 720 days | $18.52 measured |
| 9 | 630 graded | $0 (no AI) |
| 10 | not run | $0 (last report) |
| **Total** | | **about $45-50** of the roughly $130 added |

**Claude plan meter:** I cannot read it from here. The visible drivers are the number of PC sessions (each restart
costs a re-read of the brief), long status messages, and the 3 redaction restarts. emci should read the real figure in
the app; I will not guess it.

**Rule going forward (to build):** every exam states both numbers BEFORE it runs, with a hard cap, and reports actuals
after. API: filings x measured $/1k, cap = 1.3x. Plan: planned PC sessions (target 1-2), planned messages (target 3:
design, result, decision). A run that hits its API cap stops and reports. A run that needs a 3rd PC session stops
and asks.

## 4. Seeded anchors, assessed

**Fit:** good. It answers the real question (does the reader catch really-bad news) without needing to find rare
days blind. It ends the prevalence hunt and burns no more fresh days. Held 629 blind days measure false alarms.
**Weak spots, and the answers:**
- Memory (the model knows famous disasters). Redaction was the guard. It has failed three times. Cheaper guard: send
  only the filing BODY (press-release text and the item sections) and drop headers, file names, XBRL, URLs and emails
  entirely, instead of blanking patterns. Then compare anchor recall with wild recall (10 days) as a second guard.
- 23 scored anchors means the 90% bar is 21 of 23. The band is wide (about 70-98%). It informs and gates, but one
  anchor changes the verdict.
- The 629 blind days contain only about 10 real bad, so precision on bad days is a band, not a pass. The gate that
  matters there is false-CONFIRMED on clean days (<= 1%), which 600 clean days can test.
- 7 anchors are "seen" (reported, never scored). Fine.

## Recommendation: exam 10 shape, decided once

1. **Free chunk first (no AI):** build the no-rescan gate and the budget gate (section 2 and 3). Replace pattern
   redaction with the body-only text strip, test it by the local leak scan, and log the result.
2. **One run, $20 hard cap** (659 filings at about $25/1k is $16.5): 23 scored anchors, 7 seen, 629 blind days. Both
   meters stated first. Plan target: 2 PC sessions.
3. **Bars unchanged** (anchors >= 90%, false CONFIRMED <= 1%, junk in WATCH <= 20%). Nothing may change after the
   run starts.
4. **Verdict rule:** pass -> the reader graduates as a labelled input. Fail on anchors -> fix the reader's judgment once,
   no new sample. Fail on false alarms -> fix the tier rules offline from stored answers (free) and re-score.
5. **No exam 11 loop.** After this, the reader is judged by live paper behaviour, not more exams.
6. Fresh thread on Sonnet after the free chunk, from `docs/plans/driver-lab/HANDOFF-fresh-thread.md`.
