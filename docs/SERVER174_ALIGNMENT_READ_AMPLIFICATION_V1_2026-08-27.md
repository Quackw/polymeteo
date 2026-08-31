# Server174 Alignment Read Amplification V1 — 2026-08-27

Status: `PROVEN` root cause and runtime repair.

Activation boundary: `SERVER174_ALIGNMENT_READ_AMPLIFICATION_V1_20260827T073952Z`.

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

## Runtime activation

The old immutable release was not edited. A hard-link clone was created at
`/opt/polymeteo_releases/20260827T0739Z_alignment_read_v1`; only
`monitoring/alignment_metrics.py` received a new inode. The `current` symlink
was switched atomically and the collector was restarted once. Rollback target
remains `/opt/polymeteo_releases/20260812T1012Z`.

The first station cycle completed naturally. Day-state floor restoration
preserved station-day maxima, the collector remained active with
`NRestarts=0`, and memory settled near 130 MiB after normal maintenance.

A comparable post-repair ten-second kernel trace measured about 1.7 MB from
the hourly alignment journal instead of about 211 MB: roughly a 99% reduction.
The complete post-repair traced file volume was below 10 MB per ten seconds;
the prior dominant read amplification was absent.

After a 180-second same-PID interval, the canonical resource radar measured
about 1.31 MiB/s of logical reads versus 15–20 MiB/s before repair. Its status
was `ok`, alerts were empty, executor memory was about 128 MiB, failed units
were zero and `NRestarts` remained zero after the controlled restart.

Server174 naturally published generation
`executor-state-2026-08-27T074915Z`; Server68 pulled it successfully at
07:49:32 UTC with status `ok`, manifest age four seconds,
`shadow_only=true`, and `live_trading_allowed=false`.
