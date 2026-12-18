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
