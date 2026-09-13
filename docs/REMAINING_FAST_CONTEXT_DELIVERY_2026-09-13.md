# Remaining-final shadow: fast context delivery

Installed on server68 on 2026-09-13 at 10:40:51 UTC. This changes only the
existing remaining-final shadow consumer, not paper admission or canonical
weather/market snapshots.

## Confirmed defect

The fast hourly diagnostic producer had already accepted newer bound METARs,
but remaining-final shadow continued reading current temperature only from the
five-minute passport. On LTFM/LTAC at 10:28 UTC, the matching fast context
contained 10:20 observations while the consumer still used 09:50. The canonical
path caught up at 10:31. This is separate from airport publication latency.

## Repair

`core/remaining_context_observation_v1.py` validates the fast context's passport
hash, generation, reader report hash, operational-only role, station/local day,
raw METAR identity, temperature, causal clocks and unchanged 1800-second age
limit. Only a strictly newer whole record replaces current temperature in an
in-memory copy for shadow evaluation. It does not replace maxima, settlement
source authority, other variables' clocks or paper probabilities.

A mismatch keeps the passport route with an explicit reason. HKO stays excluded
from this adapter. A faster shadow result can use a later information cutoff
than the canonical comparison; that comparison alone is not a model ablation.

## Evidence and operational scope

- 98 focused tests passed, including all ten airports and Fahrenheit boundaries.
- 30 real archived input cases replayed; seven newer-record selections;
  maximum and authority unchanged. Original passport serialization SHA verified.
- Isolated server canary followed by ordinary service executions at 10:41:17,
  10:41:30 and 10:46:24 UTC, all exit 0. First transitional generation had no
  available output; the following context update restored it. No manual
  tightening or relaxation of admission occurred.
- Active release: `/opt/weather-hunt/state/server68/remaining-final-fast-context-20260913`.
- Override: `/etc/systemd/system/weather-remaining-final-shadow-v1.service.d/90-fast-context.conf`.
- Old release and original unit preserved. Remove only this override and reload
  systemd to revert on the next ordinary trigger; do not alter evidence databases.
- Paper admission SHA remains
  `bafebc027df37d7064d9db51797f5e0b6f49f72791d8e99b94ece6534044aca6`.

Detailed local evidence: `outputs/freshness_repair_20260913/REPORT.md`,
`history_all.json`, `real_replay.json`, `installation_acceptance.json`,
`deployed_manifest.json`, `live_cycles.jsonl`, `after_cycles.jsonl`.

## Remaining limits

This does not increase airport publication frequency or prove calibrated
probabilities/profit. Runtime use of the new code is proven; the time advantage
of its newer-record branch is demonstrated in archived inputs and still needs
measurement on subsequent new live observations. Some international records
regularly exceed 30 minutes. Recorded NWS receipt clocks are not uniformly
first-seen timestamps, limiting exact historical latency estimates.

Separate failures remain: training refresh OUTPUT_SIZE_CAP (three temporary
SQLite copies total 296173568 bytes), research METAR model identity, post-lock
stale input and a research queue child failure. They were investigated but not
changed by this delivery repair.
