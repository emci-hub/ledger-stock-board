# Fresh-thread handoff (2026-12-11, Sonnet default)

**Where:** repo emci-hub/ledger-stock-board, branch `claude/driver-lab-e2` = draft PR #76 (never merge). Work lives in
`crowd-data/`. Latest commit 832dcfc plus the assessment commit. PC: `C:\Users\lil_e\Desktop\stock\crowd-work`,
venv `.venv-crowd`, data root `...\stock\data`. Reach the PC only through Remote Control (emci must Allow).

**Rules:** research only, paper only, dials default OFF, no secrets in git, ask before long PC runs, emci's same-error
rule (stop after the second identical error). Keep messages few and short. Reply in Calgary time.

**State:**
- Reader: Sonnet, v5 stage 1 + defence critic + 0-10 grade + layers + ordered quote match + junk-in-WATCH bar.
- Exam 8 (AI-race, 720 days, 20 real bad): confirmed precision 91%, C+W recall 90% (post-hoc), WATCH bar redefined.
- Exam 9: VOID on count (10 real bad of 630, no AI, $0). The 629 days are hand-graded and AI-blind. Keep them blind.
- Exam 10 (anchors): `reports/exam10_gold.csv` on the PC (659 rows: 23 scored anchors, 7 seen, 629 blind). Designed in
  `docs/plans/driver-lab/EXAM10-design.md`. **Paused before any AI call.** No spend.
- Redaction: three leaks found; fix 832dcfc untested. Assessment recommends replacing it with a body-only text strip.

**Already written, pushed, existing tests pass, but NO new tests and never run on real data (do first):**
`crowd_data/filing_ai.py`: `prompt_parts`, `read_versions`/`record_version` (store/filings_ai/_versions.json), `preflight`,
`leak_scan`, and a `budget` hard cap inside `label()`. `driver_lab.py filing-ai` now prints PREFLIGHT + LEAK SCAN,
needs `--budget-usd N`, refuses re-reads without `--allow-reread` and leaks without `--allow-leaks`, supports `--dry-run`.
Config `filing_ai.est_usd_per_1k: 25`. Still to do: tests for each gate, `--dry-run` on the PC to check the leak scan
against 832dcfc on the 686 filings, and (optional) cache the flagger stage on its own so a critic-only change skips it.

**Do next (in order):**
1. Read `docs/plans/ASSESSMENT-exam-loop.md`. Wait for emci's yes on the exam 10 shape.
2. Build the free gates: no-rescan (cache key per stage), budget cap printed before any run. Body-only strip. Tests.
3. One exam 10 run, both meters stated first, one report.

**Later:** layer discovery Step 0 (after exam 10), Event Desk build phases, text fetcher Ex-99.1 gaps, roadmap doc
https://claude.ai/artifact/H62LRQhsxKVA6nbHfXJbXD.

**emci still owes:** grades for the 12-row blind ceiling sheet (in the thread). Memory notes: `/channel_private/e2-dip-test.md`.
