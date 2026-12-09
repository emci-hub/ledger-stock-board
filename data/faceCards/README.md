Face-card assessment records, one `<TICKER>.json` per stock (Stock Desk Phase 1).
Shape: see `lib/faceCard/record.js` and `test/fixtures/nvda.json`.
Phase 2 moves these into Turso tables (assessment_records). Until then, a record
lands here only by an owner-approved commit. Empty folder = every card says
"no assessment record yet", which is the correct outcome.
