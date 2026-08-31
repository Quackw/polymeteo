# Server68 Canary1 incremental projection V1 — 2026-08-30

## Result

The Canary1 evidence projection no longer reparses every immutable atomic
bundle on every run.  Server68 keeps a bounded metadata index keyed by the
absolute bundle path, `mtime_ns` and size.  Unchanged bundles are reused;
new or changed bundles are validated normally.  A missing, corrupt or
boundary-incompatible index fails open to a full evidence rebuild.

This is an evidence-projection optimisation only.  It does not change reached,
Transition V2, the model, basket selection, sizing, TP, paper positions,
owners/PnL, live, orders, risk or Telegram.

## Measured effect

| Run | Wall time | CPU | Peak memory | Cache |
|---|---:|---:|---:|---:|
| Previous full production projection | 121 s | 42.313 s | 175.6 MiB | none |
| Isolated bootstrap after memory fix | 25.00 s | 22.50 s | 134.1 MiB | cold |
| Isolated cached run | 2.29 s | 1.97 s | 77.0 MiB | 640 hits / 0 misses |
| First production bootstrap | 69 s | 23.929 s | 145.7 MiB | 0 hits / 640 misses |
| Natural forward run after activation | about 7 s | about 2.5 s | bounded | 640 hits / 8 misses |

The natural forward run created six new cards.  It ended with 520 valid atomic
transitions, 520 requests, 520 cards, zero delivery gaps, zero post-boundary
five-minute SLA breaches and zero trading mutations.  A later cycle reused 648
bundles and parsed only three new bundles.

## Verification

- Focused tests: `17 passed`.
- Full suite: `6545 passed, 29 skipped, 182 subtests`.
- Runtime identity after final installation: `516/516 PROVEN`.
- Runtime topology: `126/126 PROVEN`, canonical mismatch `0`, shared writers
  `0`, failed units `0`.
- Fleet after refresh: `AMBER`, not `GREEN`: 102/102 source identities and
  routes are supported, delivery gaps are `0`, post-boundary latency is
  `PROVEN`, but 12 known model-context records remain incomplete.
- Server174 stayed active with `NRestarts=0`; no Server174 code was changed.
- Paper state was not rewritten.  Normal forward decisions moved the live
  paper registry from 158 to 160 positions/owners during the validation window.

The remaining Server68 CPU pressure is real and separate.  At final sampling
load was 8.78 and CPU PSI `some` was about 98.7%; available RAM was 2.3 GiB,
swap use 229 MiB and disk use 78%.  This repair removes one major repeated
reader but does not by itself stagger the other 125 timers.

## Installation incident and recovery

The first activation was correctly rejected by the stabilization freeze
because the new evidence-only boundary had not yet been registered.  During
rollback, a non-unique temporary symlink name collided with an old rollback
link and briefly selected an obsolete release.  The exact previously proven
`20260830T1415Z_latency_boundary_v1` release was restored immediately and the
freeze, paper bridge and lifecycle checks returned success.

The final switch used a unique, pre-checked temporary link and activated:

`/opt/weather-hunt/releases/20260830T1600Z_canary_incremental_freeze_v1`

The final source-unit copy was then reconciled with the installed systemd unit;
identity returned to `516/516 PROVEN`.  No historical position, owner or PnL
was rewritten during either rollback or final activation.

## Git and rollback

- `e87e3786` — incremental immutable bundle index;
- `eb7454bf` — bounded-memory implementation;
- `e03e088a` — registered evidence-only stabilization boundary;
- backup: `/opt/weather-hunt/backups/20260830T1600Z_canary_incremental_freeze_v1`.

