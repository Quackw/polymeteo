# Server68 official peak index repair V1 — 2026-08-30

## Scope and cause

Background-only optimisation of Peak Timing and city station-day evidence.
No forecast/model, reached, Transition V2, selection, sizing, TP, owner,
position, settlement or PnL code is changed. No timer interval, priority,
quota or activation boundary is changed. Server174 is not modified.

Fresh Server68 profiling found that Peak Timing spent **13.235 seconds**
inside `forward_peak_for_station` out of a 14.726-second run. It rebuilt and
parsed the same approximately 1,274 official closeout records separately for
each of 762 retained weather rows. Only 82 rows survived the ordinary output
filters. This is repeated computation, not a slow weather API or exact book.

`build_forward_peak_index` now parses the immutable in-memory input once per
report invocation and groups eligible evidence by station. Each query still
applies its own market date and observation cutoff. Source identity,
finalisation, alignment, ordering, same-date deduplication, percentiles and
output schema remain unchanged. There is no persistent/shared index writer.
The city station-day report reuses the same helper once per invocation.

An experimental signature-state compaction was measured but **not retained**:
it saved little CPU and would unnecessarily change cache schema. Signature
state remains v2, with the existing journal and append/dedup behaviour.

## Fixed-input equivalence

Both versions used one frozen set of mutable inputs, identical caches and
the same evaluation timestamp. An earlier comparison against live-changing
inputs was discarded: the next ladder generation crossed the chosen cutoff.
It was not used as evidence for either equivalence or a code defect.

| Isolated run | CPU seconds | Wall seconds | Peak RSS |
|---|---:|---:|---:|
| Previous Peak Timing | 12.67 | 13.41 | 119,124 KiB |
| Indexed Peak Timing | 1.68 | 1.82 | 118,856 KiB |
| Previous city health, 79 events | 1.215 | not measured separately | not measured separately |
| Indexed city health, same 79 events | 0.084 | not measured separately | not measured separately |

The final installed release was separately rechecked against the original:
old **14.36 CPU-s / 16.37 wall-s**, new **3.08 CPU-s / 3.41 wall-s**;
all 82 rows and both byte hashes below again matched. That run included
additional incremental journal reads, so it is not substituted for the first
paired measurement. Both trials demonstrate the same eliminated hotspot.

Peak Timing CPU fell about **87%** in this paired run. All 82 output rows,
safety/data-quality fields and priority rows matched. Replay appended zero
rows in both versions. Journal and signature-state bytes matched:

- journal SHA256:
  `14e25076151505f4abfe1d58c1471255c8e4834e29598f57ab1fa644cea9de17`;
- signature-state SHA256:
  `b5149d537cf36ef89a96d30341f7d3cad82383b8066de59d3c520e8ba4380bdb`;
- city report, excluding only generation wall-clock:
  `88c6ccbc03076003737da783fc10c1911a3179930c9b4d31aaa028cdcb993039`.

Server68 proof files:
`/tmp/peak-final-index-proof-20260830T1907Z/receipt.json`,
`/tmp/peak-final-index-proof-20260830T1912Z/receipt.json` and
`/tmp/peak-equivalence-frozen-20260830T185700Z/inputs/`.
The earlier append canary also matched 65 newly appended rows byte-for-byte.
No retrospective strategy entry or PnL was created by these isolated tests.

## Tests and deployment

- Focused tests: **53 passed**.
- Full suite: **6547 passed, 29 skipped, 182 subtests**.
- New regression tests cover indexed/direct equality at different cutoffs,
  missing station evidence and one index build per report.
- Runtime manifest additionally tracks the official-peak helper and the
  Peak Timing entrypoint; total closure becomes 518 files.
- Frozen protected model/economic artifacts: **20/20 unchanged**.
- Original rollback release:
  `/opt/weather-hunt/releases/20260830T1600Z_canary_incremental_freeze_v1`.
- Narrow backups and switch receipts:
  `/opt/weather-hunt/backups/20260830T1915Z_official_peak_index_v1` and
  `/opt/weather-hunt/backups/20260830T1920Z_official_peak_index_v1`.
- Final active release:
  `/opt/weather-hunt/releases/20260830T1920Z_official_peak_index_v1`,
  activated at **2026-08-30T19:11:20.929969Z**. The prior short staging
  activation was refined before its next scheduled Peak Timing cycle to avoid
  adding even an unnecessary empty-station predicate; original semantics are
  retained. Both switches preserved paper-state bytes.
- Paper SHA256 immediately before/after the final switch:
  `25203254af1620c9ed27548227cfc7317a21dfb253d11260dce282154b44f027`.
- Fresh post-switch identity **518/518 PROVEN**, topology **PROVEN**.
- Durable paired canary receipts are retained in the final backup's `proof/`
  directory. No journal/cache migration was installed.

## Natural scheduled run and post-install health

The unchanged timer started the installed release at **19:12:47Z** and it
finished successfully at **19:14:28Z**: **101 wall seconds / 10.063 CPU
seconds**, 82 rows. The previous production cycle was **180 wall seconds /
15.968 CPU seconds**. This first run was explicitly `full_initial_scan`
(23,651 weather lines, 260,996,496 bytes) plus bounded market bootstrap:
the pre-existing cache keys include the release directory. It is therefore
not labelled a warm steady-state benchmark. The first cycle reached its
unchanged 192 MiB memory cap, with **oom=0, oom_kill=0, swap=0**.

Post-install checks at approximately 19:15Z:

- identity **518/518 PROVEN**;
- topology **126/126 PROVEN**, hashes 136 matched, mismatch/unregistered/
  shared writers **0**;
- `PAPER_EVIDENCE_HEALTH=NEEDS_EVIDENCE`, **no BROKEN checks**;
- failed systemd units **0** on both servers;
- model/economic freeze **20/20 PROVEN**, same activation boundary;
- **167 owners / 167 positions**, no removed or modified existing records
  in the checked window; whole state may refresh its ordinary metadata;
- Canary1 **561 valid transitions / 561 cards**, delivery gaps **0**,
  trading mutations **0**;
- fleet **AMBER**: 102/102 sources/routes, 12 unchanged model-context gaps;
  102 measured cards after the direct-intake boundary, **0 over 300 seconds**;
- Server68 load approximately **6.8**, available RAM **2.68 GiB**, swap
  **230 MiB**, disk approximately **80%**; contention remains;
- Server174 unchanged, executor **active / NRestarts=0**, load **0.83**,
  available RAM **2.23 GiB**, swap **82 MiB**, disk approximately **80%**.

Durable first-run receipt:
`/opt/weather-hunt/backups/20260830T1920Z_official_peak_index_v1/post_first_natural.json`.

The **warm natural scheduled cycle** ran at **19:19:42–19:20:08Z**:
**26 wall seconds / 2.381810 CPU seconds**, `Result=success`, 82 rows.
It incrementally processed 8 new weather observations and 250 book lines
(127 accepted quotes), with no bootstrap and no schema migration. Relative
to the last old production cycle, CPU fell **85.1%** and wall time **85.6%**.
This is not just a zero-input synthetic replay. The existing 10% CPU quota,
Nice=19 and timer settings were unchanged.

Receipt: `warm_natural.json` in the final backup directory. Verdict for this
bounded optimisation: **PROVEN** (fixed-input equality plus successful cold
and warm natural runs). No model-quality or profit conclusion is drawn from
a background-report speedup.

Final 19:20Z verification retained **167 positions / 167 owners**, removed
records 0 and changed owners 0. Three positions advanced through the normal
running lifecycle: fresh `last_mark_evidence` / `open_mark_usd`, appended
lifecycle IDs, and two `PAPER_FILLED → OPEN` status transitions. Entry,
sizing and realised/settlement accounting fields were unchanged. These are
forward market marks, not a historical PnL rewrite; the full state is not
claimed byte-identical across a running market window. Final identity,
topology and failed-unit checks stayed clean, fleet stayed AMBER, Server68
load was 5.90/6.38/6.49, and Server174 remained active with NRestarts=0.
Receipt: `final_health.json` in the final backup directory.

## Limits

This is not evidence that all Server68 contention is solved. Before the
repair, load was about 5.9 and CPU PSI about 98–99%, despite approximately
2.8 GiB available RAM. Many other jobs compete on the same two CPUs.
At the previous five-minute-after-completion cadence, this repair removes
roughly 0.03–0.04 average CPU core of repeated Peak Timing work; it does not
release an entire core. Any reduction of source-to-book latency requires
separate new natural-event measurements, not inference from this benchmark.

Fleet was `AMBER / NEEDS_COVERAGE` before activation: 102/102 exact source
identities and routes supported, bridge/canary delivery gaps 0, 100 measured
post-direct-intake cards with no five-minute breach, but 12 incomplete model
contexts. Those evidence gaps are not relabelled or repaired in this change.
