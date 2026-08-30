# Server68 NOAA + retention canonical closure V1 — 2026-08-30

Status: `PROVEN` for runtime activation, NOAA natural continuation and bounded
consumer-generation retention. Overall paper evidence remains `BROKEN` for a
separate pre-existing topology tail and is not promoted by this checkpoint.

## Active runtime

- Server68:
  `/opt/weather-hunt/releases/20260830T1255Z_noaa_retention_closure_v1`
- Server174:
  `/opt/polymeteo_releases/20260830T0806Z_fast_source_monotonic_v1`
- Git checkpoint containing the combined NOAA/retention manifests and units:
  `a1ee18ab3d2f994b287a709b88092ae5a22a9aa2`

The Server68 release was built from the complete proven `1220Z` runtime
closure and then overlaid with the combined Git-controlled manifest and
retention files. A pure `git archive` was deliberately not retained as active:
it exposed that the repository still lacks several runtime-only B06/work
entrypoints. Both failed packaging canaries were rolled back immediately and
did not change paper state.

## Evidence

- Runtime orientation resolves Server68 paper authority and Server174 executor
  authority correctly.
- Server68 runtime identity: `516/516 PROVEN`.
- Canonical entrypoints: `136/136`, mismatches `0`, unregistered `0`.
- Shared write targets: `0`.
- `systemctl --failed`: `0` on Server68 and Server174 after activation.
- NOAA Direct timer is active and naturally published a fresh KATL immutable
  receipt after activation; service result is success.
- Edge Lab retention naturally retained `12` generations and completed with
  `Result=success`.
- Source Lead retention naturally retained `30` generations and completed with
  `Result=success`.
- The retention repair removed `15,158,834,289` bytes in its receipt-authorized
  initial pass. Server68 root disk is now about `75%` used with about `20 GB`
  available.
- Canonical natural-paper state stayed byte-identical through activation:
  `dd3880bfb7444e50837c2002a98c14e119bb57369145cd2df20ae7fcc71d85b2`.
- Server174 executor is active, `NRestarts=0`; root disk is `86%` used.
- Combined focused tests: `17 passed`.
- Full suite: `6540 passed, 29 skipped, 182 subtests`.

## Honest remaining health tail

The fresh paper evidence report remains `BROKEN` only at
`runtime_topology_ownership`. It reports `11` old observer units whose last
command exit status is non-zero even though the current systemd failed-unit
set is empty. The same report shows:

- shared writers `0`;
- monitor alarms `0`;
- canonical entrypoint mismatches `0`;
- runtime identity `516/516 PROVEN`.

Fleet health also preserves historical causal latency breaches and `12`
incomplete model-context cases. These are separate evidence debts; this
storage/runtime closure did not rewrite or hide them.

## Multi-chat operating boundary

Only one chat may own a mutable runtime surface at a time. Read-only audits may
run concurrently, but two chats must not simultaneously deploy to Server68,
edit the same systemd units, switch `/opt/weather-hunt/new-chat`, or mutate the
same Git branch. Before every deployment the acting chat must verify the active
release, branch/commit, current runtime owner and absence of another deployment.
Every mutation ends with a commit, release id, health receipt and handoff.

During this repair another chat activated the retention release while this
chat was preparing the combined NOAA/retention closure. The overlap was caught,
the other chat was asked to finish only its bounded retention scope, and its
commit was integrated before the final activation. No concurrent second writer
was created.

Model, Transition V2, exact-next, filters, sizing, fees, TP, owners, positions,
PnL, live, orders, risk and Telegram were not changed.
