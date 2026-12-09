# HANDOFF — Crowd Signal Core + /signals

## Chunk status
| Chunk | Status |
|---|---|
| C1 Core engine (Python) | done — fast check 84 passed (3.11) |
| S1 Site sync + tables | see site PR |
| S2 /signals page | see site PR |

## Done (C1)
- `crowd_data/core/`: `ticket.py` (one format, validate, NaN→null), `odds.py` (odds line + 🔥 line counted from labels that exited before the holdout start; widens strategy+direction → strategy → bucket, prints the basis and n), `personality.py` (Calm / Mover, IV rank, realized minus implied move), `checker.py` (breakeven, cost, max loss, spread, tax above intrinsic, tax per day), `specialists.py` (plug-in registry; expiry_7_14 and expiry_30_45), `judge.py` (highest expected profit after costs or nothing; every ticket kept; conflicts marked both ways), `health.py` (no row on the run date = data problem, no tickets), `engine.py` (daily run + local ledger, first write wins), `closing.py` (same rules as labels; closes only once the exit is known; NO TRADE closes with the stock's move).
- CLIs: `signal_run.py [--date] [--close-only]`, `push_signals.py [--date] [--dry-run]` (token from env `CROWD_SIGNAL_SYNC_TOKEN`).
- Decision: v1 odds are counted from history, not a model. A trained model replaces them only by winning on unseen data (rule 9).
- Difference from labels to watch: live tickets pick the contract on the signal day's chain (all that is known), labels pick on the entry day's chain. Same entry price rule (next day's ask).

## emci checks (C1)
After `train.py` has made `store\labels.parquet`:
```
python crowd-data\signal_run.py --date 2025-11-28
python crowd-data\push_signals.py --date 2025-11-28 --dry-run
```
Expect a ticket count and `dry run: nothing sent`. Open `<data_root>\signals\runs\2025-11-28.json` to see tickets.

## Next
- S1/S2 site PR. Then emci sets `CROWD_SIGNAL_SYNC_TOKEN` on Render and on the PC.

## Later (ideas, not in scope)
- Event Desk plug-in (scenario doors, section 2e).
- Trained-model specialist replacing counted odds (Phase 3, rule 9).
- Scheduled signal run + close (8b item 1; needs a yes).
- Auto-pause after 5 straight losses, alerts, status page entries (8b).
- Align label contract pick to the signal day if the vendor check shows it matters.
