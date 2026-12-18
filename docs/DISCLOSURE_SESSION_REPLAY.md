# Point-in-time disclosure replay (offline research only)

The input must be an authorized, immutable snapshot log and a complete,
verified venue calendar for the period, including reduced hours. Current
RSS output is not evidence of historical availability. Prefer the DART
receipt number or SEC accession number as the source ID. No ticker is
inferred from a title; verify the listing mapping separately.

Input JSON contains `session_closes` (offset-aware ISO timestamps) and
`events`. Each event has `source` (DART or SEC), `event_id`, `symbol` and
`first_observed_at` (from the captured snapshot log, not copied from filing
metadata). Supply exactly one of `published_at` (trusted offset-aware
timestamp) or `filing_date` (exchange-local date in YYYY-MM-DD).

```sh
python -m src.disclosure_session_replay --market KR --input snapshot.json \
  --as-of 2026-12-08T15:30:00+09:00
```

Each event is assigned to the first verified closing session strictly after
it was observed. Date-only records also skip the entire filing date. Events
outside the known calendar window stay unassigned. Later duplicate/conflict
snapshots never rewrite earlier observations; unresolved simultaneous
first snapshots are excluded. Re-run with each fold's own as-of cutoff.
No-data assignments are not confirmed zero-event observations. Before
using them as model features, verify archive coverage and issuer mapping
and compare a pre-frozen feature policy with the same baseline folds.
No data is fetched or published, and no trading claim is made.
