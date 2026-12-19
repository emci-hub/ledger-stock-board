# Direction BETA, pre-registration (written 2026-12-19, before any live belief was stored or graded)

**What is shown.** On each stock page: "Chance it closes higher in 5 trading days", a number between 40% and 60% with a likely range, labelled BETA, unproven.

**What the number is.** The stock's own share of 5-session windows that closed higher, over about the last 500 sessions, shrunk toward the pooled share of all the AI stocks (prior strength 30 independent windows), then capped to 40-60%. This is a base rate. The direction model's weight is 0: its blind test (2025-26) scored AUC 0.498. A model weight above 0 needs its own dated, pre-registered trial.

**Ledger.** Every belief is stored append-only (`store/belief/beliefs.parquet`), one row per stock per last-close date. Rows are never edited. When the 5th later session closes, only `y_up` (close 5 sessions later above the close it was made from) and `graded_at` are filled.

**Scoreboard.** Graded count; independent count = distinct stock-weeks (overlapping windows from one week count once); hit rate with a Wilson 95% band; the "always up" hit rate with its band; Brier score of the belief, of the pooled base-rate guess and of a coin; a calibration table.

**Promotion bar (Beta tag drops).** All of: at least 100 independent stock-weeks graded; at least 20 distinct weeks; Brier skill of the belief against the pooled base-rate guess above 0, with the lower 5th percentile of a weekly block bootstrap (2,000 draws, seed 20261219) above 0. If later the record falls below the bar on a rolling window, the tag returns.

**Honest expectation.** A belief equal to the base rate has no skill over it, so it will not promote by itself. A model weight, if ever tested, is judged against this same bar. Changing any setting after seeing a score is a new pre-registered trial.
