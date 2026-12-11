# Handoff: build the app on the graduated reader (fresh Sonnet thread, 2026-12-11)

**Read first:** EXAM10-design.md (RESULT and RULING at the bottom), HANDOFF-fresh-thread.md, `/channel_private/exam10-result.md`.
Repo emci-hub/ledger-stock-board, branch claude/project-thread-ocziul = draft PR #77 (based on #76, never merge #76). Work is in `crowd-data/`.

**Where we are**
- Reader = Sonnet, stage 1 + critic + 0-10 grade + tiers, body-only strip (`body_text_for`, `redact`). Exam 10 done: CONFIRMED trusted (22/23 anchors, 0/547 false), WATCH soft (junk 30%). No exam 11, no more exam loops.
- Gates exist: `filing-ai` is a dry run unless `--confirm`; it refuses re-reads without `--reason`; `budget.cap_usd` 20 hard stop; runs logged in `store/filings_ai/_runs.json`.
- Labels are stored per ticker in `store/filings_ai/<ticker>.parquet` on emci's PC (data root C:\Users\lil_e\Desktop\stock\data, repo clone crowd-work). The exam 10 report is `crowd-data/reports/exam10_gold_check.md` on the PC.

**What to build next (in order, one draft PR per piece, ask before each)**
1. Feed CONFIRMED tier rows as a labelled input into the Driver Lab / Event Desk (read-only use of stored labels, a config dial, default off). Show WATCH only with a "soft list, not graded" label.
2. Daily path: a free, no-AI step that lists new 8-Ks, and a capped AI step using the same gates (one run per day, cap in config, `--reason` and `--confirm`). Needs emci's yes before it is scheduled.
3. Grade WATCH on new days as they arrive (track junk share over time; that is the only way to judge a WATCH change).

**Rules (emci)**: few short messages; state both meters (API credit and Claude plan) before any paid run and report actuals; same error twice = stop and ask; number-calculation changes behind a dial, default off; pull data within each source's rate limits; make sure the PC is awake and ask before any PC step; PC only through Remote Control and the session does NOT have the API key unless emci taps "use my key". Keep tickers like ON quoted in YAML. Cached filing text has no line breaks (strip by token, not line).
