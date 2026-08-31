# Server68 atomic interval and C-contour compaction closure V1

Date: 2026-08-29

## Outcome

Two independent defects on the Server68 causal path are repaired and proven in
natural paper/shadow runtime. This closure does not enable live trading and does
not change model, Transition V2, exact-next, sizing, fees, TP, owner, position,
PnL, order, risk or Telegram semantics.

## Fahrenheit atomic interval identity

The atomic worker previously compared a displayed Fahrenheit bucket number to
an exact Celsius conversion. That made valid observations such as KAUS 90F/32C
and KORD 79F/26C fail strict equality even though the Celsius value was inside
the market interval.

The worker now validates the authoritative `source_new_max_c` against the
reached interval. Fahrenheit requests bind by interval identity; Celsius and
legacy routes retain their prior behavior. Out-of-interval evidence still
fails closed.

Natural proof after deployment:

- KORD request `6c1ea...`: `PROVEN`, exact book about `3.45s`;
- KAUS request `6cc372...`: `PROVEN`, exact book about `3.06s`;
- pending queue returned to `0`;
- natural worker cycles used about `2.2-2.6 CPU-s` and completed in about
  `10s`;
- live, orders, risk and Telegram mutations remained false.

Deployment rollback:
`/opt/weather-hunt/backups/server68-fahrenheit-interval-validation-v1-20260829T1720Z`.

## Source-divergence terminal-event compaction

The source-divergence shadow re-read a roughly `54.75 MB` hot JSON state on
every cycle. Terminal events are now written once to deterministic gzip
archives with SHA256 integrity metadata. The hot state retains the first
immutable `FAST_OPEN` snapshot and every outcome field required to reproduce
the report. Archive mismatch fails closed.

Production migration proof:

- hot state: `54,751,698` bytes -> `4,549,400` bytes;
- terminal events archived: `131`;
- report semantics before/after: equal;
- trading mutations: `0`;
- natural cycle: `472s / 42.8 CPU-s` before, `19s / 1.893 CPU-s` after;
- `NRestarts=0`, archive integrity valid.

This is about a `95.6%` reduction in CPU-seconds for this contour. It does not
prove that overall Server68 CPU contention is solved; CPU PSI remains high and
other measured C-contours remain.

Deployment rollback:
`/opt/weather-hunt/backups/server68-source-divergence-terminal-compaction-v1-20260829T1728Z`.

## Fresh latency boundary and fleet result

The evidence-only forward boundary is
`SERVER68_ATOMIC_INTERVAL_AND_C_COMPACTION_V1_20260829T173124Z`. Historical
breaches were preserved.

The first independent post-boundary natural card is `1/1 <=300s`, with exact
`source_first_seen -> book = 164.427406s`, delivery gaps `0` and bridge gaps
`0`. Runtime identity is `495/495 PROVEN`; source identities and routes are
`102/102`.

Fleet health remains `BROKEN/RED` for one honest reason: runtime topology is
`NO_EVIDENCE` while two services accumulate the required 24-hour stability
window after historical kernel OOM events:

- `weather-atomic-probability-passport.service`;
- `weather-transition-v2-natural-paper-bridge-v1.service`.

Both identity and routing proofs match, current failed units are `0`, and the
window must not be reset or bypassed. The cumulative latency report also keeps
its historical breaches; the fleet consumes the explicit post-boundary fields.

## Storage and recovery note

Verified cold copies of old rollback material were transferred to Server174.
One later retention check missed that internal symlinks in the active release
still targeted `/opt/weather-hunt/rollback/new-chat-pre-20260817T1940Z`.
Deleting that tree caused transient import failures. The complete tree was
immediately restored from the SHA256-verified cold archive, all link targets
were revalidated, and subsequent atomic, reprice and healthcheck natural runs
succeeded. No unresolved runtime break remains from the incident.

The quarantine tree remains removed but recoverable from:
`/opt/polymeteo_cold_archive/server68/operations/20260829T1742Z_retention_cold_v1/payload.tar.gz`
(SHA256
`0e425ae917d19bbb809c955aca2d7df2b12d226d01f94b1d9ce0607bc257620c`).

Latest Server68 deadman is `PROVEN`, consecutive successes `4`, active
incidents empty, disk used about `82.207%`, projected rollover about `83.537%`.
Server174 is active, failed units `0`, deadman `PROVEN`, disk about `79%`.

## Verification and next work

Final local suite: `6486 passed, 29 skipped`; failures `0`.

The next measurable repair is the remaining
`transition_v2_owner_blocked_shadow_v1`/full-journal C-contour. It must receive
the same before/after resource measurement and natural canary. Separately, the
two topology rows must gain their 24-hour stability evidence naturally.

