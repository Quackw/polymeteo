# Server68 healthcheck authority and observer-timeout closure V1 — 2026-08-29

## Verdict

The legacy failed-unit tail is closed without weakening paper/fleet evidence.
`weather-hunt-healthcheck.service` now owns observer-loop liveness only. A
fresh but `BROKEN`/`NEEDS_EVIDENCE` downstream paper verdict remains printed as
an explicit warning and remains authoritative in `PAPER_EVIDENCE_HEALTH.json`,
the fleet report and both deadmen; it no longer recursively fails the
collector healthcheck and invokes recovery.

A second independently observed restart source was also closed. A bounded
30-second timeout in the derived `build_execution_timing_proof_board` had been
classified as failure of the entire source observer. The live and hot-city
loops now retain that timeout as incomplete warning evidence. Unknown required
steps, additional failed steps, stale loops and source failures remain fatal.

## Production proof

- Before repair, the healthcheck repeatedly exited `2` solely because
  `PAPER_EVIDENCE_HEALTH.json` was `BROKEN`; its recovery condition correctly
  refused to restart fresh loops, but the failed unit fed topology back into
  paper health.
- After the authority split, explicit and natural healthcheck cycles exited
  `0`. Logs retained `intentional_live_hardening_block`, `status:running` and
  `PAPER_EVIDENCE_HEALTH.json:overall_status:broken` as warnings.
- Topology moved from one monitor alarm to `0`; failed-last-run units are `0`,
  shared write targets are `0`, and the only two `NO_EVIDENCE` units are the
  atomic passport and natural paper bridge inside their honest 24-hour OOM
  stability window.
- The source-lead remote pull had one fail-closed
  `REMOTE_RESULT_MANIFEST_INVALID`; its next natural minute cycle published a
  verified immutable generation successfully. No code change was needed.
- A production-function timeout canary returned `warning` for
  `build_execution_timing_proof_board` and `error` for an unknown required
  step. One controlled observer restart loaded the new classification; the
  main service stayed active afterwards.
- The next natural generation exposed four transient AppleDouble `._*.py`
  files to the integrity scanner. The four 163-byte metadata files were moved
  recoverably into the rollback backup; a fresh integrity audit has
  `bad_python=0` and only the expected `hardening guard is block`. The event
  also proved that the old hardening classifier could hide an additional
  blocker. It now fails closed unless the structured blocker list is exactly
  `hardening guard is block`.
- The restricted storm-context pull had repeat SSH `255` failures on its only
  attempt. It now has two bounded attempts with a one-second retry delay,
  preserves the previous output on total failure, and still rejects invalid
  schema/safety payloads without retry. The canonical and installed unit are
  identical; the canary and two subsequent natural pulls completed
  successfully with 50 rows.
- The temperature-ladder capture verifier then failed one cycle with only
  `snapshot_stale`: its US snapshot was about 7.9 minutes old when the check
  started, but crossed the 10-minute limit while the 90-MB primary snapshot
  was scanned under `CPUQuota=5%`. This was neither invalid JSON nor OOM.
  Freshness now uses the start of each individual file read; if an atomic
  replacement has a capture time newer than that clock, it still uses the
  post-read clock. The canary passed with ages `2.067/4.642` minutes and a
  roughly 52-MiB memory peak. The next independent timer cycle also passed
  under the unchanged 100-MiB service limit.
- Runtime identity is `502/502 PROVEN`. Paper evidence is
  `NEEDS_EVIDENCE`, not false green. Both deadmen are `PROVEN`; Server174
  executor is active with `NRestarts=0`.

## End-to-end and resource audit

- Natural post-latency-boundary sample is `8/8 <=300s`, max about `155.35s`,
  delivery/bridge gaps `0`, source identities and routes `102/102`.
- Transition canary has `349` valid atomic transitions and `349` transition
  cards/requests, `403` eligible shadow receipts, no trading mutations.
- Airport paper accounting has `39` proven entry receipts and position
  passports, `39` officially settled positions, `0` active positions and
  canonical realized PnL `1.81208278`; quarantined legacy epochs remain
  separate. The project master retains `1153` rows and does not add overlapping
  exchange exposures.
- Server68 deadman is `PROVEN`; disk was `83.928%`, projected `85.225%` at UTC
  rollover, below the `88%` warning boundary. Server174 deadman is `PROVEN`,
  executor cycle fresh, `51` cities present and no stale city/source.
- The final audit caught a new Server174 disk warning at `80.072%` after
  several GiB of Server68 cold evidence had been retained there. Neither that
  evidence nor active release `1611Z` nor rollback `0920Z` was touched. The
  existing SHA256-gated inactive-release pruner removed only `25,294` exact
  duplicates (`450,039,813` bytes) from eight older releases, retained every
  unique file, and emitted recoverable audit/receipt pairs under
  `/opt/polymeteo_cold_archive/server174/operations/20260829T2005Z_inactive_release_dedup_v2`.
  Disk returned below the 80% warning boundary.
- Server68 subsequently projected `88.132%` at UTC rollover against its 88%
  warning. Current-day journals and the 1.7-GiB historical rollback tree were
  preserved. The same proof-gated process removed only `15,157`
  SHA256-identical files (`295,327,818` bytes) from five old 2026-08-17
  inactive releases. Unique files, active `1015Z`, and recent rollback
  releases remain; recoverable receipts are under
  `/opt/weather-hunt/backups/20260829T2010Z_inactive_release_dedup_v1`. A
  topology rebuild found one legacy unit pinned to a duplicate file inside
  `20260817T2022Z`; the exact 12,363-byte file was restored from its retained
  active copy (SHA256 prefix `4fb9ec68`). Fresh topology returned to
  `121 PROVEN / 2 NO_EVIDENCE / 0 BROKEN`. The
  next natural Server68 deadman cycle was `PROVEN` at `84.154%` current and
  `87.66%` projected usage with no active incident. Server174 completed its
  two required clean recovery cycles and closed the disk alert.
- Full local suite: `6501 passed, 29 skipped, 182 subtests passed`.

## Remaining honest blocker

Fleet remains `BROKEN/RED` only because topology is not yet `PROVEN`. The
24-hour kernel window retains one atomic OOM at `2026-08-29T13:27:41Z` and two
natural-paper-bridge OOMs, the latest at `2026-08-29T15:18:15Z`. Current runs
are successful; the evidence window must expire naturally after
`2026-08-30T15:18:15Z`. Do not reset, relabel or bypass it.

## Safety and rollback

Model formulas, Transition semantics, exact-next, filters, sizing, fees, TP,
owners, positions, PnL, live trading, orders, risk and Telegram were not
changed. Backups:

- `/opt/weather-hunt/backups/20260829T1935Z_healthcheck_authority_v1`
- `/opt/weather-hunt/backups/20260829T1940Z_observer_timeout_authority_v1`
- `/opt/weather-hunt/backups/20260829T1947Z_integrity_classifier_v1`
- `/opt/weather-hunt/backups/20260829T1952Z_storm_pull_retry_v1`
- `/opt/weather-hunt/backups/20260829T1957Z_temperature_health_clock_v1`
- `/opt/weather-hunt/backups/20260829T2010Z_inactive_release_dedup_v1`
