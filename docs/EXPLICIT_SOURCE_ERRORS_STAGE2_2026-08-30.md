# Explicit Source Errors — Stage 2

Date: `2026-08-30`

Verdict: `PROVEN REPAIR / ZGSZ-SPECIFIC NATURAL REPEAT PENDING`

## Scope and boundary

- Stage 1 safety prerequisite was retained: `SILENT_DROP=0`, delivery gaps
  remained zero, and no writer, model or economic formula was changed.
- Stage 2 activation boundary:
  `EXPLICIT_SOURCE_GUARD_SCOPE_V1_20260830T082200Z`.
- Active Server68 release:
  `/opt/weather-hunt/releases/20260830T0822Z_explicit_source_guard_scope_v1`.
- Immediate rollback:
  `/opt/weather-hunt/releases/20260830T0804Z_receipt_fast_path_ladder_decouple_v1`.
- Backup:
  `/opt/weather-hunt/backups/explicit-source-guard-scope-v1-20260830T0822Z`.

Historical requests were inspected and replayed only through the pure
pre-capture validator. They were not appended, recaptured or passed to paper
accounting. Historical cards, positions and PnL were not rewritten.

## Root cause

All twelve missing-card rows came from one implementation defect introduced by
the source migration boundary. The request carried a complete exact
event-contract authority with provider `NOAA_WRH`, station/date/unit and
contract hash, but `request_errors()` subsequently applied old station-specific
WU identity exceptions merely because the station also existed in `WU_META`.

- OPKC was rejected by the legacy `OPMR vs OPKC` WU contradiction even though
  the exact current event-contract proved `NOAA_WRH / OPKC`.
- ZGSZ was required to carry the WU backend observation id `45035` even though
  the exact current event-contract proved `NOAA_WRH / ZGSZ`.

The repair scopes those two WU exceptions to an actual `WU` authority or to a
legacy request without an explicit authority. A complete `NOAA_WRH` or `HKO`
authority is validated by the existing exact event-contract checks. Invalid,
mismatched and incomplete authorities still fail closed as
`station_not_supported`. The legacy OPKC WU contradiction remains blocked.

## Twelve cases

The historical route did not yet persist the later immutable receipt artifact
for these rows. The source event id, first-seen clock and reached request are
present; the missing receipt is recorded as `NO_EVIDENCE`, not reconstructed.
Every row produced an explicit atomic `BROKEN` result, so none was a silent
drop.

| Event | Station | Date | Transition | Source | Failed stage | Recorded reason | Root cause | Classification |
|---|---|---|---|---|---|---|---|---|
| `3e19446b…` | OPKC | 2026-08-28 | 28→29, target 30 | NOAA_WRH | atomic preflight | `source_identity_conflict` | WU-only contradiction applied to proven NOAA authority | `IMPLEMENTATION_DEFECT` |
| `3733ab55…` | OPKC | 2026-08-28 | 29→30, target 31 | NOAA_WRH | atomic preflight | `source_identity_conflict` | same | `IMPLEMENTATION_DEFECT` |
| `a8e48778…` | ZGSZ | 2026-08-28 | 31→32, target 33 | NOAA_WRH | atomic preflight | `source_identity_not_proven` | WU backend id required from proven NOAA request | `IMPLEMENTATION_DEFECT` |
| `0e683f54…` | OPKC | 2026-08-28 | 30→31, target 32 | NOAA_WRH | atomic preflight | `source_identity_conflict` | same | `IMPLEMENTATION_DEFECT` |
| `8a58ae74…` | OPKC | 2026-08-29 | 27→28, target 29 | NOAA_WRH | atomic preflight | `source_identity_conflict` | same | `IMPLEMENTATION_DEFECT` |
| `91904df4…` | ZGSZ | 2026-08-29 | 31→32, target 33 | NOAA_WRH | atomic preflight | `source_identity_not_proven` | same | `IMPLEMENTATION_DEFECT` |
| `dcb81f81…` | OPKC | 2026-08-29 | 28→29, target 30 | NOAA_WRH | atomic preflight | `source_identity_conflict` | same | `IMPLEMENTATION_DEFECT` |
| `8422700f…` | OPKC | 2026-08-29 | 29→30, target 31 | NOAA_WRH | atomic preflight | `source_identity_conflict` | same | `IMPLEMENTATION_DEFECT` |
| `8db42500…` | ZGSZ | 2026-08-30 | 29→30, target 31 | NOAA_WRH | atomic preflight | `source_identity_not_proven` | same | `IMPLEMENTATION_DEFECT` |
| `f88f227c…` | ZGSZ | 2026-08-30 | 30→31, target 32 | NOAA_WRH | atomic preflight | `source_identity_not_proven` | same | `IMPLEMENTATION_DEFECT` |
| `d405d718…` | OPKC | 2026-08-30 | 27→28, target 29 | NOAA_WRH | atomic preflight | `source_identity_conflict` | same | `IMPLEMENTATION_DEFECT` |
| `22deeeb2…` | OPKC | 2026-08-30 | 28→29, target 30 | NOAA_WRH | atomic preflight | `source_identity_conflict` | same | `IMPLEMENTATION_DEFECT` |

Offline replay with the repaired pure validator returned an empty error list
for `12/12`. This demonstrates the guard defect but does not claim that a
historical exact book was available and does not create historical economics.

## Jinan / `atomic_event_source_incomplete`

Jinan is a separate class and is not one of the twelve missing-card rows. A
new natural post-repair `ZSJN 31→32` request used its actual `WU` authority and
ended:

- atomic: `NO_EVIDENCE`;
- reasons: `atomic_event_source_incomplete`, reached/target exact-bucket
  mismatch;
- card: explicit `PARTIAL / CANARY1_STAGE_NOT_PROVEN:source`;
- paper terminal: explicit `REJECTED / CARD_NOT_PROVEN`.

The current Jinan market has an upper terminal bucket `26°C or higher`; an
exact 32/33 token is not listed. No neighboring bucket or synthetic source was
substituted. Classification: `EXPECTED_FAIL_CLOSED`, not a delivery gap and
not a target for this repair.

## Natural canary

Post-boundary accounting at the final snapshot:

- `7 requests → 7 atomic results → 7 cards → 7 terminal paper receipts`;
- missing results `0`; missing cards `0`;
- new unexplained explicit identity errors `0`;
- bridge/canary delivery gaps `0`;
- shared writers `0`.

The defect-specific natural canary was OPKC `29→30`:

| Stage | UTC / latency |
|---|---|
| source first seen | `08:31:43` |
| request | `08:31:56.803` / `13.803s` |
| exact book and decision | `08:32:03.221` / `20.221s` from source |
| card | `08:32:09.624`, `PROVEN` |
| paper terminal | `REJECTED / FULL_CONTROL_VALUE_REJECTED` |

The candidate was no longer lost but the model was not forced to enter. No
post-boundary ZGSZ high-water advance occurred during the canary window, so a
ZGSZ-specific natural repeat remains pending. The same repaired branch is
covered by four historical exact-authority replays and a dedicated regression
test.

Across six post-boundary events with a measurable book, source-to-book latency
was p50 `18.23s`, p95 `136.32s`, max `174.22s`; all were below the existing
five-minute SLA. The longer LTFM row is retained. Stage 1 was not degraded.

## Tests and final safety

- Focused tests: `46 passed`.
- Full suite: `6526 passed, 29 skipped, 182 subtests`.
- Runtime identity: `503/503 PROVEN`.
- Stabilization freeze integrity: `PROVEN`; only the protected artifact hash
  receipt changed, not its activation time or trading semantics.
- `PAPER_EVIDENCE_HEALTH`: `NEEDS_EVIDENCE`, no new hard failure from this
  repair.
- Fleet remains honestly `BROKEN` because its rolling report retains seven
  historical latency breaches and twelve model-context cold starts. Current
  source identities/routes are `102/102`, and both delivery-gap counters are
  zero.
- One pre-existing failed unit remains:
  `polymeteo-deadman-68.service`. It was present before installation and was
  not modified.
- Model, Transition V2, basket selection, sizing, TP, owners/PnL formulas,
  live, orders, risk and Telegram were not changed. Natural unrelated EDDM and
  EHAM cards could enter under the existing frozen model; the repaired OPKC
  canary was rejected.

## Final counts

- real implementation defects among the twelve: `12`;
- correct fail-closed among the twelve: `0`;
- separately verified correct current fail-closed (Jinan): `1` natural case;
- remaining unexplained post-boundary source errors: `0`;
- historical rows rewritten: `0`.

Stage 3 was not started.
