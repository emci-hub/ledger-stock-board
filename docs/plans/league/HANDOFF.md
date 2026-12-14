# HANDOFF: league table (measurement only)
- Status: **L1 done** (walk-forward scorer, tests first). L2 = run on emci's PC next, then STOP and show the ranking.
- Done: `crowd_data/league.py`, `league_run.py`, `league:` block in config.yaml (`enabled: false`, dial), `tests/test_league.py` (9 pass; no-peek poison test, embargo, same rows, abstain, Bonferroni, dial refuses when off). PREREG.md frozen before any result.
- Fast check: ran new tests + test_local_config/paper_desk_c3/c7 once on Python 3.13 in the cloud sandbox (3.11 not available): 27 pass. `tools/check.py` does not exist in this repo.
- Method note: engines refit every 5 sessions on an expanding window; training rows must have date index <= test session minus 5 (the label looks 5 sessions ahead).
- emci checks after merge (PowerShell, one per line, from the repo folder): set `league: {enabled: true}` in crowd-data\config.local.yaml, then `python crowd-data\league_run.py`. Reads `paper\day_cells_table.parquet`, writes `league\league_report.md` under data_root.
- Later: options-check gate test; blend vs gate vs funnel (needs emci's yes after the league table); forward-only grading of watchlist grade / face-card count; old Crowd Signal specialists on option P&L; overlap drop rule (skill <= corr x other skill).
- Chunk status: L1 done, L2 pending.
