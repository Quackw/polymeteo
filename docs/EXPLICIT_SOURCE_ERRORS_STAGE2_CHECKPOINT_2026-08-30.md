# Explicit Source Errors Stage 2 — Checkpoint

Checkpoint date: `2026-08-30`

## Canonical Git state

- Repair commit: `4fc41042` (`fix: scope legacy WU source guards`).
- Evidence report commit: `3540ceec`
  (`docs: close explicit source errors stage 2`).
- Detailed proof:
  `docs/EXPLICIT_SOURCE_ERRORS_STAGE2_2026-08-30.md`.

## Runtime boundary

- Boundary: `EXPLICIT_SOURCE_GUARD_SCOPE_V1_20260830T082200Z`.
- Active Server68 release:
  `20260830T0822Z_explicit_source_guard_scope_v1`.
- Immediate rollback:
  `20260830T0804Z_receipt_fast_path_ladder_decouple_v1`.
- Backup:
  `/opt/weather-hunt/backups/explicit-source-guard-scope-v1-20260830T0822Z`.

## Frozen proof

- Historical errors audited: `12` (`8 OPKC + 4 ZGSZ`).
- Root cause: WU-only station identity guards were incorrectly applied to an
  exact proven `NOAA_WRH` event-contract authority.
- Historical events replayed into runtime/economics: `0`.
- Natural OPKC `29→30`: atomic/card `PROVEN`, source-to-book `20.221s`, final
  paper terminal `REJECTED / FULL_CONTROL_VALUE_REJECTED`.
- Natural Jinan: explicit `PARTIAL` card and
  `REJECTED / CARD_NOT_PROVEN`; no synthetic exact-next substitution.
- Post-boundary funnel:
  `7 requests → 7 results → 7 cards → 7 terminal receipts`.
- New unexplained source identity errors: `0`.
- Delivery gaps and silent drops: `0`.
- Measurable source-to-book latency: p50 `18.23s`, p95 `136.32s`, max
  `174.22s`.
- Runtime identity: `503/503 PROVEN`; shared writers `0`.
- Tests: `6526 passed`, `29 skipped`, `182 subtests`.

## Safety and forward boundary

Model, Transition V2, basket selection, sizing, TP, owners/PnL formulas,
live, orders, risk and Telegram were not changed. Fleet remains honestly
`BROKEN` for retained historical latency/model-context evidence, and the
pre-existing `polymeteo-deadman-68.service` failure remains outside this
repair. A ZGSZ-specific natural repeat is still useful additional evidence,
but the repaired shared guard branch already has a defect-specific OPKC
natural proof.

Stage 3 is not authorized or started by this checkpoint.
