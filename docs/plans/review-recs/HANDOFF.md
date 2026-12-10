# HANDOFF: review-recs

## Status
| Chunk | State |
|---|---|
| A settings id | done |
| B split brain | done, dial `move_model.enabled: false` |
| C QQQ/IWM refill | done, dial = add `thetadata_options` to `options_schema_source_priority` |
| D trader ticket | done, dial `signals.trader_ticket.enabled: false`; screenshots in project files ui-preview/trader-ticket-*.png |

Fast check: `python crowd-data/check.py` (3.11) 191 passed; `npm test` 128 pass, 1 todo (F2, unchanged).
No error repeated; nothing logged as stuck.

## emci checks after merge (PowerShell on the PC, one per line, in the repo folder)
1. `git pull`
2. `python crowd-data\fetch.py freshness` and paste the lines (which ETFs are STALE / MISSING).
3. Install and start the free Theta Terminal (thetadata.net, free account), then `python crowd-data\fetch.py thetadata`.
4. Add to `crowd-data\config.local.yaml` (copy from the bottom of `config.local.example.yaml`):
   `move_model.enabled: true`, `signals.trader_ticket.enabled: true`, and, if step 3 worked, the priority list with
   `thetadata_options`.
5. `python crowd-data\train.py` and paste `reports\move_model.md` + `reports\data_check.md` (coach round 5).
   The settings id will be new (chunk A), which is expected.
6. The next signal run carries the Trader's view; the site needs no Render change for it.

## Later
- Alpaca free options feed: indicative quotes only, no historical bid/ask. Revisit if a paid feed is added.
- Earnings / ex-dividend dates inside the option's life on each card.
- Wire the split brain into ticket odds, only if move_model.md shows Brier skill >= model.suite.min_brier_skill
  and emci says go.
- Path-based split brain (simulate daily paths so the 2x / 0.5x exits can fire early), if the check-in version shows promise.
