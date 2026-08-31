# Polymeteo — сквозной аудит critical chain и безопасного упрощения

Дата: `2026-08-30`

Режим: `READ_ONLY`

Вердикт: `NO SILENT DROP IN AUDIT WINDOW / LATENCY AND AVAILABILITY RISKS REMAIN`

## Границы и метод

- Полная chain-boundary: `TRANSITION_MULTISTEP_DELIVERY_V1_20260828T042000Z`
  (`2026-08-28T04:20:00Z`). Более ранняя stabilization boundary замораживает
  экономику, но не является границей полного downstream-accounting.
- Текущая latency-boundary:
  `SERVER68_NOAA_SOURCE_FAST_PATH_V1_20260829T191600Z`.
- Для reached-accounting использован замороженный read-only срез Server68 на
  `2026-08-30T07:11:00Z` с десятиминутным grace cutoff
  `2026-08-30T07:01:00Z`, чтобы активный request не был ошибочно назван
  `SILENT_DROP`.
- Identity связывалась по `request_id`, а atomic result с card — дополнительно
  по `book_snapshot_sha256`. Последний retry по одному request_id не
  подменяет ранее доказанный causal result.
- Файлы на Server68/174 не изменялись; services не перезапускались.

## 1. End-to-end funnel

### Текущий market preflight

| Stage | Input | Output | Stopped | Reason |
|---|---:|---:|---:|---|
| market event | 102 | 102 | 0 | event identity PROVEN |
| exact source identity | 102 | 102 | 0 | 96 NOAA/WRH, 4 WU, 2 HKO |
| observation present | 102 | 80 | 22 | все 22 относятся к будущей дате 2026-08-31, не текущая потеря |
| transition route | 102 | 102 | 0 | supported 102, unsupported 0, observation-only 0 |
| frozen model context | 102 | 90 | 12 | шесть cold-start stations × две даты |

Cold-start stations: `HKO`, `LTFM`, `ZSJN`, `UUWW`, `MPMG`, `ZHCC`.
Это `EXPECTED_MISSING / NO_PRIOR_CAUSAL_STATION_DAYS`, а не потерянные
наблюдения. Исторический context не восстанавливается задним числом.

### Все reached после chain-boundary

| Stage | Input | Output | Stopped | Reason |
|---|---:|---:|---:|---|
| reached/request identity | 534 | 534 | 0 | 50 stations, 110 station-days |
| atomic terminal result | 534 | 534 | 0 | PROVEN 423, NO_EVIDENCE 81, latest retry BROKEN 30 |
| observer record | 534 | 522 | 12 | 12 explicit atomic source-identity errors |
| visible causal card | 522 | 522 | 0 | PROVEN 257, PARTIAL 265 |
| exact target/token/book | 522 | 284 | 238 | explicit NO_EVIDENCE; no neighboring token or late fallback |
| strict model/value decision | 522 | 257 | 265 | fail-closed incomplete source/model/features |
| paper bridge receipt | 522 | 522 | 0 | ENTRY 70, REJECTED 452 |
| owner/position for ENTRY | 70 | 70 | 0 | CLOSED_TP 17, OPEN 38, PAPER_FILLED 15 |

`latest retry BROKEN 30` не означает 30 потерянных событий: 18 identities уже
имели causal card и terminal paper receipt. Только 12 остановились до card, и
все 12 имеют явную ошибку.

Основные terminal reasons:

- `CARD_NOT_PROVEN`: 265;
- `STATION_DAY_OWNER_ALREADY_EXISTS`: 150;
- `FULL_CONTROL_VALUE_REJECTED`: 24;
- `EXACT_NEXT_MARKET_MISSING`: 13;
- `source_identity_conflict`: 8 (`OPKC`);
- `source_identity_not_proven`: 4 (`ZGSZ`).

Jinan (`ZSJN`) отдельно проверен: 27 reached identities, 27 PARTIAL cards,
каждая заканчивается explicit `CANARY1_STAGE_NOT_PROVEN:source`. Основная
причина остаётся `atomic_event_source_incomplete`; это дефект покрытия, но не
silent drop. Cold-start model context является вторичным ограничением.

## 2. Строгий reached-accounting

| Total reached | Paper entry | Rejected | Unsupported | Expired | Explicit error | Silent drop |
|---:|---:|---:|---:|---:|---:|---:|
| **534** | **70** | **452** | **0** | **0** | **12** | **0** |

Инвариант выполнен:

`534 = 70 + 452 + 0 + 0 + 12`

В доказанном окне нет `reached → ???`. Однако это не означает полного GREEN:
12 explicit source errors и новая latency-деградация остаются реальными
hard/coverage failures.

## 3. Latency

Ниже только PROVEN cards после актуальной latency-boundary и до grace cutoff,
`n=70`. Полный fleet-report, сформированный немного позднее, содержит 77
измеримых cards: `71 <=300s`, `6 >300s`, max `388s`; оба среза согласуются по
шести SLA failures.

| Stage | Count | p50 | p95 | Max | >60s / >120s / >300s |
|---|---:|---:|---:|---:|---:|
| raw observation time → source first seen | 70 | 401.5s | 1438.5s | 3314s | 69 / 68 / 62 |
| source first seen → immutable publication | 44 | 0.0s | 1.0s | 1.0s | 0 / 0 / 0 |
| immutable publication → reached captured | 44 | 140.5s | 279.2s | 348s | 29 / 26 / 2 |
| source first seen → reached captured | 70 | 105.4s | 249.8s | 348s | 39 / 32 / 2 |
| reached captured → request created | 70 | 14.2s | 45.3s | 46.4s | 0 / 0 / 0 |
| request created → atomic worker | 70 | 0.65s | 19.6s | 24.2s | 0 / 0 / 0 |
| worker → exact capture | 70 | 0.0s | 0.0s | 0.0s | 0 / 0 / 0 |
| exact capture → book | 70 | 3.0s | 8.0s | 12.6s | 0 / 0 / 0 |
| source first seen → book | 70 | 140.8s | 305.8s | 387.8s | 40 / 36 / 6 |
| book → Transition decision | 70 | 0.0s | 0.31s | 0.58s | 0 / 0 / 0 |
| decision → visible card | 70 | 7.9s | 390.7s | 407.2s | 19 / 17 / 14 |

`raw observation → first seen` включает задержку публикации провайдера и
polling до первого фактического появления в системе. Торговый causal clock
начинается с `source_first_seen`.

Шесть текущих >300s cases: `NZWN 16→17`, `ZBAA 27→28`, `ZBAA 32→33`,
`ZSQD 26→27`, `RJTT 25→26`, `ZUCK 28→29`. В пяти случаях, где immutable
receipt найден в локальном архиве, `publication → reached` занял
`237–348s`. Exact HTTP/book после старта worker занял лишь секунды.

Главный bottleneck доказан: не Polymarket CLOB и не Transition model, а
`published receipt → full ladder / claim / source bridge → reached request`.
Нынешний source trigger запускает полный all-market temperature ladder, после
которого canonical source bridge пишет request. Поэтому fast receipt всё ещё
ждёт тяжёлую общую генерацию.

Observer/card visibility также имеет длинный хвост, но book и Transition
decision к этому моменту уже существуют; это в первую очередь задержка
отчётности/paper bridge, а не потеря рыночного book edge.

## 4. Фактическая архитектура и сложность

### CURRENT

```text
Server174 observation/day_state
  → path publisher
  → immutable high-water receipt + SHA256
  → Server68 10-second pull
  → receipt claim/trigger service
  → FULL all-market temperature ladder
  → source bridge
  → append-only reached requests
  → atomic path/worker
  → exact event + exact token + causal book
  → Transition paired shadow observer
  → probability journal
  → Canary/card observer (value/execution/fee proof)
  → card journal
  → natural paper bridge
  → owner/position
  → lifecycle timer
  → TP / settlement
```

Paths и timers одновременно используются как event trigger + recovery
fallback. Само их наличие не является доказанным дублированием.

| Component | Class | Purpose / writer → reader | Merge/remove verdict | Risk |
|---|---|---|---|---|
| event/source authority | A REQUIRED CRITICAL | event → exact provider/station/date | keep | wrong source/bucket |
| Server174 observation + immutable receipt publisher | A REQUIRED SOURCE | source state → signed/hash receipt | keep for current route | Server174 outage stalls NOAA source |
| Server68 pull + claim gate | A REQUIRED CRITICAL | receipt → single claimed source identity | merge candidate only | duplicate/missed claim |
| full temperature ladder | B REQUIRED EVIDENCE/BACKGROUND | all markets/books/weather projection | remove from critical path, keep periodic | loss of broad evidence if deleted |
| canonical source bridge | A REQUIRED CRITICAL | source high-water → reached request | keep | silent/misidentified reached |
| atomic worker | A REQUIRED CRITICAL | request → exact event/token/book | keep one writer | shared writer / wrong book |
| Transition paired observer | A REQUIRED MODEL | atomic snapshot → frozen probabilities | merge candidate with card builder | model drift |
| Canary/card builder | A REQUIRED IN CURRENT ECONOMY | probability + book → value/execution/fee card | merge candidate with model worker | proof loss |
| paper bridge | A REQUIRED ECONOMY | card → explicit reject or owner/position | keep separate mutation boundary | duplicate owner/PnL |
| lifecycle | A REQUIRED ECONOMY | exact position token → mark/TP/settlement | keep | false TP/settlement |
| fleet/topology/evidence health | B REQUIRED EVIDENCE | all receipts → alarms/report | keep off decision path | invisible failures |
| source lead/divergence/new-tech/owner-blocked/reprice/reports | C RESEARCH | consume copies/projections only | move/offload separately | CPU contention if left on 68 |

Внутри доказанного economic chain нет компонента, который уже можно честно
удалить как class D. Есть два доказанных merge/bypass candidates, но они требуют
equivalence canary.

Фактическая topology Server68: 123 active unit surfaces, из них 122 timers;
roles включают 90 observers. Canonical entrypoints `133/133`, recursive
supervisor entrypoints `62/62`, shared write targets `0`. Topology сейчас
`BROKEN` не из-за shared writer, а из-за:

- `polymeteo-deadman-68.service` — downstream health alarm;
- `weather-edge-lab-remote-pull-v1.service` — nonzero last execution status
  (research route).

Server174 executor active, `NRestarts=0`, load около `0.4–0.7`, но
`polymeteo-deadman-174.service` failed. Следовательно мониторинговую границу
нельзя считать полностью доказанной.

### Server68 / Server174 boundary

- Shared writers: `0`.
- Server68 остаётся единственным paper/PnL/owner/lifecycle writer.
- Server174 не может менять paper/PnL.
- Но утверждение «critical path не зависит от Server174» **не подтверждено**:
  NOAA high-water receipt фактически создаётся на Server174 и каждые 10 секунд
  забирается Server68. При недоступности Server174 новые NOAA reached не
  появятся до восстановления этого upstream. Это availability dependency, не
  shared economic ownership.
- Большие causal journals между серверами не передаются; передаётся маленький
  immutable receipt. Research generations также идут через SHA256 manifests.

## 5. PROPOSED MINIMAL

```text
event contract
  → source observation
  → immutable high-water receipt
  → Server68 validate + canonical source bridge DIRECTLY
  → one reached request
  → one atomic exact event/token/book worker
  → one serialized Transition decision + causal card worker
  → explicit ENTRY or REJECT receipt
  → owner/lifecycle
  → TP / settlement

          ├─ immutable evidence/health
          ├─ periodic full ladder control
          └─ Server174 research/ensemble/reporting
```

Ключевое отличие: полный ladder, research и reporting ответвляются от critical
path. Они сохраняют evidence, но не задерживают exact request.

Потенциально после доказательства эквивалентности можно убрать из hot path:

1. один тяжёлый full-ladder wait (unit остаётся как periodic control);
2. один отдельный observer hop, объединив frozen model decision и card creation
   в одной serialized generation;
3. один scheduling-wrapper service, если claim атомарно сохранится внутри
   canonical bridge.

Это ориентировочно `2 логических этапа / 1 worker process / 3–4 systemd unit
surfaces`. Удалять их сейчас без canary нельзя. Дополнительно 4–5 тяжёлых
class-C jobs можно последовательно вынести с Server68, но это разгрузка, а не
изменение causal semantics.

## Прямые ответы

1. `SILENT_DROP`: **0 из 534 reached**.
2. В наблюдаемом окне поддерживаемый город не исчезал без terminal receipt.
   Гарантия будущего поведения пока `PARTIAL`: fleet RED, оба dead-man failed,
   а NOAA source availability зависит от Server174.
3. Больше всего reached останавливается на доказательстве source/model/card:
   265 explicit `CARD_NOT_PROVEN`; это fail-closed reject, не потеря.
4. Самая большая торговая задержка — `published receipt → reached`, p50 140.5s,
   p95 279.2s в доступных receipt-pairs.
5. Обязательны event/source identity, source bridge, atomic exact capture,
   frozen model/value decision, paper bridge, owner/lifecycle.
6. Evidence-only: immutable journals, fleet/topology health, broad ladder
   control. Research-only: divergence/lead/ensemble/owner-blocked/reprice.
7. Path+timer pairs — deliberate trigger/fallback, не доказанный duplicate.
   Лишний hot-path hop — full ladder перед bounded reached request.
8. Безопасный первый bypass — direct immutable receipt → canonical source
   bridge; затем merge model observer + card builder.
9. Minimal architecture показана выше.
10. Потенциальное сокращение: около 2 logical stages, 1 worker process и 3–4
    unit surfaces; точное удаление разрешается только после natural canary.
11. Максимальный выигрыш при минимальном риске: убрать полный ladder из
    receipt→request hot path, сохранив его периодическим control/evidence.

## План ремонта — не выполнен

1. **Самое безопасное:** создать тестовый direct receipt→request adapter внутри
   существующего canonical source-bridge ownership. Сравнить identity и request
   payload с текущим full-ladder route; только shadow canary, без entries.
2. После полного равенства переключить event trigger на bounded bridge, а
   полный ladder оставить periodic fallback/control. Дождаться natural canary:
   `delivery gaps=0`, `source→book<=300s`, paper-state hash unchanged.
3. Только затем объединять Transition probability observer и card builder в
   одну serialized immutable generation; paper bridge/lifecycle оставить
   отдельными economic boundaries. Параллельно по одному offload class-C jobs.

## Evidence

Server68:

- `/opt/weather-hunt/state/server68/outputs/station_max_jump_atomic_v1/requests.jsonl`
- `/opt/weather-hunt/state/server68/outputs/station_max_jump_atomic_v1/results.jsonl`
- `/opt/weather-hunt/state/server68/outputs/transition_v2_shadow_observer_v1/journal.jsonl`
- `/opt/weather-hunt/state/server68/outputs/transition_v2_canary1_observer_v1/cards.jsonl`
- `/opt/weather-hunt/state/server68/outputs/transition_v2_natural_paper_bridge_v1/receipts.jsonl`
- `/opt/weather-hunt/state/server68/outputs/transition_v2_natural_paper_bridge_v1/state.json`
- `/opt/weather-hunt/state/server68/outputs/transition_source_fleet_health_v1/latest.json`
- `/opt/weather-hunt/new-chat/outputs/runtime_topology_audit/latest.json`
- `/opt/weather-hunt/new-chat/outputs/source_high_water_receipt_v1/receipts/`

Frozen local snapshot SHA256:

- requests: `1892e5cb1e44c90d1e073e854957e35131769352e1fa0e0a0af0ad4d4baf77c1`
- results: `e44f9ca6abb1db00e82096c63fabf2143c9e340be425927ac01b19b4062ee845`
- observer journal: `68a2e0afe5e6463e23e0d5784d707643137aad5a55acc0741a46cb7eb57995e8`
- cards: `0e1a46576219c4fa052a200a1695685b8355fc4da7ed158f7b4b2a1ea298df10`
- paper receipts: `fa1c8629268a76c3fea425967f972f6e33307050297b4fca6e57e8628bc5b7da`
- fleet health: `3360566937cfad32ade118e91205e981e048878e351aa7555453e3347c59fb58`

Модель, Transition V2, exact-next, source routing, sizing, TP, fees, owners,
positions, PnL и activation boundaries не изменялись. Live/orders/risk/Telegram
остались выключены.
