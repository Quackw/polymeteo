# Server174 Alignment Read Amplification V1 — 2026-08-27

Status: `PROVEN` root cause; code repair tested and semantically compared;
runtime activation requires an atomic Server174 release switch and controlled
collector restart.

## Root cause

`AlignmentMonitor.compute()` loaded the entire append-only
`alignment_metrics_hourly.jsonl` for every station calculation. Immediately
afterwards, hourly deduplication loaded the entire file again even though it
only inspected the last 2,000 rows.

At diagnosis time the hourly journal contained 85,846 rows and was about
70.6 MB. A ten-second kernel trace attributed:

- about 211 MB to `alignment_metrics_hourly.jsonl`;
- about 42 MB to `day_state.json`;
- about 6 MB to `alignment_metrics_daily.jsonl`.

Physical disk reads remained zero during the focused sample: the repeated work
came from page cache. An eight-second packet comparison saw only about 58 KB of
incoming network data while executor `rchar` grew about 77 MB, disproving the
earlier network hypothesis.

## Code repair

- Hot alignment calculations use a compact, process-wide cache of the last
  20,000 hourly rows. Only the four fields used by the 24-hour/7-day and anomaly
  calculations are retained.
- The 20,000-row window currently starts on 2026-08-10, more than twice the
  required seven-day horizon for the canonical station fleet.
- Append operations update the cache in place.
- Hourly/daily deduplication reads only the exact 2,000-row tail it already
  inspected logically, rather than parsing the whole journal.
- `load_hourly_history()` remains unchanged for callers that explicitly need
  the complete archive.

No forecast, source priority, Transition V2, probability, exact-next, sizing,
fees, owner, TP, position, settlement or PnL rule changes.

## Proof before activation

- Real 85,846-row Server174 journal comparison: all 24-hour and 7-day alignment
  rates matched for all 55 station identifiers; mismatches `0`.
- Anomaly verdict from full history and bounded history matched.
- Profile tests: 10 passed.
- Full suite: 6270 passed, 29 skipped.

## Activation rule

Do not edit the active immutable release in place. Create a hard-link clone of
the current release, replace only `monitoring/alignment_metrics.py` in the new
release, atomically switch `/opt/polymeteo_releases/current`, and perform one
controlled collector restart with rollback to `20260812T1012Z` on any health,
freshness, identity or metric regression.
