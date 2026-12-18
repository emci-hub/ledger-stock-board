# Phase 3 UI spec (draft, written 2026-12-18, Calgary time everywhere)
Desktop + iPhone Safari. $0, display only, nothing here changes a number. Built from what the tests earned, not from the brief's wishes.

## What the brief gets challenged on (checked against the code and results)
1. **"Up / Steady / Down odds"** cannot show Up or Down odds: direction stays 50/50 (AUC 0.498, RED; no bucket reached n >= 30 because witness events do not exist yet). Show **"Big move likely: X%" and "Quiet day likely"** from the size model (arm E, GREEN vs base rate but not vs plain volatility on 36 names), with "direction: 50/50, no lean" printed on every card. Up/Down counts appear only inside a closed-case pool at n >= 30 with a Wilson band.
2. **"Feel" / Market Weather** did not earn a place (SW vs S +0.0026, lower bound -0.0033). It ships as a labelled context strip ("context, not a forecast") showing the numbers (SPY/QQQ/SMH gap at 7:30 AM Calgary, VIX prior close and 1-day change, AI breadth), never as a score or a colour that implies prediction.
3. **Linked names**: spillover numbers are parked (0 edges survive SMH removal). Show the sourced relationship list (documented vs documented_secondary vs unverified), each with the source link and retrieval date; no "moves with" percentages.
4. **Speaker card**: no sourced events yet. The card exists as an empty state: "No usable events yet" and, once fed, "too few cases" below n = 15. Power level and style are labelled "judged by Claude, not measured".
5. **Institution calendar** (OPEX, quad witching, month/quarter end, 13F due dates, SPY realized-vol percentile): the lean model did not beat C, so these are a plain date list ("known dates"), not a model input. The vol gauge is labelled "estimate of systematic-fund pressure", never "CTA positioning".

## Components
- **Stock card header:** ticker, as-of time in Calgary ("price as of Dec 17 close, 1:00 PM MT"), STALE badge (live on /signals) when the run is more than one weekday old, "split + dividend adjusted" label next to every price.
- **Big-move meter:** one number and a plain sentence; band shown as a range; "thin sample" when the name has fewer than 60 sessions.
- **Weather strip (context):** four small tiles, each with its time stamp; collapsed on iPhone behind one tap.
- **Event calendar:** list grouped by day, columns time (Calgary), event, source badge; importance is shown only where we have a measured class (earnings, leader 8-K); everything else "no measured effect".
- **Speaker/Witness card:** name, role, power 1-3 (with basis), prior stance (with its date and source), track record (n, median move vs SMH, % up with Wilson band) or "too few cases".
- **Linked names:** sourced relationship rows, grouped documented / secondary / unverified.
- **Evidence drawer:** every number has a drawer: source URL, retrieval date, the test it came from (prereg amendment, verdict, sample size), and "what would change this".

## Mobile (iPhone Safari)
Single column of stacked cards; tap targets at least 44 x 44 px (Apple's guideline; the Apple page could not be opened by this session's fetch, so the 44-point figure is UNCHECKED, while WCAG 2.2 AA minimum of 24 x 24 CSS px was opened and confirmed); sticky header with ticker + as-of only; drawers are bottom sheets; no hover-only information; text at least 16 px so Safari does not zoom on focus.
**Motion:** wrap every transition in `@media (prefers-reduced-motion: reduce)` and drop it there (MDN confirms the feature). No animation carries information.
**Honest gamification only:** streaks and badges may count what is real (days since the last stale run, paper tickets graded, calibration hit-rate by band). No "wins", no confetti, no score that rises on engagement; every badge shows its n.

## Research check (pages actually opened, 2026-12-18)
- TradingView economic calendar: per event time, country, importance bars, actual / forecast / prior; filters for country, importance, period, category, time zone. https://www.tradingview.com/support/solutions/43000759911-economic-calendar-track-all-major-market-events/
- Koyfin earnings calendar: search, watchlist and ETF-constituent views, past earnings data. https://www.koyfin.com/help/earnings-calendar-feature/
- WCAG 2.2 target size minimum: 24 x 24 CSS px with a spacing exception. https://www.w3.org/WAI/WCAG22/understanding/target-size-minimum.html
- MDN prefers-reduced-motion: values `no-preference` and `reduce`. https://developer.mozilla.org/en-US/docs/Web/CSS/@media/prefers-reduced-motion
- GAP (not opened): Apple Human Interface Guidelines 44-point target (the page needs JavaScript); no source checked for a "Feel" gauge or Up/Steady/Down odds design in a retail app; no source checked on gamification effects. Treat the corresponding lines above as design choices, not findings.
