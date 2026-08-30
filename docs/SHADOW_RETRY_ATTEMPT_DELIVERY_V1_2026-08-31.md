# Shadow retry attempt delivery V1 — 2026-08-31

## Scope and cause

The runner previously skipped every request once any durable shadow receipt
existed. KSFO request `471cea29c2fb7a60080a5f19da7637cfcf4d2755e01c064da833da21ac8775c6`
failed its first event lookup on 2026-08-30, then obtained a PROVEN atomic book
at 20:24:21.136713 UTC (45.136713 seconds after source-first-seen). The shadow
receipt/card retained only the first rejection. This demonstrates a projection
defect, not a proven lost paper profit.

## Implementation

- Only requests whose first receipt carries `source_attempt` V1 opt in.
  Existing legacy receipts remain terminal: no historical replay or PnL rewrite.
- Only `REJECTED / ADAPTER_ATOMIC_VALIDATION_NOT_PROVEN` can retry. Scored
  requests and model/history/value rejections remain terminal.
- Unchanged file identity is skipped without decompression. Changed evidence
  must preserve request/station/date/source/temperature/bucket identity.
  A changed-during-read snapshot or backwards decision clock fails closed.
- Every newly observed attempt is pinned under the existing shadow writer's
  output directory: `source_attempts/<canonical-bundle-sha256>.json.gz`.
  Publication is exclusive/atomic and fsynced before the append-only receipt.
  A crash before receipt append safely reuses the identical content address.
- Canary uses the pinned snapshot for new-version receipts, verifies its hash,
  and never falls back to a newer mutable capture when the pin is missing.
  First rejection and successful retry both remain visible with lineage.
- Attempt-level delivery gaps prevent the first failed card from concealing a
  missing later card. Replayed successful evidence produces no duplicate card.
- No additional continuous process or writer; existing flock-serialized
  services own their existing journal directories. The new snapshot subdirectory
  has only the shadow runner as producer and Canary as a reader.

## Boundaries and economics

Core model/probabilities, Transition decision, bucket selection, execution/fees,
sizing/TP, owner policy, positions and settlement/PnL code are untouched.
The unchanged paper owner policy is tested in memory: failure card, successful
retry card and replay create at most one owner/position. No production paper
canary is manually run.

The existing stabilization timestamp stays 2026-08-27T19:00:00Z. Its manifest
registers only the causal-delivery runner repair; 19 of 20 protected artifact
hashes stay unchanged. The twentieth is the Canary runner, not model/economics.
Forward scope is receipt-version opt-in, not a reset of any historical proof or
strategy activation boundary. The old KSFO case remains diagnostic only.

## Tests

- 14 new regression cases, including failure→success→replay, delayed Canary
  using both exact pinned generations, legacy exclusion, identity mismatch,
  terminal scored/model-rejection handling, absent/corrupt snapshots, backwards
  clock rejection, append-crash recovery and missing retry-card accounting.
- Focused observer/Canary/paper-owner suite: **58 passed**.
- Full final suite: **6565 passed, 29 skipped, 182 subtests passed**.
- Initial manifest-closure failures were fixed by updating exact hashes; no
  assertion or safety gate was weakened. Existing deprecation warnings remain.

## Deployment status

Installed at **2026-08-30T22:28:21.682788Z** (01:28 Kyiv, August 31). Release:
`/opt/weather-hunt/releases/20260830T2218Z_shadow_retry_attempt_v1`.
Rollback: `/opt/weather-hunt/releases/20260830T1930Z_peak_cache_file_identity_v1`.
Backup target: `/opt/weather-hunt/backups/20260830T2218Z_shadow_retry_attempt_v1`.

The first prepare was correctly blocked before creating the new release:
`weather-compute-sync.service` failed at 22:19:58 UTC while fetching AIFS ready
metadata over SSH; the other four model transfers succeeded. No reset-failed,
restart, credentials or Server174 changes were made. Activation is conditional
on restored health, staged identity, isolated Canary and state equality.

At 22:21:51 UTC the next scheduled sync failed all five metadata reads. The
Server174 ssh journal directly records `beginning MaxStartups throttling`, a
dropped connection from Server68, and five dropped connections in that second.
A subsequent read-only probe succeeded. No SSH limit was raised and this
separate transport issue was not hidden by clearing the failed state.

The next scheduled synchronization recovered without intervention; the
existing diagnostic service refreshed the previously stale BROKEN topology.
Preparation then proved runtime identity **518/518** and **19 unchanged
protected artifacts**. The installed Canary runner is the only updated
protected code artifact, explicitly registered in the freeze manifest.

An isolated server fixture based on the preserved valid KSFO snapshot produced
two receipts and two cards (PARTIAL, PROVEN), one retry, zero delivery gaps,
and zero duplicate cards on replay. Its first rejection was an injected test
fixture, not a reconstruction of historical evidence. All outputs are under
the backup's `isolated_canary/`; production paper state was not used as a
canary output.

Activation waited for existing writer locks / inactive oneshot services;
busy writers were not stopped. The code release was switched atomically.
Paper-state SHA256 immediately before and after was identical:
`f7f079bdf9a57411f88177b469834a15312440251d356a20186c257fea5ec02e`.
No systemd unit, schedule, owner policy, position or historical PnL was edited.
Proof files: `prepare.json`, `staged_identity.json`, `canary.json`,
`activation.json` in the backup above.

Natural retry evidence is not yet available. Do not label runtime retry
recovery PROVEN based solely on unit tests or a synthetic isolated fixture.

## Post-install checks

At 22:29 UTC: identity **518/518 PROVEN**, topology **126/126 PROVEN**,
canonical mismatches/unregistered entrypoints/shared writers/failed units **0**;
paper evidence has no BROKEN checks. All **168 positions and owners** are
unchanged from the switch snapshot; paper-state SHA still equals the value
above. Server174 executor remained active, NRestarts=0, failed units=0.

Fleet remains **NEEDS_COVERAGE / AMBER**: 102/102 exact sources/routes,
90 supported model contexts and the same 12 missing, bridge/canary reported
gaps=0, 116 post-direct-intake measured cards with no 300-second breach.
Those 116 cards predate this retry repair and are NOT proof of its latency.
Server68 load was 3.08/5.47/5.73, RAM 1068/3915 MiB (2847 MiB available),
swap 230 MiB, disk 82% with 14 GiB free. No causal load reduction is claimed.

The installed implementation and isolated canary are proven; natural retry
recovery remains **PARTIAL — natural evidence pending**. A natural first
failure followed by successful retry must produce pinned attempts 1/2,
append-only cards and no duplicate economic owner before closing this proof.

First unchanged scheduled post-release cycles both succeeded:
- shadow observer 22:32:24–22:32:28 UTC, 1.476848 CPU-seconds;
- Canary observer 22:32:44–22:32:49 UTC, 1.865482 CPU-seconds.
New receipts/retries/cards were 0; diagnostics, delivery gaps, attempt delivery
gaps and failed units were 0. These prove normal scheduler execution of the
new version, not natural retry recovery or a performance improvement.
Code checkpoint: `e3061e6b` (local Git; no GitHub push performed in this task).
