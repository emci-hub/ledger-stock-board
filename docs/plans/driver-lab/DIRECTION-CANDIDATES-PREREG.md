# Direction candidates: two pre-registration DRAFTS (2026-12-19, before any result)

Status: DRAFT, docs only. Nothing here is built, run or shown. Direction stays "50/50, no lean" on every page until a candidate passes its own bar below
(emci's ruling 2026-12-14: size first, direction earns a lean or stays 50/50). No dial, no switch: if a candidate passes, the lean is a separate, reviewed change.
Data: stored only ($0). Window and year budget follow the existing rule: 2021-22 mechanics, 2023 spent (pilot), 2024-25 ONE-SHOT test, 2026+ live paper.

## D1. Post-earnings drift (PEAD)
**Question.** After the first reaction, does the sign of an earnings surprise predict the direction of the next stretch?
- Population: the AI-complex universe, earnings days from `store/earnings` with a stored `surprise_pct`. Day 0 = first session the result is public (same rule as the Event Desk).
- Outcome: abnormal move from the close of day 1 to the close of day 21 (day 2..21), minus SPY over the same days. Day 0 and day 1 are the reaction and are excluded.
- Groups: surprise tercile cut points frozen on 2021-22 only (top third = positive, bottom third = negative; middle third ignored).
- Statistic: mean abnormal move, positive group minus negative group, with a weekly block bootstrap (earnings clustered in the same weeks share a draw), 10,000 draws, seed 20261219.
- Bar (frozen now): at least 60 events per side in the test window; difference >= +1.0 percentage point AND the 95% band excludes 0 = GREEN; difference > 0 and band includes 0 = YELLOW; otherwise RED. Fewer than 60 per side = YELLOW "too few", never GREEN.
- Known context (told to emci, not yet checked on our data): published work finds this drift has shrunk over time in large, heavily covered stocks. A RED here is an expected, acceptable result.
- Test: 2024-25 one shot. If GREEN, the next gate is live paper in 2026 (no on-screen lean before that). One run; changing any setting afterwards is a new trial.

## D2. Bad-news dip recovery
**Question.** After a confirmed bad-news filing, does the stock recover over the next 5 to 20 sessions more than a matched quiet day would?
- Honest history: E2 was withdrawn as a standalone test (2026-12-10) and folded into the Event Desk cells. A descriptive look on one name set already saw a recovery (about +2.5% over 20 days, t 2.41, XOM-led). That sample is SPENT for this question and cannot be the test.
- Population: events the current reader stamps CONFIRMED bad (grade 7+, quote verified) on the AI-complex universe. Watch-tier and keyword-scored rows are excluded.
- Outcome: abnormal move day 1..5 and day 1..20 after day 0, minus SPY. Control: for each event, 5 matched non-event days for the same stock (same month-of-year bucket, within one volatility tercile), drawn with seed 20261219.
- Statistic: event minus control mean abnormal move, weekly block bootstrap, 10,000 draws.
- Bar (frozen now): at least 40 CONFIRMED-bad events in the test window; day 1..20 difference >= +1.5 points with the 95% band excluding 0 = GREEN; band includes 0 = YELLOW; difference <= 0 = RED. Fewer than 40 events = YELLOW "too few", never GREEN. Counts are expected to be small (the reader finds few CONFIRMED-bad days), so a "too few" result is the likely one.
- Test: 2024-25 one shot, then 2026 live paper. The 5-day and 20-day horizons are reported together; only 20-day gates.

## Rules both share
- Leans are never shown without a GREEN here AND a clean live-paper stretch. YELLOW and RED stay on the map as they are (same rule as the timeline model).
- Report plainly, with n and the band, even when the answer is "no edge".
- A third candidate (insider-buy clusters) is NOT registered: our stored Form 4 data (NVDA pilot) has no buys, so there is nothing to test yet.
