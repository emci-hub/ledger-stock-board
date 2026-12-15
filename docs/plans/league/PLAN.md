# League table plan (emci 2026-12-14: "start now, replay this year, rank each engine alone")
Rules: tests first, thresholds in config, measurement only, no live number changes (so the new `league:` block has an `enabled` dial, default off; the CLI refuses to run until emci flips it in config.local.yaml). Pre-registration: PREREG.md (frozen).

## Chunk L1 [Opus] walk-forward scorer
- In scope: `crowd_data/league.py` (walk-forward predictions, metrics, bootstrap, verdicts, overlap, markdown report), `league_run.py` CLI, `league:` block in config.yaml, tests.
- Not in scope: blend/gate/funnel, any site/Node change, any live number, data pulls, AI.
- Files: crowd-data/crowd_data/league.py, crowd-data/league_run.py, crowd-data/config.yaml (league block), crowd-data/tests/test_league.py, docs/plans/league/*.
- Done check: new tests pass (no-peek poison test, embargo test, metrics, abstain, verdict bars).
- emci checks after merge: run on PC (below), read the table.

## Chunk L2 [Opus] run on the PC
Run `league_run.py` against the existing table on emci's PC (Remote Control, no download). Show the ranking. STOP for emci's yes.

## Chunk L3 (later, needs emci's yes) overlap drop + blend vs gate vs funnel
Only if the league table shows something worth linking.
