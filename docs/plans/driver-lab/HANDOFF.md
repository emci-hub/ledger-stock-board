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
