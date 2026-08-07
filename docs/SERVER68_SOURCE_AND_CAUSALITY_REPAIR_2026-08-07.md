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

## Server 68 canary acceptance

Fresh checks after deployment of commit `fa7d9e7c`:

- `weather-hunt.service`: active, `NRestarts=0`;
- failed systemd units: `0`;
- `weather-paper-evidence-health.service`: successful;
- runtime code identity: `PROVEN`, 20 of 20 frozen entries match;
- runtime topology: 77 active timers, 56 `PROVEN`, 21 `NO_EVIDENCE`,
  0 `BROKEN`;
- retired units reactivated: `0`;
- fresh kernel OOM events on 2026-08-07: `0`;
- WeatherBuck v2 remains `NO_EVIDENCE` until its 24-hour OOM-free stability
  window completes; its latest run succeeded under the existing memory limit;
- compute sync from server 174: `ok`, `shadow_only=true`,
  `live_trading_allowed=false`; AIFS, GEFS, HRRR, IFS and NBM generations are
  present, and the latest HRRR generation was published successfully;
- the latest temperature-ladder generation has 1,738 retained rows, zero
  fetch errors and a paper-only safety contract;
- the matching atomic passport contains 79 events: 47 current or past events
  have current YES, current NO, +1 YES and +2 YES in one generation; 32 future
  events are explicitly pending their market day;
- Herbie is retained in all ladder observations with
  `decision_influence=false`; the exact-bucket proxy used two models
  (IFS+AIFS), and the atomic passport contains no Herbie forecast model.

Server 174 was read-only checked: zero failed units, no fresh kernel OOM and
the collector plus read-only observers remain active. Its long-standing dirty
working tree was not changed.

## Remaining explicit boundary

The 21 topology `NO_EVIDENCE` states are not hidden green states:

- 20 historical research/accounting timers still run server-only entrypoints
  that are not owned by the canonical Git tree. They remain isolated from
  live, Telegram, risk and orders, but must be either imported with their full
  dependency closure and tests or retired with their history preserved.
- WeatherBuck v2 needs a complete 24-hour OOM-free window before its runtime
  stability can become `PROVEN`.

The evidence health report is `NEEDS_EVIDENCE`, with 21 `PROVEN`, 11
`NO_EVIDENCE` and 0 `BROKEN` invariants. The remaining non-topology gaps are
causal evidence gaps: new official closures, a real fresh executable paper
entry, a completed replacement with real bid/ask/depth/fees, and same-event
v11/v12 comparison. They cannot be honestly converted to `PROVEN` by a code
change or by replaying with knowledge of the result.
