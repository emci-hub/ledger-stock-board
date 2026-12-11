# Driver Lab HANDOFF

## Done
- Step 0 (PR #74): QUIET/EVENT mini test, decay curves, stacking, chunks, severity, full cycle. Report run on emci's PC.
- Step 1 (this PR, stacked on #74): see PLAN-step1.md. 15 new tests, offline fixtures only.

- E2 (PR #76): test built, data prepped on PC. Sample found noisy -2/-3 labels -> rule set 2 + text cache +
  hand-check sheet (E2-label-fix.md), dials off. E2 not run.

## emci checks
- Review PR; flip dials in config.local.yaml; PC run listed in PLAN-step1.md (needs SEC_USER_AGENT, already set).
- Read reports/driver_tags.md: UNEXPLAINED days, spillover table, XOM oldest filing date.

## Next
- Step 2: D4 fear-discount desk (fill fear_events with verified cases, event study per Appendix B).
- E1 late-filing desk (PREREGISTRATION entry on edge-method-v2).

## Later
- Keyword negation handling; world_events rows (verified dates); news layer (president posts, GDELT, Wikipedia views).
- D7 flow, D8 intraday, D9 trend: parked (paid / minute data).

## 2026-12-10 exam 3 prep (PR #76)
- Exam 2 (68 fresh, 5 real bad): Sonnet agreement 91% / precision 43% / recall 60%; Haiku 84% / 25% / 60%. Gate NOT met (too few bad, precision). Hand-label fix after the fact, in the open: INTC 2022-01-10 -> 1 (division head exit).
- Reader default -> claude-sonnet-5-5 (emci yes 16:50Z). Prompt v3: buried bad news in earnings, separation terms of known exits = old, presentation changes = routine.
- Exam gate in config `filing_ai.gate` (20+ real bad, precision >= 75%, recall >= 80%); agreement reported only. Hand column `buried` -> its own results line.
- Measured tokens per call (`in_tokens`, `out_tokens`) -> cost per 1,000 filings at list price (`price_in/out_per_mtok`).
- `filing-ai-sheet --shock-share --exclude <old exam csvs> --out exam3_gold` (big down moves only choose rows; never overwrites a sheet).

## 2026-12-10 calendar pilot (PR #76, dial driver_lab.pilot.enabled off)
- `driver_lab.py pilot` -> <data_root>/reports/pilot_calendar.md: per-ticker month grid (S stack / E event / ! unexplained / b draft band / . quiet), events by class, DRAFT chains (gap 10 trading days; trigger / extension / anchor; resolution left blank), |move| fade d0-5, every visible failure, empty hypothesis list.
- AI-race regime difference: pilot window (2023) vs pre_race (2021-01-01..2022-11-29), each on its OWN clean-quiet baseline: quiet base %, clean-quiet share, unexplained rate, per class n / d0 % / x0..x5 / back-under-1.5x day / stacked vs single, neighbour capture (size only). Cells under min_n = describe only.
- Reader labels for the pilot: `filing-ai --tickers NVDA AMD MU MRVL SMCI --start 2023-01-01 --end 2023-12-31` (Sonnet; ask emci with the measured cost first).
- Year budget (emci ruling): 2021-22 pre-race mechanics; 2023 pilot + AI-race measurement (spent); 2024-25 one-shot test; frozen 2020-22 windows keep shape only, re-measure length/size on 2023 (phase 5).

## 2026-12-10 exam 3 result + prompt v4 (written BEFORE exam 4 runs)
- Exam 3 (180 rows, 32 real bad, Sonnet v3): precision 64%, recall 66%, buried 2/11 -> NOT YET. 9/11 misses = "mixed". Measured cost $19.06 per 1,000 filings (~8.6k input tokens each).
- Prompt v4 = dial `filing_ai.negatives_list.enabled`: the reader lists every material negative (kinds in config); any listed = severity at least -1 whatever the tone; clear_bad never softened; old news stays null.
- Exam 4: fresh seed 20261216, exclude every earlier exam sheet, same gate.
- FALLBACK FIXED NOW: if exam 5 (one more prompt round after exam 4) still misses the gate, earnings filings (8-K 2.02) leave the bad-news class: their tone is not used, EARNINGS stays a scheduled anchor sized from prices only, and the reader is graded on non-earnings 8-Ks alone with the same gate. No exam 6 on the same question.
- Plumbing note: text scores for NVDA AMD MSFT MU AVGO JPM XOM BAC KO LRCX are on an old rules_id; `text --rescore` (cache only) before the sheet/pilot uses them.

## 2026-12-10 exam 4 result + v5 (written BEFORE exam 5, the last round before the fallback)
- Exam 4 (180 rows, 28 bad, Sonnet v4 prompt 1ac737cd64): precision 47%, recall 93%, buried 15/16 -> NOT YET (over-flagging: 26 of 29 false alarms = routine declines / margins listed as negatives). $19.48 per 1,000.
- v5: floor only from surprise-type kinds (`negatives_list.floor_kinds`); RESULTS_DECLINE / MARGIN_PRESSURE / KEY_PERSON_EXIT kept as info. Prompt: list only NEW negatives; charges only when new and significant.
- Sheet now lists every filing URL of the day (labels are day-level; exam 4 had 2 days where the hand label saw only one filing).
- Exam 5 = fresh seed; if NOT YET -> the fallback above (earnings 2.02 leave the bad-news class), no exam 6.
- Pilot plumbing fixes (after run 1, no rule tuned): spillover in the pilot (uses classifier.spillover dial + pillars), reader labels matched by accession (evidence URL), dial `decay.fold_202_into_earnings` (2.02 8-K near a report date = the earnings event, not also COMPANY_NEWS). Chains still time-only (phase 3 needs topic links).
- emci ruling 17:42Z (replaces "no exam 6"): grade badness, don't just flag. Surprise negatives = full bad event; ordinary slumps = watch-tier, no event object. If exam 5 overshoots: two-stage reader (flag + severity bin + confidence; only high severity AND high confidence becomes a bad-news event), one fresh exam. Precision over recall when forced. If that fails too: earnings filings leave the bad-news class.
- Exam 5 (180 rows, 18 bad, v5 48645c46c2): precision 43%, recall 100%, buried 8/8 -> NOT YET (overshoot). Per emci 17:42Z -> two-stage (dial filing_ai.two_stage; high + confidence >= 0.7 = event; chosen divestiture / restructuring charges and known-case steps = moderate at most; exits with named successor = watch). Exam 6 = fresh seed, last round; then the earnings fallback.
- Pilot run 2: unexplained 18 -> 14; AMD COMPANY_NEWS 4 -> 0 (folded); MRVL 2023-05-25 now SPILLOVER (corr 0.77). Plumbing to fix: spillover inherits the pillar's EARNINGS window (AMD 2023-12-07 tagged at d+10) -> spillover needs its own short window (phase 5, dial).
- Exam 7 design (if exam 6 fails precision) frozen in EXAM7-design.md before exam 6 results (emci 18:25Z).
- Exam 6 (270 rows, 22 bad, two-stage adf36ccd90): precision 100%, recall 41%, buried 6/11 -> NOT YET (moderate bin holds 12 real bad + 12 not bad). emci chose 18:27Z: run the exam 7 design anyway.
- Exam 7 build (dial filing_ai.critic; two_stage OFF, negatives_list ON = v5 flagger as stage 1): code pre-filter (exit-only 5.02 filing naming a successor -> watch), defence-role critic on stage-1 positives (veto reasons logged), evidence quote checked verbatim against the text sent, critic confidence >= 0.8 = event, 0.6-0.8 abstain (watch), below = watch. Check report adds per-class precision, earnings vs not, stage-1 vs final exchange rate, tiers, veto reasons, calibration table. Thresholds fixed before exam 7, never moved on it.
- Exam 7 judging rules + EXAM8-design.md (cascade A/B, bars CONFIRMED precision >= 90%, CONFIRMED+WATCH recall >= 90%, WATCH <= 30% of flags) frozen before exam 7 results (emci 18:31Z).

## Exam 7 closed void; exam 8 amendment (2026-12-10 19:2xZ)
- Exam 7: 11 real bad of 270 days (void). Critic 88/64, vetoes 23/23 right, watch band 80% of flags, $22.10/1k.
  - Arm 2 (two-stage) stopped at 73/280 (API credit). Not finished, per emci.
- emci ceiling: 10/14 vs hand (borderline 6/10).
- Built: dial `filing_ai.critic.cascade` (grade 0-10 on config anchors; tiers confirmed/watch/clean; veto -> clean).
  - `gold_with_grades` (hand grade -> real_bad)
  - `cascade_report` (arm A vs B, buried, band agreement, re-weighted precision)
  - sheet strata columns
  - Amendment 1 in EXAM8-design.md.

## Filing corpus (emci 19:23Z)
- `crowd_data/corpus.py`, dial `driver_lab.corpus.enabled` (off).
- `driver_lab.py corpus-check [--fix]`:
  - writes the manifest (store/corpus/manifest.parquet: hash, size, docs, chars, cached time, status ok/thin/empty/corrupt).
  - `--fix` removes ONLY corrupt or empty cache files (re-pulled on the next `text` run) and exact duplicate rows in
    filings_ai / filings_text. Removals are logged to store/corpus/removed.csv.
- `corpus-labels [--files] [--labeller emci]`:
  - Versioned hand-label store (store/corpus/hand_labels.parquet). A changed label gets a new label_version; nothing is
    overwritten or removed.
  - Tiers: contested (humans split, or human vs the current AI disagree), borderline, clear. Written to
    reports/corpus_labels.md.
- emci's exam 7 ceiling calls: docs/plans/driver-lab/emci_ceiling_exam7.csv (import with `--labeller emci`).
- The text cache (`filing_text.cache_text`) is already how exams read filings; keep it on in config.local.
- Pitfall seen twice today: `itertuples` renames columns that start with `_`. Use plain names.
- 19:3xZ, emci 19:27Z, Amendment 3: exam 8 runs on AI-race tech first.
  - Dial `driver_lab.ai_race` sets the tickers, a 30% hash-locked holdout and a scope label.
  - `filing-ai-sheet --ai-race [--holdout]`.
  - Burned registry `corpus.burned` (store/corpus/burned.parquet) is auto-excluded when the corpus dial is on.

## Exam 8 (AI-race, layer-aware) void (2026-12-10, finished ~20:55Z)
- Six sheets, 540 days, only 14 graded 7 or higher (need 20).
  - Real bad by stratum: shock 11/216, negative-keyword 1/176, random 2/148.
  - Hand bands: 0:267, 1-2:163, 3-4:40, 5-6:56, 7-8:14, 9-10:0.
- The AI step stopped at the first call: Anthropic credit was too low. $0 spent, no labels.
- PSTG drops out (no CIK).
- Text-fetch gap: about 10 earnings days have only the 8-K cover, with no Ex-99.1 (NTAP, TER, COHR, NXPI, MSFT).
- Fixed: bare `ON` in YAML was read as True (ai_race.tickers + layers map). It is now quoted.
- Later:
  - `filing-ai --tickers` is ignored when `--gold-file` is given.
  - The sampler keeps only the first filing of each day.

## Exam 8 result + quote fix (2026-12-11)
- **Exam 8 AI-race:** 720 days, 20 real bad, NOT YET (89 / 90 / 42%). $18.52 spent.
- **Quote fix:** dial `critic.quote_match` (exact | ordered).
- **Post-hoc command:** `filing-ai-requote`.
- **Next exam:** exam 9 design in EXAM9-design.md.
- **Later:**
  - Layer discovery: roadmap "Layer discovery and Parking Lot"; Step 0 plan only on emci's go.
  - The text fetcher misses Ex-99.1 on some earnings days (IBM 2020-10-19, NTAP 2025-11-25, TSLA 2022-10-19 = chart headings).

## Exam 10 stop (2026-12-11, same-error rule)
Redaction leaked three times before any AI call ($0 spent):
1. Ticker/date in file names and XBRL. Fixed in 2ea51a0.
2. Company names the cover parser missed: `&`, `Inc .`, N.V., caps. Fixed in bef9b95.
3. Joined-up names in URLs, emails, exhibit file names and XBRL members, plus brand names (Supermicro,
   UnitedHealthcare, nVent): 126 filings, 19 anchors.

Stopped per the rule; a decision card asks emci for one bounded fix with an unredacted fallback. The PC holds the
`exam10_gold.csv` (659 rows: 23 scored anchors, 7 seen, 629 blind) and scan scripts in its scratchpad.
