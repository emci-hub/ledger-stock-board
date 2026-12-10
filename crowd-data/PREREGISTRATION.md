# Edge Method v2: pre-registration

Written and committed 2026-12-10 (Calgary time, America/Edmonton) BEFORE any Edge Method v2 result was computed.
Research only. Paper only. Never places trades, never connects to a broker. Not financial advice.

Rule for this file: nothing below is ever edited. Any later change is a NEW dated entry at the bottom with the
reason, and a new hypothesis also needs emci's explicit yes.

## 0. What was already seen (honest disclosure)
- Coach rounds 1-6 (legacy rule setups, 2x/0.5x label) found no edge. Those setups stay frozen
  (`strategies.freeze.list`) and are never re-tuned here.
- On 2026-12-10, before this file, the research lab (PR 73, not merged) ran 38 tries on 14-15 names, 2019-2023,
  including an IV-vs-realized-vol ranking (close to F1 below), term slope (close to F4) and skew. So F1, F3 and F4 are
  NOT fresh: their 2021-2023 behaviour on those names was looked at. To pay for that, every one of those tries is
  counted in the trial total (section 5).

## 1. Hypothesis families (4)
All features are known at the signal-day close. "Score" is ranked within each entry date across the universe
(quintiles). The pre-registered trade is the TOP quintile (plus, for F3, the bottom quintile as the opposite side).

| Family | Source | Mechanism | Score (top = trade) | Label |
|---|---|---|---|---|
| F1 cheap vol | Goyal & Saretto 2009, JFE 94(2) | Options price vol off a slow-moving implied level; when recent realized vol is far above implied, the option is underpriced | realized_vol_20 - ATM IV (high = cheap) | Delta-hedged ATM ~30 DTE call return (primary); ATM straddle return (secondary, reported) |
| F2 earnings straddle | Gao, Xing & Zhang 2018, JFQA 53(6) | Investors underprice the earnings jump: straddles bought just before reports earn more when the implied move is low versus the stock's own past earnings moves | historical average absolute earnings-day move - implied move (high = cheap) | ATM straddle bought 3 trading days before the report day, sold at the close of the first trading day after the news (BMO: the report day; AMC: the next day) |
| F3 option-implied direction | Cremers & Weinbaum 2010, JFQA 45(2); Xing, Zhang & Zhao 2010, JFQA 45(3) | Informed traders use options first: high call-minus-put IV (same strike/expiry) predicts higher returns, steep put skew predicts lower returns | rank(callput_iv_gap) - rank(skew) (high = long side "CALL", bottom quintile = short side "PUT") | Stock excess return vs SPY over H (primary); triple-barrier on the stock (secondary) |
| F4 term structure | Vasquez 2017, JFQA 52(6) | A steeper upward IV term slope means the short-dated option is relatively cheap | term_slope (far ATM IV - near ATM IV; high = cheap) | Same as F1 |

## 2. Horizons and trial count
- H = 10 and 20 trading days for F1, F3, F4. F2's holding period is fixed by the event, so F2 is ONE trial.
- New trials: F1x2 + F2x1 + F3x2 + F4x2 = **7**, each run ONCE on the frozen universe.
- Groups (AI core / control / combined) are diagnostics, not extra trials. The verdict uses the **combined**
  universe (more independent bets); AI core alone and control alone are reported beside it.
- Entries are non-overlapping per ticker: one entry every H trading days on a common calendar (SPY's trading days
  from 2019-01-02), so all names enter on the same dates.

## 3. Universe rule (frozen)
- **Group A, AI core:** the v3 watch list in config (`tickers.layers` + `story` + `rocket_watch`, US-listed only).
  A name is used only if ALL hold: DoltHub option-chain rows exist; >= 3 years of daily stock history; real option
  history inside the test window (2021-01-01 to 2025-11-30); the ATM 30-45 DTE call+put quoted spread is
  <= 10% of mid on >= 80% of its days; bid > 0. Names that fail are logged with the reason and never used.
- **Group B, control (non-AI, for diagnosis):** a pool fixed now, 5 names per sector:
  financials JPM BAC WFC C GS; energy XOM CVX COP OXY SLB; staples PG KO PEP WMT COST; healthcare JNJ PFE MRK UNH ABBV;
  industrials CAT BA GE HON DE; retail HD LOW TGT NKE MCD. Rule: in each sector, the 2 names with the highest
  average daily stock dollar volume (close x volume) over calendar 2020 that also pass the Group A filters -> 12 names.
  Option volume (the spec's first choice) is not in the free data, so stock dollar volume is used instead.
- **Benchmarks (prices only):** SPY, QQQ, IWM, SMH.
- **Survivorship:** the v3 list was chosen in Dec 2026, after the AI run, so Group A is survivor-selected; the
  control pool is also today's large caps. Only the 2020 liquidity ranking is point-in-time. Every report repeats this.

## 4. Costs
Headline (the only one used for pass/fail): buy at the ask, sell at the bid, $0.65 per contract each way. Sensitivity
(information only): half the quoted spread, and mid.

## 5. Trial counter
trials = legacy setups x buckets (`strategies.freeze.list` + retired, x 2 buckets) + every row in the lab log
(`reports/lab_log.csv`) + every Edge v2 test run (`reports/edge_trial_log.csv`, one row per family x horizon run,
with universe and settings id). The luck bar uses this total.

## 6. SUCCESS BAR (verbatim from emci's spec, 2026-12-10)
A family x horizon is a CANDIDATE only if ALL hold, on test years: net expectancy > 0 at full ask/bid; cluster t >= 3.0 counting every trial ever run; cluster-bootstrap 95% CI lower bound > 0; >= ~400 independent bets (else UNDERPOWERED); beats the unconditional baseline by more than costs; positive in >= 4 of 6 calendar years and still positive after dropping the best 5% of trades; Deflated Sharpe probability >= 0.95; holdout year same sign; beta-adjusted alpha vs SMH and QQQ positive and clearing the same t bar (CHUNK 4b); not a BULL-RUN ARTIFACT. Then 60+ trading days of live paper before anything is shown as a pick. Nothing says BUY before that.

## 7. KILL RULE (verbatim from emci's spec, 2026-12-10)
Max 8 new trials, run ONCE on the frozen universe. If none is a CANDIDATE: write "STOP: no edge on free daily data" at the top of edge_report.md and in HANDOFF.md, leave the dials OFF, and propose nothing new. Also STOP a family if the 95% upper bound on its net expectancy is < +3% per trade (could not pay its costs even if real). Do not add setups, tickers, vendors or dials after seeing results; any new hypothesis needs a dated entry in PREREGISTRATION.md with source + mechanism and Em's explicit yes. Do not recommend paid data unless a free-data candidate reached t >= 2 AND the limit is clearly data quality.

## 8. Implementation notes fixed now
- "Cluster t" clusters by calendar month of entry (CR1). Bootstrap resamples months (2,000 draws, seed 20261210).
- "Independent bets" = months with a trade x effective names, where effective names = N / (1 + (N - 1) x rho) and rho
  is the average pairwise correlation of the labels across names (measured, printed).
- Power line: minimum detectable mean at t = 3 with 80% power = (3 + 0.84) x per-trade SD / sqrt(independent bets).
- "6 calendar years" = 2020-2025 as the spec says; the walk-forward test years are 2021-2025 (to 2025-11-30), and 2020
  is shown from the first training window for the per-year table only.
- Holdout 2025-12-01..2026-11-30 is read only with `--open-holdout`, once, after a family meets the bar on the test
  years; the opening day is logged.

## Dated entries

### 2026-12-10 (Calgary): Event Desk family E1, late-filing deadline (emci's explicit yes, 2026-12-10 12:36Z)
- Source: Bartov & Konchitchki (2017), "SEC Filings, Regulatory Deadlines, and Capital Market Consequences",
  Accounting Horizons 31(4); SEC Rule 12b-25 (Form NT 10-Q / NT 10-K: 5 extra calendar days for a 10-Q, 15 for a 10-K).
- Mechanism: the 10-Q/10-K deadline is a dated, public event (40/45 days after quarter end for large accelerated
  filers, 60/75/90 for a 10-K). A missed deadline (NT filing) signals accounting trouble or delay, and late filers
  have shown negative abnormal returns. Options may or may not price that dated risk before the deadline.
- Method: EVENT STUDY, not a model and not a Stats Lab trial. Free EDGAR data (filing dates, NT forms, acceptance
  times). Day 0 = the original deadline; marks = NT filing day, actual filing day. Per case: stock path vs QQQ/SMH,
  ATM IV path (2019+), straddle / call / put returns ask-in bid-out around the deadline. CLEAN (filed within the
  extension, nothing restated) vs REAL (missed the extension, restatement, auditor issue). n on every number,
  "RARE EVENT - low confidence" when n < 30.
- If it later suggests a trading rule, that rule needs its own dated entry here and counts as a trial.
- Slot: after the D4 fear-discount desk.

### 2026-12-10 (Calgary, 08:05 CST): E2, bad-news filing dip then recovery (emci's explicit yes, decision card 2026-12-10 13:57Z)
- **What was already seen (honest):** the Driver Lab mini test (PR #74/#75, descriptive) showed, on 7 names NVDA AMD
  MSFT MU AVGO JPM XOM over 2020-01..2025-11, that 8-Ks with keyword severity -2 (n = 79) dipped on Day 0
  (-0.31% vs SPY) and then rose +1.19% over days 1-5 (plain t 1.99) and +2.5% over days 1-20 (plain t 2.41).
  Those 7 names and that period are DISCOVERY data: shown beside the result, never part of the verdict.
- **Source / mechanism:** overreaction to negative firm-specific news followed by reversal (De Bondt & Thaler 1985;
  Tetlock 2011, "All the News That's Fit to Reprint", RFS, reversal after stale/over-weighted news). The literature
  mostly finds DRIFT after news-backed moves and reversal after no-news moves (Chan 2003, JFE; Savor 2012, JFE), so
  the prior is AGAINST this. A "no edge" result is expected and fine.
- **Event (frozen):** an 8-K or 8-K/A whose keyword severity is <= -2 under rules_id `fe1ae86d65`
  (driver_lab.filing_text.rules, PR #75 commit ec22ba3). Day 0 = first session that opens after SEC acceptance
  (America/New_York 09:30). No other filter, no tuning.
- **Trade (paper, shares, research only):** buy at the Day-0 close, sell at the close H trading days later.
  Label = stock return minus SPY return over the same days, minus 0.10% round-trip cost (5 bps each way).
  One open position per ticker: a qualifying event inside an open holding window is skipped.
- **Horizons:** H = 5 and H = 20 -> **2 new trials** (E2-5, E2-20), each run ONCE. They add to the trial counter.
- **Test universe (frozen list, names never used in discovery):** the watch-list groups `map`, `story`,
  `rocket_watch` as of today, plus the Edge v2 control pool (section 3, all 30 names), minus NVDA AMD MSFT MU AVGO
  JPM XOM and minus ETFs. A name is used only if SEC lists it with 8-K filings (foreign filers that file 6-Ks drop
  out) and the store has daily prices covering 2020-01-02..2025-11-28 (younger listings use what exists, >= 3 years).
  Every dropped name is logged with the reason. Survivorship: today's list; stated in the report.
- **Period:** 2020-01-01..2025-11-30. Holdout 2025-12-01..2026-11-30 is read once, only if the bar is met.
- **Bar (from section 6, adapted to shares):** net mean > 0; month-clustered t >= 3.0 counting every trial ever run;
  month-bootstrap 95% CI lower bound > 0; >= 400 independent bets (else UNDERPOWERED -> NOT YET); beats the
  unconditional baseline (same names, 1,000 shuffled-date placebos with the same count, real result above the 95th
  percentile); positive in >= 4 of 6 calendar years and after dropping the best 5% of trades; Deflated Sharpe
  probability >= 0.95; beta-adjusted alpha vs SMH and QQQ positive with t >= 3; not a BULL-RUN ARTIFACT (positive only
  in 2023-25); holdout same sign.
- **Kill:** the +3%/trade kill in section 7 is for option structures. For this share test: STOP E2 if the 95% upper
  bound of the net mean is < 0.20% (twice the round-trip cost). Either way the result is reported and the dial stays off.
- **Not in this test:** AI-read headlines (step 1c, unvalidated), options, sizing, any change to the rules above.

### 2026-12-10 (Calgary, 09:45 CST): E2 withdrawn as a standalone test, folded into the Event Desk (emci's decision, 2026-12-10 16:39Z)
- **Status:** E2-5 and E2-20 were **never run**. No E2 result on the test universe or the holdout has been seen.
  The only numbers seen are the discovery numbers already listed in the E2 entry.
- **Why:** the keyword event definition (rules_id `fe1ae86d65`) failed hand checks (about 1 in 3 flagged filings
  were real bad news), and the >= 400 independent-bet bar makes a standalone test likely UNDERPOWERED.
  emci: "No standalone underpowered test sitting in a queue - it earns its seat inside the pre-registration or dies honestly."
- **What happens instead:** the bad-news-then-recovery idea becomes candidate cells (bad-news event class x fear
  priced in x chain position) in the Event Desk pre-registration (roadmap phase 6), using validated reader labels.
  That entry needs its own date and emci's yes, and its trials count from the counter as it stands then.
- **Trial counter:** E2's 2 trials were registered but not spent. They are listed as WITHDRAWN, not as run.
  The PR #76 run-once guard stays in place; the `driver_lab.dip_test` dial stays off.

### 2026-12-10 (Calgary, 10:00 CST): year budget, calendar pilot, AI-race weighting (emci rulings 16:51Z-16:56Z)
- **Calendar pilot (descriptive only):** NVDA AMD MU MRVL SMCI, 2023-01-01..2023-12-31, plus the NVDA 2026-10..12 chain
  (already lived). 2023 is SPENT as a test year for every Event Desk / Quiet lane hypothesis. The pilot reports counts,
  calendars, draft chains, |move| sizes and failures; never a return sign, P&L or odds. Nothing it shows changes a rule;
  anything that looks tradable is written down as a hypothesis for a later dated entry.
- **AI-race regime:** starts 2022-11-30 (fixed before measurement). Pre-race comparison window 2021-01-01..2022-11-29
  (already used to freeze decay windows; no new year spent). Weighting ruling: AI-race years are primary for magnitude;
  pre-race only for mechanics (decay shape, stacking, paper vs talk) and regime-end stress, down-weighted and never
  pooled silently.
- **Year budget:** 2021-22 mechanics; 2023 pilot + AI-race measurement; 2024-01-01..2025-12-31 = the one-shot held-out
  test for Event Desk and Quiet lane cells; 2026 onward = live paper. Disclosure: step 0 / Driver Lab discovery already
  looked at 2020-01..2025-11 for NVDA AMD MSFT MU AVGO JPM XOM (descriptive), so those names are flagged as discovery
  names in any 2024-25 result.
