# HANDOFF: blind training follow-up
- Status: B1 in progress.
## Picks (auto-recommend log)
- 2026-12-15 Alpaca streaming and tiers already ship in PR 85, so B5 is a verify-and-pilot step, not a rebuild. Reason: code present (league_live.py, alpaca_stream.ps1).
- 2026-12-15 2025 headlines: Finnhub store only starts 2025-12-16. Pick: run 2025 blind with headline columns flagged missing (never guessed), and pilot Alpaca news history in B5 (free data plan, emci already said yes to data-only). Not a fork: $0.
## Later
## B1 (built, run pending)
- Code: crowd_data/league_blind.py, `league_run.py --task blind`, config `league.blind`, tests/test_league_blind.py (4 pass, Python 3.13 sandbox; PC has 3.11 only).
- Run on PC (crowd-work-followup, PowerShell): `python crowd-data\league_run.py --task blind` -> data\league\blind\blind_report.md + blind_*_preds.parquet. Refits the full 2025-26 window; expect minutes-to-tens-of-minutes, no network, no spend.
## B2a (built, run pending): blind both-doors
- Code: crowd_data/league_doors.py, `league_run.py --task doors` -> data\league\blind\blind_doors_report.md, config league.blind_doors, tests/test_league_doors.py (4 pass). Prereg: BLIND-PREREG Amendment 1.
- Still in B2: decay per headline type blind, pillar dose, stacking (reuse league_decay / league_prop / stack_range with a walk-forward cut).
## Critical dates (emci 2026-12-15 21:00Z ask, built cloud-side, no PC needed)
- Done: CRITICAL-DATES.md (assessment), calendars/critical_dates.csv, league_critical.py, morning doc `calendar`, /calendar page + nav link, tests (python 3 files, node 1 file; node suite 155 pass).
- emci checks: after the next morning read + events push, open /calendar. NVDA's Dec 17 to Jul items should list; far earnings rows come once Finnhub's calendar has been fetched (`league_run.py --task calendar`).
- Later: Congress.gov hearing pipe (needs emci's free key), market-wide macro rows on the board.
- PC status: the Remote Control session went offline; blind + doors runs are still pending (B1 + B2a results not yet seen).
