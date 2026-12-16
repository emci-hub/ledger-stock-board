# Blind walk-forward results (run 2026-12-16 10:53-10:58 PC time, code 6eb7a80, as-of table, histogram booster)
Window 2025-01-02 to 2026-12-07, 93 tickers, 44,666 ticker-days. 97 sections each for direction and size, 242 s for the walk-forward (was a multi-hour estimate). Doors: 17,197 events loaded, 4,075 scored.
Leak fixes in force: move scale expanding from earlier quiet days, news decay at priors, pillar weights re-measured monthly (13 months, 10,575 rows with a pillar dose). Known remaining: case-path columns (cone, spill, chain) come from the full pipeline.

| Head | Result |
|---|---|
| DIRECTION | No edge. boost RED -0.007 (-0.018..+0.003) AUC 0.498; ridge RED -0.010 AUC 0.502; counted RED, 5% coverage, sniper NO EDGE (50% vs 49%). Stay 50/50. |
| SIZE (34% of days big) | boost GREEN +0.093 (+0.080..+0.106) AUC 0.656, beats dumb volatility (+0.062); top-10% days 58% big vs 34%; ECE 0.033. By period: 2025 +0.063, 2026 +0.119 (both halves of each positive). |
| TRUST | Nothing. own confidence YELLOW AUC 0.505; meta model RED AUC 0.496. |
| BOTH DOORS (earlier same-class events, shrunk toward 50/50) | No class GREEN. earnings YELLOW +0.002, leader change YELLOW +0.003, results/deals/other RED; distress too few (14). Expected move each way beats a naive same-size guess in every class (all: 3.85 vs 4.42 %). Doors stay 'too few / no verdict' for percentages. |

Notes: the audit section of this run read NaN not the `*_missing` flags (fixed in 5952520); re-run for a true audit. 20-day label still not in the table.

## Fixed missing-data audit (rerun 2026-12-16 11:35 PC time, share of rows missing per year, 2022/2023/2024/2025/2026)
talk_missing 100% every year; reco_missing 100% every year; pcr_missing 100% every year; iv_missing 78/78/74/60/58%; iv_runup_missing 99/97/97/93/93%; surprise_missing 46-49%; size_missing 12-15%; cone_missing 100/94/93/93/97%; tag_missing 100/100/100/96/1%. (fil_have was read as NaN, fixed after this run: it is a have-flag.)
**So the SIZE result rests on volatility, size and the IV that exists, not on news.** The headline/talk, analyst and put-call columns are empty in every year of the table, including 2026 although headlines exist: `timeline_model.build_table` does not pass the `talk` frame to `dataset` (the older model path does), so the table never gets it. To fix in the follow-up PR; it changes live feature inputs, so it is not slipped into this one.
