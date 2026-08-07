# Server 68 source and causality repair — 2026-08-07

## Scope

Paper/shadow only. Live, Telegram, risk and orders were not changed.

## Findings

- Several active server entrypoints were byte-identical to tracked scripts but
  ran from the historical `work/` path. Runtime aliases are now explicit in
  the canonical identity manifest instead of appearing as unknown code.
- Compute-worker generations are checksum-verified, constrained to a fixed
  file list, atomic, shadow-only and freshness-limited.
- The Moscow NOAA WRH/Synoptic observer produced no usable observation in
  5,628 captures: 2 `credentials_required` and 5,626 `unavailable`; the
  current failure is HTTP 403. Its output never had settlement permission.
- The legacy Herbie live-fusion bias memory learned from provisional same-day
  outcome labels. That violates causal training and could affect the exact
  bucket surface through the ladder capture.

## Repairs

- Provisional outcomes can no longer train Herbie bias memory.
- A new, empty official-only bias epoch is used; the old journal is retained.
- Herbie fusion remains an observation but has `decision_influence=false`.
- The ladder and atomic probability passport exclude Herbie unless explicit
  decision influence is present. IFS and AIFS remain available.
- The Moscow observer is retired without deleting its latest snapshot or
  append-only history.
- A retired-unit manifest makes accidental reactivation a `BROKEN` topology
  state rather than a silent green state.

## Preserved Moscow evidence

- latest snapshot SHA-256:
  `93e40b4bbdf87d0afe075a284e02f54fab7f69f3069bb6167bdfd36160eb83bc`
- history SHA-256:
  `d74a572072eebc8e5e7733bc5a0ba91584800a1fcb89967da741b669e4c82b94`
- history rows: `5628`

This repair does not prove profitability. It removes one source of target
leakage and one permanently unavailable polling loop.
