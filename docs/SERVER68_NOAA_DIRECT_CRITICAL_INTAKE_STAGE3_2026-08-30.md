# Server68 NOAA Direct Critical Intake — Stage 3

Дата: `2026-08-30`  
Boundary: `SERVER68_NOAA_DIRECT_CRITICAL_INTAKE_V1_20260830T093645Z`  
Режим: `PAPER/SHADOW ONLY`  
Итоговый вердикт: `TECHNICAL PROVEN / NATURAL OUTAGE CARD PENDING`

## Результат

Прямой intake на Server68 реализован и доказал способность самостоятельно
опрашивать публичный AviationWeather/NOAA METAR endpoint, фиксировать immutable
receipt и пробуждать существующий единственный bridge. Проверка после
восстановления Server174 обнаружила переходный неполный control snapshot по
`SAEZ`, поэтому активация была fail-closed отменена. Следующий transport
доставил полный `09:00Z` METAR; пять последовательных shadow и четыре active
цикла дали `45/45, mismatch 0`, после чего direct intake был повторно
активирован.

Торговая логика не менялась: reached, Transition V2, model/ensemble,
basket selection, exact-book, sizing, TP, owners и PnL остались прежними.
Live/orders/risk/Telegram не включались.

## BEFORE → AFTER

```text
BEFORE
NOAA/AWC
  → Server174 executor/publisher
  → immutable generation/receipt
  → Server68 10-second transport pull
  → receipt trigger
  → canonical bridge → atomic → Transition V2 → exact book → card

AFTER (active)
NOAA/AWC
  → Server68 direct intake (10 seconds)
  → immutable receipt + durable claim
  → canonical bridge → atomic → Transition V2 → exact book → card

Server174
  → immutable control/fallback copy only
  → ensembles/research/background compute
  → no automatic critical-path wake-up

```

## Read-only audit of the former dependency

Server174 performed three functions before reached:

1. polled public NOAA/AWC observations;
2. maintained the station-day high water and first-seen clock;
3. published immutable receipt generations which Server68 pulled every ten
   seconds.

The Server68 pull validated immutable identities/hashes and retried transport,
but a Server174 executor or transport outage meant that no new receipt could
reach the trigger. Thus Server174 was an availability dependency even though
Server68 already owned reached, atomic, cards and all economic state.

## Direct intake and identity

- endpoint: public `aviationweather.gov/api/data/metar`;
- eligible event-contract roster: `47` stations;
- normally returned by AWC during proof: `45`; AWC temporarily omitted `KBKF`
  and `MPMG`, which is explicit diagnostic evidence and not silently filled;
- exact current observation equality against the Server174 control reached
  `45/45`, mismatch `0`;
- cumulative exact observation identities: `95` across `45` stations;
- every receipt is keyed by station, local date, previous/new high water,
  source observation identity, first-seen and persisted clocks;
- Server68 direct intake is the sole active critical receipt publisher;
- canonical bridge remains the sole request writer;
- atomic worker remains the sole exact event/token/book writer;
- shared write targets: `0`.

Most direct-ahead/control-ahead rows were temporal leads. During recovery one
non-temporal mismatch appeared: `SAEZ` had matching temperature but the
Server174 control row had an empty observation timestamp, a different raw
payload and a different observation identity. It was not accepted as
equivalence: activation rolled back immediately. The next complete transported
snapshot contained the same `SAEZ 300900Z COR ... 04/04` METAR and exact
identity as direct intake. Five shadow and four active comparisons then
remained `45/45, mismatch 0`.

## Activation incident and fail-closed rollback

The first activation exposed a real batch defect. At `09:25:30Z`, one intake
cycle produced three natural receipts:

- `EGLC 19→20`;
- `LIMC 25→26`;
- `LTAC 21→22`.

The trigger claimed all three, but the old bridge read only mutable
`latest.json`; therefore only one direct request was initially emitted. The
activation was immediately rolled back to the proven Server174 path. No
synthetic observation, historical PnL or forced entry was created.

The repair makes the same canonical bridge drain every immutable receipt named
in the durable claim queue. It does not add a writer. Regression proof:

- two sequential immutable receipts → two distinct requests;
- replay → zero duplicates;
- full suite: `6538 passed, 29 skipped, 182 subtests`.

On repaired activation the bridge loaded four durable receipts, produced three
valid direct candidates and emitted only the one request still absent. The
other two identities were already present through the old/canonical paths.
Final representation of the original batch: `3 receipts → 3 requests → 3
atomic terminal results → 3 cards`; silent loss after recovery: `0`.

## Natural traces

| Station | Source first seen | Request | Exact book | Source→book | Result/card |
|---|---:|---:|---:|---:|---|
| LTAC | 09:25:30 | 09:25:38.516 | 09:26:12.710 | `42.710s` | atomic PROVEN after retry; card PARTIAL; paper REJECT `CARD_NOT_PROVEN` |
| LIMC | 09:25:20 | 09:28:34.307 | 09:28:37.708 | `197.708s` | old ladder recovered it before repaired activation; atomic/card PROVEN; unchanged paper logic created an entry |
| EGLC | 09:25:30 | 09:36:48.533 | 09:36:54.404 | `684.404s` | durable-queue recovery proof; atomic/card PROVEN; excluded from latency acceptance |

Only LTAC is a valid timely direct natural latency sample. EGLC proves lossless
recovery, not fast-path latency. More post-boundary natural samples are still
required before giving a p50/p95 statement for Stage 3.

## Controlled Server174 outage and recovery

The Server174 receipt-pull timer on Server68 was disabled while the direct
timer remained active. During the outage window:

- direct NOAA polling continued every ten seconds;
- `45` stations continued to be observed;
- control could lag while direct observations advanced;
- a single public HTTP read timeout was explicit and the next timer cycle
  recovered automatically;
- no new natural station-day high water occurred in this short window.

After transport recovery:

- Server174 executor was active, `NRestarts=0`;
- pull recovered successfully;
- request journal remained exactly `7655` lines and SHA256
  `49fc0ee3875562ac9d914e068fdebfd4748d0f23235f73e5f320b01d3c130a96`;
- duplicate requests/entries from recovery: `0`.

Therefore independent NOAA polling and duplicate-safe recovery are `PROVEN`.
The stronger claim “a brand-new high water traversed all the way to a card
while Server174 was unavailable” remains `PENDING NATURAL EVIDENCE`, because
no high water occurred in the outage window. The transient `SAEZ` control
divergence triggered a real fail-closed rollback; reactivation occurred only
after repeated exact convergence. Nothing was simulated or backfilled.

## Runtime health

- runtime identity: `510/510 PROVEN`;
- canonical entrypoint hashes: `134` matched, mismatch `0`;
- shared writers: `0`;
- bridge/canary delivery gaps: `0/0`;
- source identities: `102/102 PROVEN`;
- transition routes: `102/102 supported`;
- Server174 executor: active, `NRestarts=0`;
- main reported PnL file remained byte-identical through installation.

Global topology/fleet are not called GREEN. Fleet remains `BROKEN` because it
retains seven historical post-boundary latency breaches and twelve old missing
model-context rows. Server68 also retains the pre-existing disk/deadman alarm:
disk about `89%`, load about `9`, failed `polymeteo-deadman-68.service`.
Server174 retains its pre-existing deadman alarm. A separate Source Lead remote
pull was also failed at the final snapshot. These are outside this narrow
repair and were not masked; therefore the global `systemctl --failed = 0`
acceptance condition is not met even though direct-intake units are healthy.

Some authoritative state hashes changed because the unchanged running system
naturally processed new cards (including the LIMC paper entry); this is normal
forward activity, not a migration rewrite. No historical position, owner or
PnL row was edited by the deployment.

## Failure semantics

1. **Critical path depends on Server174?** No for new NOAA intake. Server174 is
   control/background only.
2. **Single publishers?** Server68 direct intake owns critical receipts;
   canonical bridge owns requests; atomic owns exact books; existing paper
   bridge owns economic state.
3. **If Server174 fails?** Server68 continues direct polling and causal intake;
   research/control copies lag and later catch up idempotently.
4. **If Server68 fails?** Critical path stops fail-closed. Server174 does not
   become a second owner and cannot create requests/cards/entries.
5. **Duplicates?** Durable receipt/request identities plus one canonical writer
   suppress replay; recovery test produced zero duplicates.
6. **Trading logic changed?** No.
7. **Latency after three stages?** Best strict Stage-3 natural trace is
   `42.710s` source-to-book. A Stage-3 distribution is not yet proven from one
   timely independent sample.

## Release and rollback

- active release:
  `/opt/weather-hunt/releases/20260830T0940Z_noaa_direct_lossless_queue_v1`;
- rollback release:
  `/opt/weather-hunt/releases/20260830T0905Z_noaa_direct_shadow_compare_v1`;
- unit backup:
  `/opt/weather-hunt/backups/20260830T0940Z_noaa_direct_lossless_queue_v1`.

Rollback restores the old release symlink and backed-up unit/drop-ins. Runtime
state must not be restored or rewritten.

## Final verdict

`TECHNICAL PROVEN / NATURAL OUTAGE CARD PENDING`.

Server174 is no longer an architectural availability dependency for NOAA
critical intake. The multi-receipt queue is lossless, writer ownership is
preserved and recovery is duplicate-safe. The remaining evidence item is a
naturally occurring high-water-to-card trace during a bounded Server174
transport outage; the short outage window contained no high-water advance.
