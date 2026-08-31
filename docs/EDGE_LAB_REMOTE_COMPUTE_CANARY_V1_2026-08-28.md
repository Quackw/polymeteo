# Edge Lab Remote Compute Canary V1 — 2026-08-28

## Verdict

`PROVEN` for one frozen Edge Lab generation: Server174 reproduced the Server68
oracle semantically from an immutable request, and Server68 accepted the result
only into staging after SHA256 verification.

`PARTIAL` for production migration: no remote schedule or canonical publishing
was enabled. The existing Server68 Edge Lab timer remains the canonical writer.
A current architecture-hygiene scan still has pre-existing RED findings, so a
scheduled switch is not authorized by this canary.

Three stage-only systemd phases are prepared in Git but are not installed:

- Server68 immutable request at `:21/:51`;
- Server174 compute at `:23/:53`;
- Server68 verified staging pull at `:25/:55`.

The pull unit deliberately has no `--canonical-outputs`; therefore even when a
separate installation is approved, the first scheduled phase remains a
comparison canary and cannot replace the canonical writer.

## Proof capsule

- Boundary: `EDGE_LAB_REMOTE_COMPUTE_CANARY_V1_20260828`.
- Request id:
  `6c2d94400db12d5105364f87823703f9f15409c871dcede68a814248b44c868a`.
- Request archive SHA256:
  `5d1ae19f36ccb487d5498b7438154c036cc7be435df1b41b84d7a6b46f7f1b35`.
- Request size: `5,531,580 bytes`; it contains exact source files, prior Edge
  Lab state, and bounded `16 MiB` book tails rather than a mutable `latest`.
- Server174 generation: `edge-lab-6c2d94400db12d5105364f87`.
- Server174 verified the request identity and every bundled file hash before
  compute.
- Server68 pull verified all four result hashes before writing staging.
- Canonical output `/opt/weather-hunt/new-chat/outputs/edge_lab_remote_v1` was
  not created. No `--canonical-outputs` publish was invoked.
- No remote Edge Lab systemd unit was installed on either server.

## Output equivalence

The same immutable request was run once on Server174 and once as a local oracle
on Server68.

| Output | Comparison | Result |
|---|---|---|
| `edge_lab_state.json` | remove only top-level `updated_at_utc`, then canonical JSON SHA256 | equal: `87779663...` |
| `EDGE_LAB.json` | remove only `summary.generated_at_utc`, then canonical JSON SHA256 | equal: `65f13222...` |
| `EDGE_LAB.md` | exact bytes | equal: `483ab7644b1ff712f0a2e3a46dc53eb42c9d84eca03ae1659db45e436774137e` |
| `edge_lab_events_v2.jsonl` | exact bytes | equal: `b0d550d90b6d5f4d88453c03ddf8088f7c25fa2fe227ec3be522dc1f4385baeb` |

The full remote result hashes were:

- state: `2a78c727b39c91e440dcf597674c4f2f85fa110fa6063500c7a2b2db570ea188`;
- report: `d2f1b869dce0829a93a74bf1bceb66626cf0c708718dba20f8c7945e954bc701`;
- markdown: `483ab7644b1ff712f0a2e3a46dc53eb42c9d84eca03ae1659db45e436774137e`;
- event journal: `b0d550d90b6d5f4d88453c03ddf8088f7c25fa2fe227ec3be522dc1f4385baeb`.

The only differences were the two expected generation timestamps. Counts and
all economic/shadow fields were equal. The generated opportunities remain
shadow evidence only; this canary does not validate their profitability.

## Resource result

| Stage | Host | Wall | CPU | Peak RSS | Meaning |
|---|---|---:|---:|---:|---|
| package + push | Server68 | `4.45 s` | `2.51 s` | `100,480 KB` | bounded read and 5.5 MB transfer |
| compute | Server174 | `10.45 s` | `10.38 s` | `516,748 KB` | heavy calculation moved off Server68 |
| pull + verify | Server68 | `5.34 s` wall | not separately proven | `21,648 KB` | staging only |
| local oracle | Server68 | `12.62 s` | `10.38 s` | `517,020 KB` | proof run only; do not repeat routinely |

The canary therefore proves that approximately `10.4 CPU seconds` and the
`~517 MB` compute working set per Edge Lab run can execute on Server174. It does
not yet prove the steady-state scheduler effect because the canonical Server68
timer was intentionally left active.

## Safety and health

The request/result manifest is fail-closed and explicitly records:

```text
shadow_only=true
decision_influence=false
paper_entry_allowed=false
pnl_accounting_influence=false
live_trading_allowed=false
orders_allowed=false
risk_influence=false
telegram_influence=false
```

Server174 after the run:

- executor `active/running`;
- `NRestarts=0`;
- failed units: `0`;
- load average at final check: `0.56 / 0.59 / 0.62`.

Server68 after the local oracle briefly showed the healthcheck failure that is
already present intermittently before the canary (`PAPER_EVIDENCE_HEALTH` had
two confirmed broken checks). The next natural health cycle at
`08:44:56 UTC` succeeded without intervention. Final evidence status was
`NEEDS_EVIDENCE`, not `BROKEN`, and failed units returned to `0`.

Runtime code identity remained `PROVEN`: `250/250` manifest entries matched,
reason `all_runtime_hashes_match_frozen_manifest`. The old topology audit
reports `shared_write_targets=0`, but its overall status is stale
`NO_EVIDENCE`; the fresh Architecture Hygiene V1 scan reports `9 RED`, `8
YELLOW`, `1 INFO`. Those REDs pre-date this canary and block a claim that the
whole architecture is GREEN.

## Failures observed

The first Server174 compute attempt failed closed because the canary parent
directory was not traversable by `weather_compute`. Directory permissions were
narrowly corrected to `0755`; no runtime service, model, state or schedule was
changed. The verified rerun succeeded.

## What is and is not proved

Proved:

1. immutable request identity and file hashes;
2. independent compute on Server174;
3. semantic equality to the Server68 oracle;
4. verified staging pull to Server68;
5. zero canonical publish and zero trading influence;
6. healthy Server174 executor and naturally recovered Server68 healthcheck.

Not yet proved:

1. unattended scheduling and retry behavior;
2. safe canonical publish during concurrent normal cycles;
3. steady-state reduction in Server68 run queue and source-to-card latency;
4. fresh topology GREEN after installing canonical units;
5. suitability of B06 or Dynamics for the same transfer contract.

After hardening the reusable transport, focused tests are `9 passed` and the
full project suite is `6378 passed, 29 skipped, 182 subtests passed`. The new
tests cover request/file identity, wrong-request rejection, stale-safe phase
separation, idempotent remote compute, idempotent canonical publishing and the
absence of canonical output flags in the scheduled staging pull.

## Next gate

Do not schedule the migration yet. First resolve or explicitly bound the fresh
architecture-hygiene RED findings, register one canonical writer topology, and
run a scheduled shadow-only canary with the old Server68 calculation retained
as a comparison oracle. Only then may Server68 remain sole canonical publisher
while Server174 becomes the compute worker.
