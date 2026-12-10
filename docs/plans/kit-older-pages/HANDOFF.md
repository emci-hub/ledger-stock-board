# HANDOFF — kit-older-pages

## Status
All three chunks built in this PR (draft). Not merged. Nothing for emci to set on Render (no dial).

## Done
- Shared bridge (`kit-bridge.css/js`), glossary page terms + `tipFor` + `[data-gloss]`.
- Overview, Strategy Lab, Watchlist, Accounts, one account, face card on the kit with ⓘ tips.
- Phone: tables stack into cards, watchlist sort menu, day tape folded.
- `test/kitPages.test.js`.

## emci checks
See PLAN.md "emci checks after merge".

## Later (ideas, not built)
- Face card chart is hard to read at 440px (small SVG labels in `stock-chart.js`).
- Today's-picks headline on an account joins tickers without a separator ("274.40AVGO stop") — existing renderer text, untouched here.
- Nav wraps to 2-3 lines on a phone; needs a phone menu in `site-nav.*` (shared with the board, so a separate PR).
- `/beta` page onto the bridge.
- Once the bridge is proven, slowly move renderers to native `.ui-*` markup and drop `practice.css`.
