# WeatherBuck closeout compaction and health classification V1

## Scope

Boundary: `WEATHERBUCK_CLOSEOUT_COMPACTION_AND_HEALTH_V1_20260826T113956Z`.

This is an operational repair of the legacy WeatherBuck paper observer on
Server68. It does not change Transition V2, weather probabilities, bucket
selection, sizing, TP, owner semantics, positions, PnL, live trading, orders,
risk or Telegram.

## Proven root cause

`weather-weatherbuck-early-paper.service` timed out at its 180 second systemd
deadline. The unit was already intentionally `--closeout-only`, but the active
runner still decoded and indexed the full 33 MB source, retained a 73 MB state,
rebuilt entry-side structures it had no authority to use, and serialized the
same 10,000 observations and 1,146 positions into both state and a 56 MB report.
With `MemoryMax=256M` this caused swap and I/O pressure. The failed run wrote
state at `11:12:08Z` but left the report at `10:42:23Z`, so health correctly saw
an incomplete cycle.

A separate transient health alarm came from the intentionally disabled live
hardening step. The final live loop already treated that condition as
`blocked_integrity`, but the faster freshness guard could observe the
intermediate `error`. The guard now classifies only the exact sole failure
`build_project_integrity_audit` + return code `2` + `hardening guard is block`
as a warning. Any additional failed step and any paper evidence failure remain
critical.

## Repair

- The exact safety version already active on Server68 (`--closeout-only`,
  streamed compact JSON and frozen new entries) is now present in Git.
- Closeout-only cycles project source rows only for existing open-position
  opportunity IDs and exact tokens.
- They do not fingerprint, retain, group or evaluate new observations and do
  not create or replace entries.
- Full evidence remains in `weatherbuck_early_paper_state.json`; immutable
  lifecycle events remain in `weatherbuck_early_paper_journal.jsonl`.
- `WEATHERBUCK_EARLY_PAPER.json` is now a compact operational summary with
  explicit pointers to those evidence stores instead of duplicating them.
- The installed systemd unit and both runtime hash manifests were updated to
  the exact Git hashes.

## Server68 proof

Backup:
`/opt/weather-hunt/backups/weatherbuck-closeout-compaction-v1-20260826T1138Z`.

Isolated canary:

- wall time: `76.37s` (deadline `180s`);
- result: `success`, exit status `0`;
- positions: `1146 -> 1146`;
- open positions: `884 -> 884`;
- retained observations: `10000 -> 10000`;
- new entry evaluations: `0`;
- entry mutations: `0`;
- live order mutations: `0`;
- report size: `56,428,779 -> 2,212` bytes;
- state and report generation: both `2026-08-26T11:39:56Z`.

The first natural timer cycle under normal concurrent load also completed
successfully before the deadline. Its state and report generation both equal
`2026-08-26T11:42:16Z`, with the same 1,146 positions, 884 open positions and
10,000 retained observations, and with zero entry/live mutations. The next
timer activation was scheduled normally.

Post-repair health:

- failed systemd units: `0`;
- WeatherBuck topology: `PROVEN`, last result `success`, exact entrypoint hash
  matched;
- runtime identity: `279/279 PROVEN`;
- canonical entrypoints: `128/128 MATCH`;
- `PAPER_EVIDENCE_HEALTH`: `NEEDS_EVIDENCE`, with `0 BROKEN` checks;
- freshness guard consecutive failures: `0`;
- disk: 77% used, 19 GB available;
- RAM: 2.4 GiB available; swap: 535 MiB used of 2 GiB.

The remaining topology `NO_EVIDENCE` belongs to the separate unregistered
`weather-source-lead-causal-model-v1` observational role. It is not a failure
of this WeatherBuck repair and was not changed here.

## Verification

- focused WeatherBuck/freshness tests: `34 passed`;
- topology/identity closure is covered by the green full suite;
- full suite: `6235 passed`, `29 skipped`, `180 subtests passed`.

## Runtime hashes

- `work/run_weatherbuck_early_paper.py`:
  `09bbb67fc537bf1c166597b4b3d7855af7b3078c97094c8fc80daa5d477b3157`
- `deploy/bin/weather_hunt_freshness_guard.py`:
  `db10efd37feeed5a7babde46640ef08f292fcc728b1b548b13b490dcd63ad638`
- `deploy/systemd/weather-weatherbuck-early-paper.service`:
  `830499f55fa83d943b51db0904b2f6761169f3216c248532c58733a4c37bf945`
