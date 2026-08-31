# Server68 / Server174 Balance Closure V2 — 2026-08-29

## Verdict

`PROVEN FOR CURRENT SAFE PLACEMENT`

The current split is intentionally asymmetric:

- Server68 remains the sole authoritative owner of reached, causal capture,
  atomic decisions, Transition V2, cards, paper owners, lifecycle, settlement
  and PnL.
- Server174 performs bounded forecast and shadow compute, including Edge Lab,
  Source Lead and New Tech Ensemble/HGEFS, then publishes immutable generations
  for verified consumption by Server68.
- Shared write targets remain `0`.  No causal capture or economic state was
  moved across the network.

## Repairs in this closure

### 1. Edge Lab generation retention

Server174 had accumulated 25 immutable Edge Lab generations.  The existing
SHA256-verified retention tool retained the current ready generation and the
newest 12, and removed 14 explicitly receipted obsolete directories:

- bytes removed: `1,166,632,909`;
- generations after apply: `12`;
- canonical outputs changed: `false`.

### 2. Source Lead generation retention

The one-minute Source Lead remote compute path had no retention contract and
had accumulated 362 generations consuming about 1.196 GB.  A new fail-closed
retention service now:

- validates the ready generation;
- computes file count, byte count and tree SHA256 for every deletion target;
- rechecks every receipt immediately before deletion;
- retains the current ready generation and the newest 30 generations;
- runs at low priority every 30 minutes.

Initial apply removed `1,102,086,986` bytes.  The first natural timer cycle at
`2026-08-29T10:10:00Z` completed in about three seconds, reduced `41 -> 30`
generations and removed another `37,615,076` bytes.  The executor stayed active
with `NRestarts=0` and Server174 dead-man recovered to `PROVEN` below its 80%
disk warning boundary.

Runtime hashes match the canonical commit:

- script: `9782f2bda8218920f4ba427e0ffc566ce8f62b8a783dffaafc6cb38c35a78faa`;
- service: `d230ceb1d93e791ac876b3c47f8fe294024bd06d55fbccaa4fb40838b88f16eb`;
- timer: `020336385571da0b56b851eae409d4c7af7e70277cf964337d8b9741753ad56a`.

### 3. Missed-opportunity runtime retirement

The hourly missed-opportunity full replay on Server68 exceeded its 120-second
bound as the immutable causal journal grew.  Its only machine consumer treats
the report as optional research with `decision_influence=false`.  Shipping the
current 461 MB daily causal journal to Server174 every hour would replace CPU
pressure with network and storage pressure, so the obsolete hourly execution
was not moved.

The timer is disabled and inactive.  The script and all source evidence remain
available for separate offline reconstruction.  State, ledger, projection and
latest report hashes are unchanged across retirement and are registered in
`config/runtime_retired_units_manifest.json`.

## Verification

- focused tests: `8 passed`, then `63 passed` for topology/retirement surfaces;
- full suite: `6475 passed`, `29 skipped`, `182 subtests`;
- Server68 topology: `PROVEN`, `123/123`, canonical mismatches `0`, shared
  writers `0`, retired reactivations `0`, failed-last-run units `0`;
- Server68 paper health: `NEEDS_EVIDENCE`, not `BROKEN`;
- Server174 executor: active, `NRestarts=0`;
- `systemctl --failed`: empty on both hosts;
- Server174 disk after repair: below dead-man warning boundary, with about
  16 GB free;
- runtime orientation: Server68 remains PnL authority; Server174 explicitly is
  not PnL authority.

## Placement decision

No further component was moved in this change.  The largest observed remaining
Server68 jobs are peak timing, atomic capture, Transition observation,
authoritative source verification and closeout/economy processes.  They either
participate directly in the causal chain or own state that must not acquire a
second network writer.  Moving them merely to equalize CPU usage would weaken
evidence and latency.

The next offload requires a separately proven immutable-input candidate.  Until
then, the correct architecture is not equal CPU load; it is authoritative
causality on Server68 and bounded deterministic compute on Server174.

## Safety

Model formulas, Transition V2, reached semantics, exact-next selection, sizing,
minimum $1 execution, TP, owners, positions, settlement and PnL were not
changed.  Live trading, orders, risk and Telegram trade actions remain off.
