# HANDOFF: edge-reset

## Status
| Chunk | State |
|---|---|
| Step 0 plan | done |
| A freeze + pre-registered bar | done, dials `strategies.freeze.enabled: false`, `data_check.preregistered.enabled: false` |
| B report card | done, dial `report_card.enabled: false` |
| C vol target (+ long-straddle comparison) | done, dial `vol_target.enabled: false` |
| D premium-selling paper test | done, dial `premium_test.enabled: false` |
| E timing chooser | done, dial `timing_chooser.enabled: false` |

Fast check: `python crowd-data/check.py` (3.11) 244 passed after chunk E. No error repeated.
All four chunks were built in one session because emci gave a standing yes to the recommendations (project chat,
2026-12-10).

## emci checks after merge (PowerShell on the PC, one per line, in the repo folder)
1. `git pull`
2. Add to `crowd-data\config.local.yaml` (copy the block from the bottom of `config.local.example.yaml`):
   `strategies.freeze` (enabled + list), `data_check.preregistered.enabled: true`,
   `data_check.strict.overlap.enabled: true`, `report_card.enabled: true`, `features.vol_set.enabled: true`,
   `vol_target.enabled: true`, `premium_test.enabled: true`, `timing_chooser.enabled: true`.
3. `python crowd-data\train.py` (slower: vol target and premium test read every chain day).
4. Paste `reports\data_check.md`, `report_card.md`, `vol_target.md`, `premium_test.md`, `timing_chooser.md` = coach round 6.
5. After the next daily run, `reports\report_card_live.md` shows the live grade (too few to grade until enough
   tickets close).
The settings id will change (new sections count), which is expected.

## emci can do now (no code)
- Keep the daily paper run going: the live record is the one thing more history can't fake.
- Optional: add more liquid names or ETFs to `tickers` in `crowd-data\config.local.yaml` for a bigger sample.

## Later
- Paid buyer/seller-signed option volume (Cboe DataShop / ORATS-type): only with emci's explicit yes.
- Report card grade on /signals (UI thread).
- Timing chooser's plain words on the pick card, only for plays in scoreboard `timing_chooser.cleared` (UI thread).
- Intraday exit checks (EOD marks can miss an intraday double).
- Premium test with delta-based strikes instead of % out of the money (needs reliable per-strike IV).
