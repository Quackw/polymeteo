# Edge Lab fail-open V1 — 2026-08-30

Boundary: `EDGE_LAB_FAIL_OPEN_V1_20260830T065534Z`.

## Scope and frozen surfaces

This repair changes only the asynchronous Edge Lab transport, immutable
staging/publish envelope, its systemd result semantics, tests and runtime
identity manifests.  It does not change model formulas, calibration, filters,
sizing, fees, TP, risk, owners, authoritative writers, live trading, orders,
Telegram, Transition V2 or exact-next semantics.

## Dependency audit

The authoritative flow remains entirely on Server68.  Runtime reverse-
dependency inspection found no `RequiredBy`, `WantedBy` or `PartOf` edge from
`weather-edge-lab-remote-request-v1.service` or
`weather-edge-lab-remote-pull-v1.service` to any source, exact atomic,
Transition V2, paper accounting or PnL unit.  Both Edge Lab units are triggered
only by their own timers.

The complete Edge Lab data graph is:

1. Server68 `weather-edge-lab-remote-request-v1` packages a bounded immutable
   request and pushes it to Server174.
2. Server174 `polymeteo-edge-lab-remote-compute-v1` verifies the request, runs
   the heavy shadow-only research worker and publishes a content-addressed
   generation plus SHA256 manifest.
3. Server68 `weather-edge-lab-remote-pull-v1` independently fetches, validates
   and atomically installs the complete generation, then remains the only
   canonical publisher of `edge_lab_state.json`, `EDGE_LAB.json`,
   `EDGE_LAB.md` and the deduplicated event journal.

Downstream readers are non-authoritative research/reporting only:

- `build_operator_paper_portfolio_v1.py` inventories `EDGE_LAB.json` as
  `RESEARCH_NOT_CURRENT_OPERATOR_POSITION`, explicitly with
  `decision_influence=false`; missing/malformed input becomes `NO_EVIDENCE`.
- `build_weatherbuck_early_value_board.py` reads `edge_lab_state.json` for a
  research comparison board.
- `promotion_matrix_live_gate_audit.py` reads Edge Lab only in an offline
  promotion audit.

`build_paper_evidence_health.py`, `build_transition_source_fleet_health_v1.py`
and the canonical accounting/PnL writers have no Edge Lab input.  The legacy
local heavy `weather-edge-lab.timer` is disabled and its service is inactive on
Server68; no failover path invokes `build_edge_lab.py` locally.

## Implementation

- All SSH/SCP operations use an explicit connect/operation timeout,
  `ConnectionAttempts=1`, at most three application attempts and a one-second
  backoff.  The installed units use 15-second SSH and 45-second SCP budgets,
  which fit inside `TimeoutStartSec=240` even when retries are exhausted.
- Return code 255 and `TimeoutExpired` are classified as bounded transport
  failures.  Schema, request identity, age, size or SHA256 failures are not
  retried as transport errors.
- A complete generation is downloaded into a private incoming directory.  No
  generation directory is installed until every declared file has passed path,
  byte-count and SHA256 validation.  A conflicting incomplete generation is
  quarantined only after the replacement is fully verified.
- Canonical files are replaced only after full-generation validation; the
  publish receipt is the final atomic commit marker.  On any error the previous
  canonical files and `publish_receipt.json` remain unchanged.
- `pull_health.json` and `request_transport_health.json` expose the component
  status, transport failure count, consecutive failed cycles, last successful
  generation/time/age and `critical_path_influence=false`.
- A failed Edge Lab transport cycle returns dedicated status 20.
  `SuccessExitStatus=20` keeps the Edge Lab failure visible in its own health
  artifact without manufacturing a failed critical-path systemd unit.

## Tests

Focused Edge Lab plus identity/closure tests: `32 passed`.  The broader focused
health/topology/accounting set: `198 passed`.  Full repository suite on the
final code: `6510 passed, 29 skipped, 182 subtests`.

Coverage includes SSH 255, SSH timeout, SCP timeout, fully unreachable
Server174, partial/corrupt download, SHA256 mismatch, failures on attempts one
and two followed by success on attempt three, all three attempts failing,
current-good preservation, and automatic success on the next simulated natural
cycle without cleanup.

## Controlled fail-open canary

At `2026-08-30T06:58:02Z` only the Edge Lab pull received a temporary systemd
drop-in pointing its host at reserved unreachable address `192.0.2.1` with a
two-second canary timeout.  No critical service or timer was stopped.

The canary exhausted exactly three SSH attempts and completed at
`2026-08-30T06:58:12Z` with:

- Edge Lab health `BROKEN`, `transport_failures=3`;
- systemd `Result=success`, `ExecMainStatus=20`;
- `critical_path_influence=false`;
- last good generation `edge-lab-25d5d7777c4ad2641e79bd12` retained;
- canonical SHA256 unchanged:
  - `EDGE_LAB.json` `9080f9c41f06bfc23ba4a28aa92e3016a174d0c8f0c72b49bb6dbc30a5cafe9d`;
  - `EDGE_LAB.md` `e555bdaf957283c21c9faf2faf1c17f695d5ea94424731465475464f0512afc7`;
  - `edge_lab_state.json` `6ba75da2e9e6ecf9ff4ae6e766b57155da89395c733408d363e3658b7d26515e`.

During the outage all five sampled critical timers remained active.  The
Transition V2 natural paper lifecycle completed another successful natural run
and changed `lifecycle_latest.json` from
`8a950b6a9329c29402d18199932dcad71da1027bbf6f9e39c43ad80904c04622`
to `0d1e0d8551755359d344e709c97d818cf13c65ece0255d3b8617365719834b4d`.
The temporary drop-in was then moved into the deployment backup and a daemon
reload restored the real `174.138.0.113` host; `DropInPaths` is empty.

The pre-canary fleet baseline was already `BROKEN` for an unrelated historical
latency denominator: post-boundary cards `76`, over 300 seconds `6`, bridge
gaps `0`, canary gaps `0`.  The canary must not be represented as making the
whole fleet green; its acceptance is specifically no new Edge-caused gap or
latency and automatic natural recovery.

## Runtime identity and rollback

Server68 backup:
`/opt/weather-hunt/backups/edge-lab-fail-open-v1-20260830T065534Z`.
Server174 backup:
`/opt/polymeteo_backups/edge-lab-fail-open-v1-20260830T065534Z`.

After correcting the active-release source mirror for the two installed unit
files, Server68 runtime identity is `PROVEN 502/502`.  The final topology
rebuild at `07:27Z` matched all `133` canonical entrypoints, found shared
writers `0`, and contained no Edge Lab failed unit.  It remained honestly
`BROKEN` because independent monitor/deadman failures already exist outside
this repair.

## Natural recovery

The next scheduled chain recovered without manual intervention:

- `07:21:23Z` Server68 request started and finished successfully with request
  ID `9379134dd9fcbf307046166901fc9a71d06c75893637eff7f3de057482a2eb4a`
  and archive SHA256
  `46aa2900291d32b71c82367c5d03e1ae2874bbfd5afec8360aff58f9075baee5`;
- `07:23:00Z` Server174 compute started and published ready generation
  `edge-lab-9379134dd9fcbf3070461669` at `07:23:37Z`;
- `07:25:00Z` Server68 pull started, fully verified and atomically published
  that generation at `07:26:25Z`, appending five deduplicated shadow events;
- pull health automatically returned to `PROVEN`, transport failures and
  consecutive failed cycles returned to `0`, and no cleanup/restart was used.

Fleet evidence improved from `76` to `81` post-boundary measured cards while
over-300-second cards remained exactly `6`; bridge and canary delivery gaps
remained `0`.  Therefore the outage introduced neither a new latency miss nor
a delivery gap.  Fleet remains `BROKEN` only because the six earlier latency
misses remain in its honest denominator.

Final immutable generation hashes on both the Server174 ready manifest and
the Server68 publish receipt/canonical outputs are:

- `edge_lab_state.json`:
  `c282446cee3cf43c0d1d97d0e6d2c10cde1b4957172413b2294b9923cd693b33`;
- `EDGE_LAB.json`:
  `136947be1d65d83f9e856864302d815c9905bb2d424b5e53e410a407c9756007`;
- `EDGE_LAB.md`:
  `25346d602d1f1870d769f67079b19e9f870039596523796f597fc5f80805f799`;
- `edge_lab_events_v2.jsonl` generation payload:
  `5b6ea5445a247012b8ea024131d96b316349b3bd6db9214370ef58d370489bfd`.

Final runtime hashes:

- Edge Lab transport script on Server68 and Server174:
  `e27e439b06a202078e18f1065ffec430ad53e576a91e755c8cf2d92fbe656b03`;
- Server68 request unit:
  `0a4284635d62e7a687936de885d35db932f3fd391e9a035fb9ab705953f322f7`;
- Server68 pull unit:
  `7c43c968d79e9be9383532d49d031ea77bd6c30b3c721698ddd23cdd2a5f4d99`;
- Server68 canonical entrypoint manifest:
  `03e7b642487e729480ca27fd0f336ea68bd598d062234d039870aec644ba4e5a`;
- Server68 runtime identity manifest:
  `4632fe4a3c5bb24e25309969f4702a96f0111033791e42589f60a943cea40717`.
