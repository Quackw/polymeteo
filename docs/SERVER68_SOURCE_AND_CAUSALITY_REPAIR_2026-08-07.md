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

## Canonical runtime closure follow-up

The remaining historical research/accounting runtime was imported without
changing its behavior:

- 28 server-only files, including the complete transitive import closure, are
  now owned by canonical Git;
- each imported file was byte-compared with the running server copy before
  import;
- all imported modules compile and import locally;
- an AST safety regression forbids process spawning and external HTTP write
  methods in this closure;
- the full local suite passed: 5,068 tests, 21 skipped, 179 subtests;
- after canary deployment of the two manifests, runtime code identity is
  48/48 `PROVEN` and active entrypoint identity is 100/100 matched;
- runtime topology is now 76/77 `PROVEN`, 1 `NO_EVIDENCE`, 0 `BROKEN`.

The only remaining topology `NO_EVIDENCE` is WeatherBuck v2. Its last three
memory-cgroup OOM events occurred at 06:34, 06:49 and 07:04 UTC on
2026-08-06. Subsequent scheduled runs succeeded under the unchanged 500 MiB
limit: 61 successful runs and zero failed runs after the final OOM, with
recent peaks mostly around 350 MiB. It must remain
`NO_EVIDENCE` until 07:04 UTC on 2026-08-07 and a new health audit confirms a
complete 24-hour OOM-free window.

Storage was checked separately because the raw ladder journals are large.
The server has 19 GiB free (76% used); hot outputs occupy about 28 GiB and the
verified cold archive about 5.4 GiB. The canonical archive timer keeps the
current and previous UTC day hot, verifies gzip restoration before removing a
hot copy, and had zero conflicts. A fresh dry run found zero overdue archive
candidates. Large current-day files are therefore expected hot evidence, not
an unbounded archive failure; capacity still remains a monitored server
surface.

The evidence health report remains `NEEDS_EVIDENCE`, with 21 `PROVEN`, 11
`NO_EVIDENCE` and 0 `BROKEN` invariants. The remaining non-topology gaps are
causal evidence gaps: new official closures, a real fresh executable paper
entry, a completed replacement with real bid/ask/depth/fees, and same-event
v11/v12 comparison. They cannot be honestly converted to `PROVEN` by a code
change or by replaying with knowledge of the result.
