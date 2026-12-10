# E2 label fix: 8-K keyword rule set 2 (2026-12-10)

## Why
Sample on emci's PC (AMAT MRVL CDNS ORCL APP CAT, 349 8-Ks, text only, no prices loaded):
- -3: 5 hits, 4 = "fraud" inside a for-cause definition in pay / separation agreements (5.02), 1 = auditor dismissal (4.01).
- -2: 12 random examples, all false alarms: 10 = any 5.02 that names the CEO ("said ..., CEO", "CEO pay ratio",
  bylaws "Chief Executive Officer") because the departure word was anywhere in the filing; 2 = "export controls"
  in code-of-conduct / forward-looking risk lists.
The E2 event (severity <= -2 under rules fe1ae86d65) therefore mostly measures "CEO named in an 8-K", not bad news.
The run-2 discovery hint (-2 bucket, n79, +2.5% d1-20) used the same labels, so it is weaker evidence than it looked.

## What changed (all behind dials, default off)
- `driver_lab.filing_text.rules_set` (1 = registered rules, id fe1ae86d65 unchanged; 2 = rules_v2).
- Rule set 2 keys: `near` (second word list within N chars), `same_sentence`, `unless_near`, `skip_docs` (EX-10
  contracts skipped for D4 rules), `ignore_spans` (2,500 chars after "forward-looking statements" / "risk factors" /
  "safe harbor" blanked), extra ignore phrases ("pay ratio", "for cause"), auditor dismissal -3 -> -1.
- `cache_text` (dial): stripped text gzipped under store/filings_text/raw/ (data root, never git); `text --rescore`
  re-scores from disk with no SEC calls. `save_every` checkpoints mid-ticker.
- `text-check`: hand-check sheet reports/text_check.md (random -3/-2 rows + text around the hit; no prices).
- `filings.predecessor_ciks.MRVL: [1058057]` (Marvell Technology Group, filed to 2021) so 2020 8-Ks are found.
- Rules were set from filing TEXT only. No price, return or outcome was looked at for these events.

## Protocol (needs emci's yes, kill rule)
1. PC: cache_text on, rules_set 2, score the sample names again, `text-check` -> emci marks ~30 rows OK/NO.
2. Bar to freeze: >= 80% of -2/-3 rows judged real bad news. Below that: fix once more from text, or drop E2.
3. Dated amendment E2a in PREREGISTRATION.md (edge-method-v2): new rules_id, everything else in E2 unchanged.
4. Full scoring (~2 h at <= 5 req/s, SEC allows 10/s), then E2 runs once.

## Re-check of set 2 (PC, 6 names + MRVL 2020 via predecessor CIK, text only)
-2 bucket: 18 rows, ~1 real. Leaks: merger-risk list before its "foregoing list of factors" marker (11), the same
export line in every quarter's guidance (4), planned CEO succession / officer leaving to be CEO elsewhere (2).
"departure" alone drove 70 of 78 "-1" rows. -> Rule set 3 (`rules_set: 3`): `before` spans, merger rule only on
1.02/8.01/7.01 with "terminated/mutually agreed to terminate" wording, `first_only_days` (a repeat of the same rule on
the same ticker within 200 days is not new news; `rule_hits` column keeps raw hits so this is idempotent), CEO rule
unless succession / another company / retire, export rule unless lifted / "takes into account", bare "departure" dropped.
`text-check --buckets -3 -2 -1` samples -1 rows too. Text is cached, so `text --rescore` costs no SEC calls.

## Power note
Under stricter rules, -2/-3 events are rare (0-3 per name in the sample). E2's bar needs >= 400 bets; the 78 names
with 8-Ks may give far fewer, which means "UNDERPOWERED - NOT YET" is the likely honest verdict even if labels pass.

## Set 3 hand check -> AI reader (2026-12-10)
26 names, 1,971 filings: -3/-2 rows 15/44 real (34%), -1 6/15. New leak kinds each round (bankruptcy-plan language,
look-backs, bylaws/5.07, footnotes about old events, "recall" as a verb, director bios). Keyword rounds stop here
(set 3 stays as the cached-text scorer). `filing_ai.py` (dial `driver_lab.filing_ai.enabled`, off): Claude Haiku reads
the cached text and returns new_info / category / tone / 30-word quote; severity from tone (config), never size.
Exam: `docs/plans/driver-lab/gold_8k_labels.csv` (59 hand-checked filing days; emci may edit). `filing-ai --gold`
labels only those, `filing-ai-check` scores day-level agreement; need >= 80% before `use_as_severity`.
Leakage audit (agreement before vs after the model's training cutoff) before any test uses the labels.
Also `spill-days` (descriptive): neighbours' excess move, x-normal, prior correlation and 10-K link on chosen days.
