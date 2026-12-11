# Driver Lab, Part 7 step 1: driver classifier, event tables, calendars, regime tags

emci's go: 2026-12-10 13:07Z (decision card "Yes, step 1 next"), plus 13:10Z (event scope + spillover).
Stacked on PR #74 (step 0). Descriptive only: no pass/fail, no trading rule, no model, not a trial.
Not financial advice, research only.

## What it adds (every piece behind a dial, default off)
| Piece | Dial | What it does |
|---|---|---|
| SEC fetch keeps `cik`, `accession`, `primary_doc` | none (more columns, no number changes) | Evidence links; a missing older-filings page now FAILS the ticker instead of silently cutting history (suspected XOM gap) |
| Filing-text keyword severity | `driver_lab.filing_text.enabled` | `driver_lab.py text` reads each relevant 8-K's primary doc + exhibits, stores ONLY keyword hits, severity and a driver hint in `store/filings_text/<T>.parquet` |
| Use that severity | `driver_lab.filing_text.use_severity` | Severity of a scored 8-K = its keyword severity instead of the by-type default |
| Earnings dates from 8-K Item 2.02 | `driver_lab.earnings_fallback.enabled` | Fills missing report dates (MSFT/AVGO gaps); timing from SEC acceptance time; mid-session = unknown, skipped |
| Frozen windows | `driver_lab.freeze.enabled` | Decay windows measured on 2020-2022 only, saved to `store/driver_lab/windows.json`, never overwritten without `--refreeze`; report covers 2023+ only |
| Driver classifier | `driver_lab.classifier.enabled` | `driver_lab.py tag`: per ticker-day drivers (D1, D3, D4, D5, D6, E1, NEWS, SPILL), scope (WORLD/SECTOR/COMPANY), reasons, evidence links, UNEXPLAINED flag |
| Spillover | `driver_lab.classifier.spillover.enabled` | A pillar's own event (NVDA, MSFT) tags names whose daily moves correlated >= 0.6 with it over the 120 sessions BEFORE Day 0; related vs unrelated compared |
| Empty desk tables | `driver_lab.event_tables.enabled` | `fear_events` (Appendix B fields), `deal_events`, `catalyst_events`, `world_events`: schemas only, filled later with verified cases |

## Rules kept
- Only what was known at the open: unscheduled events never tag a day before they were public; spillover relation uses
  data ending the day before Day 0. Tests check both.
- Missing = null: no keyword hit = severity unknown, not 0; unknown earnings timing = skipped.
- Text is never stored (personal-use + public repo): hits and links only.
- Windows used for any later pass/fail come from the frozen 2020-2022 file.

## Not in this step / known limits
- No negation handling in keywords ("no going concern doubt" still hits); every hit is listed for checking.
- World events (COVID, war, tariffs) have a table but no rows: each needs a verified, sourced date first.
- D2 volatility is a Stats Lab feature, not a day tag. D7-D9 parked (paid / minute data).
- News beyond SEC (president posts, GDELT tone, Wikipedia views): later step.
- XOM history: fix is diagnostic (logs pages, fails loudly); the PC run shows the real cause.

## PC run (ask emci first)
```
python crowd-data\fetch_filings.py --tickers NVDA AMD MSFT MU AVGO JPM XOM
python crowd-data\driver_lab.py text --limit 5
python crowd-data\driver_lab.py text
python crowd-data\driver_lab.py tables
python crowd-data\driver_lab.py tag
```
Dials in config.local.yaml first. Pilot (`--limit 5`) prints seconds per filing and the time for the rest.

## Step 1b (emci 13:16-13:17Z): relationships + government
| Piece | Dial | What it does |
|---|---|---|
| 10-K relationship map | `driver_lab.relations.enabled` | `driver_lab.py relations`: each universe 10-K, which other universe names it mentions, nearest relation word (competitor / customer / supplier / partner), "% of revenue" in the same sentence. Dated by the filing; links + EDGAR URL only stored |
| Links in spillover | `driver_lab.relations.use_in_spillover` | Spillover table split by the 10-K link known BEFORE Day 0 |
| POLICY events | `driver_lab.policy.enabled` | `driver_lab.py policy`: Federal Register (BIS chip/computing rules, AI/semiconductor/tariff executive orders, tariff proclamations). Sector + sign by keyword rules; both/neither = unknown |
| POLICY in tags | `driver_lab.policy.use_in_tags` | POLICY driver on tickers in the matching sector (SECTOR) or all (WORLD tariffs). Day 0 = next session after signing (time unknown) else publication day |
| context_notes table | `driver_lab.event_tables.enabled` | Moat / government stance as dated human-judgment notes with a source, label "not a model input" |

Not covered: CHIPS Act awards (no clean dated API), president posts (news layer). A frozen windows file made before
POLICY existed has no POLICY window (fallback 0..3) until `tag --refreeze`.
Fix in 1b: a mixed event frame (spillover rows) made every other event use the fallback window; tags from 8e98b49
with spillover on must be re-run.

## Step 1c (emci 13:25-13:29Z): AI news reader
| Piece | Dial | What it does |
|---|---|---|
| Headlines | `driver_lab.news_ai.enabled` | `driver_lab.py news-fetch`: Alpha Vantage NEWS_SENTIMENT per ticker in 90-day windows, 20 calls a run (resumable), `store/news/<T>.parquet`. AV's own sentiment kept separate |
| AI tags | same | `driver_lab.py news-tag [--limit N]`: one Claude model (Haiku 5.5, effort low, JSON schema) returns event type, scope, direction, related tickers, confidence, reason. Cached by url. Key from ANTHROPIC_API_KEY or `ant auth login`; never stored |
| Measured impact | same | Report table: median Day-0 \|move vs SPY\| in x-normal units per (type, direction), uncapped, plus how often the stock moved the way the headline pointed |
| Hand check | same | `driver_lab.py news-check` writes a 150-headline sample to label; run again for agreement (need 0.8). Second model + judge only if it falls short |
| AI events in tags | `driver_lab.news_ai.use_in_tags` | Confident tags (>= 0.6, not NOT_NEWS) become events at the first open after publication |

Cost: about $0.14 per 1,000 headlines on Haiku 5.5. Not done: second model / judge, president posts, GDELT, Wikipedia views.
