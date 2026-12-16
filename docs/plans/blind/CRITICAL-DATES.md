# Critical-dates board: free-source assessment and build (emci 2026-12-15, auto-recommend rule, $0)
## Which date types can the app source free?
| Date type | Free source | Status | Notes |
|---|---|---|---|
| Earnings | Finnhub free `/calendar/earnings` (already in `league_calendar.py`, one call per run, key in env) + our own report history in `store/earnings` | **Built** | Window raised from 21 to 150 days so far-out reports show. Far dates are the company's estimate until confirmed; shown as the source gives them. |
| Fed / CPI / jobs | `calendars/macro_us.csv` (public Fed/BLS dates) | Exists | Market-wide, not per stock; not on the per-stock board yet. |
| Congressional hearings and testimony | Congress.gov API committee-meeting endpoint: free key (api.congress.gov/sign-up), detail record has date, title, status (Scheduled / Postponed / Canceled), committees, witnesses | **Feasible, not built** | List endpoint filters by *update* date, not meeting date, so the pipe polls recent updates and keeps meetings dated today or later. A company link is a keyword match on title and witnesses (labelled "reported, keyword match"). Rate limit not stated on the pages I read: check the official docs before the first pull. Needs emci to create a free key. |
| Court dates (suit hearings) | CourtListener API (free account; new-user limits read from its docs: 5 per minute, 50 per hour, 125 per day) | **Manual** | Docs do not say scheduled hearings are exposed, only docket content. Stays manual. |
| Deadlines in letters (preservation, SEC response) | None (they live in the letter text) | **Manual** | |
| Lock-ups | IPO calendar (Finnhub free, endpoint not verified here) gives IPO dates; the real term is in the prospectus text on EDGAR | **Manual now** | A 180-day guess would be an invented date; parked until the prospectus text is pulled. |
| Conferences (GTC etc.) | Company investor-relations pages, no structured feed | **Manual** | |
| New 8-K / 10-Q filings | EDGAR | Past only | Already feeds the blind doors; forward filing dates are not announced. |
| Committee-chair changes, healing windows | None | **Manual** | |

## Smallest build (done in this PR)
- `calendars/critical_dates.csv`: seeded manual rows (emci's NVDA list); `source` and `added` required per row or the row is skipped; `when_text` keeps emci's own wording; "late Feb / March / May / June-July" are flagged approximate, get no day-count door and no implied move, and never stack.
- `crowd_data/league_critical.py`: per stock next date, days away, good/bad/wait stamp, both doors with counted chance and move each way (or "too few"), options-implied move for exact dates, cluster warning (3+ dated items in 7 days; size flag, no direction), one combined list sorted by date.
- `/calendar` page (site login): "One calendar" and "By stock" views, "My list only" toggle, stacked cards on phones, table-like rows on desktop. Reads `structure.calendar` from `/api/events`, so the existing sync carries it with no new endpoint.
- Watch list = `league.anchor.timeline.critical.watch` plus the named pillars (edit freely; no holdings feed exists).

## Picks (logged)
- Seeded rows feed only this board, never the two-day morning read (kept unchanged, tested).
- Congress.gov pipe is the next small build and needs emci's free key; everything else here works without it.
