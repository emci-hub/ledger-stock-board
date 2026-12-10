# HANDOFF: crowd-vol-luck

## Status
- Chunk A (volatility features): DONE, dial `features.vol_set.enabled: false`.
- Chunk B (overlap-honest luck bar): DONE, dial `data_check.strict.overlap.enabled: false`.
- Fast check: `python crowd-data/check.py` on Python 3.11: 176 passed (10 new in `tests/test_vol_and_overlap.py`).

## emci checks after merge (on the PC, in the crowd-data folder)
1. Pull main. `git checkout main` then `git pull`.
2. Add both dials to your `config.local.yaml` (not config.yaml), copied from the bottom of `config.local.example.yaml`.
3. Re-run training: `python train.py` (no new downloads, no API credits).
4. Paste back `reports/data_check.md`, `reports/model_suite.md` and `reports/tier_backtest.md` (coach round 3).
   Compare AUC and Brier skill with round 2, and read the new "independent blocks" lines in the luck check.

## Later
- VIX level and 5-day change as a market-regime feature (needs a VIX source in the store).
- Sample-uniqueness weights in training (Lopez de Prado), so overlapping labels count less when fitting.
- Use the vol features in the live ticket's "What moved this pick" modifiers once they prove useful.
