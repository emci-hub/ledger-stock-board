# Edge reset: stop hunting, start measuring (Crowd Signal)

Source of truth: the diagnosis doc "Why Crowd Signal can't find an edge (yet)" (2026-12-10,
https://claude.ai/artifact/E6HCDEDmaGGbSPSFMijgzv). emci agreed to go with its recommendations (standing yes,
project chat 2026-12-10). Coach rounds 1-5: AUC 0.52-0.53, put/call row t 1.75 on 25 independent bets, every
trial setup flat or negative, YOLO +1.6%/trade at 30-45d.

Rules for every chunk: everything ships behind a dial, **default off**, and every new output is **report only**
(no ticket, no pick, no judge change). Missing input = null, never 0. Thresholds live in `crowd-data/config.yaml`.
Same error twice in one chunk = stop and log it in HANDOFF.md. Fast check: `python crowd-data/check.py` (3.11).
Paper only, forever. Nothing here places, sizes or suggests a real trade (CLAUDE.md rule 8: no wheel, no bots).

## What the code check changed in the plan
- **Bid/ask costs are already real.** `crowd_data/labels.py` buys at the ask, marks at the bid and charges
  `labels.fee_per_contract` both ways. Rec "charge real costs" needs no chunk; the doc was corrected. The new
  premium test (chunk D) must use the same rule.
- **Calibration already exists** (`core/calibration.py` for live tickets; ECE + Brier skill in `model_suite.py`).
  Chunk B only turns those numbers into one plain grade.

## Order and why
A first: it sets the bar every later report is judged by, before we look at any new result. B next: the grade
is where "A+" honestly lives. C then D: the two new targets (vol, premium selling); D can split by C's
cheap/rich call when both dials are on.

## Chunk A [Opus]: freeze setups + pre-registered bar
- **Doc line:** "Freeze the setup count and pre-register the bar: t >= 3 on independent, out-of-sample paper
  bets, net of costs."
- **In scope:**
  - Dial `strategies.freeze` {enabled: false, list: [...]}: when on, `train.py` and `signal_run.py` stop with a
    plain message if `enabled` + `trial` name a setup not in `freeze.list` (adding a setup becomes a deliberate
    config change emci makes, not a quiet one).
  - Dial `data_check.preregistered` {enabled: false, min_t: 3.0, require_overlap: true, count_all_tried: true}:
    when on, an edge row needs the overlap (cluster) t >= max(min_t, the Bonferroni bar), where Bonferroni counts
    every setup ever tried (enabled + retired + trial lists x buckets), not only this run's rows.
  - `data_check.md` and `coach_report.md` print the bar used and why ("pre-registered: t >= 3.0 on N independent
    bets; tried so far: K setups").
- **Not in scope:** removing any setup; changing labels.
- **Done check:** tests: freeze on + an unlisted trial setup = stop with message; off = runs as today; a row at
  t 2.5 passes today's bar and fails the pre-registered one; counts use retired + trial names.
- **Files:** `crowd_data/data_check.py`, `crowd_data/coach.py`, `crowd_data/strategies.py`, `train.py`,
  `signal_run.py`, `config.yaml`, `config.local.example.yaml`, `tests/test_preregistered.py` (new).
- **emci checks after merge:** flip both dials in `config.local.yaml`, run `train.py`, paste `data_check.md`.

## Chunk B [Opus]: report card (calibration grade)
- **Doc line:** "Re-grade the model on calibration, not wins ... give the model an A-F on that."
- **In scope:** dial `report_card` {enabled: false, grades: [...]} with A-F cut-offs on walk-forward Brier skill
  vs counted odds and ECE (both from `model_suite`), plus the live calibration drift from `core/calibration.py`
  when closed tickets exist. Writes `reports/report_card.md`: one line per specialist x engine: grade, Brier
  skill, ECE, cases, and a plain sentence ("says 30%, happens 28%: honest"). Too few cases = "too few to grade",
  never a default grade. Scoreboard gets an optional `report_card` block (omitted when off).
- **Not in scope:** any /signals UI (Later, UI thread); changing how odds are computed.
- **Done check:** grade follows config cut-offs (tests read them from config); thin group = no grade; dial off =
  no file, no block.
- **Files:** `crowd_data/report_card.py` (new), `crowd_data/scoreboard.py`, `train.py`, `config.yaml`,
  `config.local.example.yaml`, `tests/test_report_card.py` (new).
- **emci checks after merge:** dial on, `train.py`, paste `report_card.md`.

## Chunk C [Opus]: volatility target ("cheap or rich")
- **Doc line:** "Change the target to volatility, not direction. Predict realized vs implied vol ... score it as
  'is this option cheap or rich'." (Goyal & Saretto 2009.)
- **In scope:** dial `vol_target` {enabled: false, horizons, ...}. Reuses `move_model.build_rows` (one row per
  ticker-day with ATM IV). Target = realized vol over the next H trading days minus entry ATM IV. Pooled
  boosting on the `features.vol_set` columns, walk-forward folds as `model_suite`. Judged against the naive
  forecast "realized = last 20-day realized vol" (R^2 and rank correlation). Plus a check that means money: an ATM
  straddle bought at the ask and sold at the bid at the horizon, average return by predicted decile.
  `reports/vol_target.md`. Report only.
  - Added 2026-12-10 (emci asked about long straddles): two paper rows, "buy a long straddle every day" vs "only
    when the model says cheap", with the overlap t and the pre-registered bar. Comparison only, not a picker.
- **Not in scope:** daily delta hedging (no intraday data); tickets.
- **Done check:** target matches a hand calculation; no look-ahead (changing future prices leaves past rows
  equal); finds a planted pattern; dial off = no file.
- **Files:** `crowd_data/vol_target.py` (new), `crowd_data/move_model.py` (export only, no behaviour change),
  `train.py`, `config.yaml`, `config.local.example.yaml`, `tests/test_vol_target.py` (new).
- **emci checks after merge:** dial on (needs `features.vol_set` on too), `train.py`, paste `vol_target.md`.

## Chunk D [Opus]: premium-selling paper test (defined risk)
- **Doc line:** "Paper-test the other side: defined-risk premium selling ... priced at bid/ask ... the luck bar
  must use worst-streak and drawdown."
- **In scope:** dial `premium_test` {enabled: false, ...}. Unconditional, non-overlapping entries: one per
  ticker every `entry_every_days` trading days, 30-45 DTE (labels bucket). Structures from config:
  put credit spread, call credit spread, iron condor; short strike `short_otm_pct` from the stock, long wing
  `wing_width_pct` further. Sell legs at the bid, buy legs at the ask, fees per leg each way; max loss =
  width - credit. Exits from config: take profit at `take_profit_pct` of max credit, stop at `stop_loss_multiple`
  x credit, time-out like the labels; end-of-day marks closing at the ask (short) / bid (long). Rows per
  structure x (all / ETF / single names) [x cheap/rich when chunk C is on]: n, win %, avg return on risk,
  worst losing streak, max drawdown, lose-all %, and the chunk A bar. `reports/premium_test.md`. Report only.
- **Not in scope:** tickets, picks, sizing, any live use; the options wheel or anything that holds stock.
- **Done check:** a hand-built chain gives the expected credit, max loss and exit; a missing leg quote = no entry
  (never a guessed price); entries never overlap per ticker; dial off = no file.
- **Files:** `crowd_data/premium_test.py` (new), `train.py`, `config.yaml`, `config.local.example.yaml`,
  `tests/test_premium_test.py` (new).
- **emci checks after merge:** dial on, `train.py`, paste `premium_test.md` (coach round 6 = B + C + D together).

## Chunk E [Opus]: timing chooser (added 2026-12-10 at emci's ask, same PR)
- **emci:** "know when to straddle or when's best time to call and put ... only when the gauge says options are
  cheap and worth it."
- **In scope:** dial `timing_chooser` {enabled: false, cheap_min_gap, rich_max_gap, signal_bucket, rich_structure}.
  Per ticker-day from the vol-target gauge: cheap + a rule signal = call/put (its labelled return); cheap + no
  signal = long straddle; rich = the premium test's spread opened that day; else sit out. Each play is compared
  with doing it every day; overlap t and the pre-registered bar. `reports/timing_chooser.md` + scoreboard block
  `timing_chooser` (plain words, `cleared` = plays that clear the bar AND beat every day).
- **Not in scope:** any ticket, pick or card change. Showing the plain words on the /signals pick card waits until
  a play is in `cleared` (UI thread, Later).
- **Done check:** a hand-made day of each kind gets the right play and return; missing inputs = no return, never
  guessed; a planted pattern makes the straddle row beat every day; dial off = no file, no block.
- **Files:** `crowd_data/timing.py` (new), `train.py`, `config.yaml`, `config.local.example.yaml`,
  `tests/test_timing.py` (new).

## Not chunks (from the doc, on purpose)
- Grow the sample: add liquid names / ETFs to `tickers` in `config.local.yaml` (no code) and keep the daily paper
  run going. Listed in HANDOFF for emci.
- Paid signed-volume data (Cboe DataShop / ORATS-type): needs emci's explicit yes. Later list.

## Approved protected-file changes
None.
