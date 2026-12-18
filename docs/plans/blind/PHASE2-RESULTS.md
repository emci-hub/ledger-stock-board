# Phase 2 backtest results (Amendment 4, run once 2026-12-18, 215 s, lists hash d74d681d59a67bf5)

Run on the PC from commit e777197 on the 11:30 AM as-of table. Measurement only, paper only. Leak screen: 91 columns checked, none failed.

| comparison (2025 confirmatory, n 9,000, 53 weeks) | gain | lower bound | first beats |
|---|---|---|---|
| L (lean: C + calendar) vs E (scored) | -0.0156 | -0.0324 | no |
| L vs C | -0.0072 | -0.0195 | no |
| weather (SW) vs S | +0.0026 | -0.0033 | no |
| witness (SP) vs S | 0 (columns empty) | n/a | not tested |
| SWP vs S | +0.0026 | -0.0033 | no |

2026 (seen, descriptive): L vs E -0.0032, L vs C -0.0032, SW vs S +0.0009, SP identical to S. The weather arms score 72 fewer 2026 rows than the others (8,460 vs 8,532), probably because SMH prices stop at 2026-12-09 (not verified).

**Verdicts:** lean model NOT adopted (the institution-calendar columns did not help over C; E stays the scored model). Market weather does NOT earn a place (positive but inside the noise). Witness NOT TESTED: `calendars/speaker_events.csv` has no usable rows. Weather and calendar stay context-only on the board, labelled.

**Next:** Test 3 is its own dated trial once sourced events exist; rerun nothing here. Relationship map and institution calendar exist as sourced context data only.

## Test 3 trial 1 (witness, run once 2026-12-18, 191 s, events file sha256 09b03ac2...)
18 sourced scheduled events (16 FOMC press conferences, 2 Huang keynotes), all `prior_stance = none`. Result: SP predictions are identical to S on all 17,460 rows (and SWP to SW), so every witness gain is exactly 0. **Not tested in any useful sense.** Why (PC rebuild without fitting): events exist only from 2025 (10 dates in 2025, 8 in 2026), so the training window before 2025 holds no witness example and a tree has nothing to split on (inference, trees not inspected); only `wit_event`, `wit_power`, `wit_n_events` hold values. `wit_stance` and the three track-record columns are blank on every row: stance because none is sourced; the track columns because `day_features` does not call `attach_track` yet (a gap in my build, not a finding). Resume note: all arms refitted instead of loading, because the table key includes every feature value and the rebuild changed the witness columns for SP/SWP only while the checkpoint key also includes the git SHA (code version); not a correctness problem.
**What would make it testable (not done):** events back to 2023 (FOMC dates from the Fed calendar are free) so the model has training examples, sourced prior stances (Powell hawkish/dovish speeches, Lutnick and Trump chip-policy statements) so the agree/fight buckets can run, and `attach_track` wired in. That is a new dated trial with a new events hash; weather and lean results stay closed.

## Test 3 trial 2 (witness, run once 2026-12-18, 188 s, events file 34 rows, sha256 34b6f7c6... with LF endings)
34 sourced scheduled events (32 FOMC press conferences 2023-2026, 2 Huang keynotes), prior stance none. Event rows per year: 2023 259 (8 dates), 2024 279 (8), 2025 290 (10), 2026 288 (8). The model now uses the witness columns (SP differs from S on 12,780 of 17,460 rows, largest change 0.054) and they do not help: **SP vs S 2025 gain -0.0004, lower -0.0009 (no); 2026 seen +0.0002; SWP vs S +0.0025 / lower -0.0036; SWP vs best single -0.0002.** Two witness trials so far, both reported; verdict: witness (scheduled-event + power only, no stance) does NOT earn a place for size. Context-only. Test B (agree/fight, direction) cannot run: no sourced prior stance, so direction stays 50/50. Known gaps: `wit_stance` and the `wit_track_*` columns blank on every row (stance not sourced; `attach_track` not wired). No further witness trials without sourced stances.
