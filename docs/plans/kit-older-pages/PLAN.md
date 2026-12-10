# Older pages onto the shared UI kit + plain-English tips — PLAN

emci (2026-12-10): move Overview, Watchlist, Strategy Lab, Accounts (and one account) and the face card
`/stock/:ticker` onto the shared UI kit (`public/ui-kit.css`, PR #51) and the glossary ⓘ pattern
(`public/glossary.js`, PR #66) so non-trader family can read them. Keep the dark theme. Fit Chrome desktop
and iPhone Pro Max (~440px). **Do not touch the family board** (`/board`). emci: "I'll go with all your
recommendations", so Step 0 and the build ship together in this one draft PR (same as PR #51).

## Decisions (made here, per emci's standing yes)
| # | Fork | Chosen | Why |
|---|---|---|---|
| K1 | Rewrite every renderer on `.ui-*` markup, or a bridge stylesheet | **Bridge**: `public/kit-bridge.css` restyles the old classes with kit tokens, scoped to `body.kit-bridge` | The renderers hold the data rules (never drop an id, `null` = unavailable). A restyle can't break them; a rewrite of ~2,500 lines could. |
| K2 | Where the long help text goes | Plain label stays visible; the explanation moves behind an ⓘ | The Lab and Watchlist printed a sentence under every label, which made the watchlist table 1,080px+ wide and the Lab tiles cluttered. |
| K3 | Whose words go in the bubble | Page's own sentence where it already had one (accurate, page-specific); trader's term on top from the shared glossary. New terms added to `glossary.js` only. | One glossary file (rule 2), no reworded facts. |
| K4 | Wide tables on a phone | Every `data-table` / `wl-table` stacks into small 3-column cards ≤720px (labels copied from the header by `kit-bridge.js`). Watchlist gets a "Sort by" menu on phone (headings are hidden there). Day tape folds by default on phone. | No sideways scrolling on an iPhone. |
| K5 | Face card canonical labels | Unchanged character for character (Section A rule 1). ⓘ added after Modifiers, Chart, Reversion, Play boxes, Next gate, Case. | Spec is law. |
| K6 | Config dial? | None | Display only: no number is calculated or changed (project rule: dials are for calculation changes). |
| K7 | Nav | Not touched | `site-nav.css` is shared with the family board. |

## In scope (built)
1. `public/kit-bridge.css` + `public/kit-bridge.js` (new). Hero, banners, cards, pills, tiles, segmented tabs, tables → kit look. Phone stacking. `kitTip()` / `kitGloss()` helpers.
2. `public/glossary.js`: +41 page terms (words only), `tipFor(key)`, `[data-gloss]` hydration.
3. Overview (`index.html`, `overview.js`), Strategy Lab (`lab.html`, `lab.js`), Watchlist (`watchlist.html`, `watchlist.js`), Accounts + one account (`accounts.html`, `account.html`, `practice-detail.js`): kit + ⓘ tips, a few labels in plain words ("Worth now", "vs the market (SPY)", "Sell if it falls to", "Money over time").
4. Face card (`stock.html`, `stock.js`, `stock.css`): kit cards, glowing total-rank tile, ⓘ tips.
5. `test/kitPages.test.js`: pages load kit + glossary, board doesn't, bridge rules all scoped, every glossary key used exists.

## Not in scope
Family board (`board.html`), `/beta`, `/archive`, `/dev-status`, `site-nav.*`, `theme.css`, `practice.css`, any server route, any number.

## Chunks
Built in one session (emci's go was given up front). Chunk 1 shared bridge + Overview/Accounts; chunk 2 Watchlist + Lab; chunk 3 face card. All in this PR.

## Done check
`npm test` (141 tests: all pass, 1 pre-existing TODO for F2). Screenshots in this folder: `desktop-*.jpg` (1440px) and `iphone-*.jpg` (440px), incl. a tip open and the watchlist phone cards.

## emci checks after merge
On the phone and in Chrome: open `/`, `/lab`, `/watchlist`, `/accounts`, one account, `/stock/<a ticker with a record>`. Tap a few ⓘ. On the phone, the watchlist "Sort by" menu and the stacked cards. `/board` should look exactly as before.
