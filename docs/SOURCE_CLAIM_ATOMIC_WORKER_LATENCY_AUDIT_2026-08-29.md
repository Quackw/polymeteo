# Source → claim → atomic worker latency audit

Дата: 2026-08-29  
Режим: read-only  
Вердикт: **PARTIAL MEASUREMENT / PROVEN BOTTLENECKS / NO RUNTIME CHANGE**

## Главный вывод

`source_first_seen → exact book` занимал `89.732–188.555 s` не из-за CLOB и
не из-за модели. Доказаны два независимых bottleneck:

1. два минутных контура `publish Server174` и `pull Server68` работают в
   неудачной фазе. Успешная публикация ждала `15–63 s`, затем доставка
   опубликованной generation на Server68 ещё `61–73 s`;
2. обновление общего quote cache во время pull запускает atomic service **до**
   того, как source trigger/bridge запишет новый request. Request появляется
   примерно на четыре секунды позже уже запущенного worker. Изменение path во
   время активного oneshot не даёт гарантированного немедленного второго
   запуска: четыре из пяти requests ждали ещё `36.816–69.683 s`.

Exact HTTP занял только `0.198–1.216 s`. Ускорять модель или ослаблять
доказательность не требуется.

## Контекст и владельцы

- Server174 runtime:
  `/opt/polymeteo_releases/20260828T125300Z_exact_reached_source_receipt_v1`;
- Server68 runtime:
  `/opt/weather-hunt/releases/20260829T075000Z_exact_causal_metar_clock_boundary_v1`;
- runtime orientation обоих серверов: `ok=true`;
- source high-water пишет существующий executor Server174;
- Server68 остаётся единственным владельцем claims, requests, books, cards и
  paper/economy;
- shared writer не добавлялся.

SHA256 runtime-файлов совпали с текущим Git для `polymeteo_unified.py`,
`publish_executor_state.py`, `pull_executor_state.py`, source trigger, bridge
и atomic worker.

## Пять естественных событий

`publication` — первая **доказанно доставленная** immutable executor generation,
содержащая high-water. Код сохраняет high-water в `day_state.json` до
медленного forecast/market enrichment, но после присвоения `source_first_seen`
ещё может выполнить WU-current fetch. Точный
`day_max_source_persisted_at_utc` не перенесён в current causal bundle, а старая
generation уже вышла из retention. Поэтому отдельный clock
`first_seen → local day_state write` для этих пяти событий имеет статус
`NO_EVIDENCE`; таблица не подменяет его предположением и измеряет
`first_seen → first successfully delivered publication`.
Для EDDM generation `07:54:31` была опубликована, но её pull завершился ошибкой
SCP; таблица поэтому использует следующую успешно доставленную generation
`07:55:31`.

| station | reached | first seen | successful publication | arrival 68 | claim | request | worker receive | HTTP start | book receive | source→book |
|---|---|---|---|---|---|---|---|---|---|---:|
| LLBG | 32→33 | 07:51:07 | 07:51:30 | 07:52:36 | 07:52:36.930 | 07:52:40.638 | 07:53:50.321 | 07:53:54.832 | 07:53:55.194 | 168.194 s |
| EDDM | 19→20 | 07:54:28 | 07:55:31 | 07:56:44 | 07:56:45.010 | 07:56:48.855 | 07:57:25.671 | 07:57:27.255 | 07:57:28.470 | 180.470 s |
| LTAC | 20→21 | 07:55:52 | 07:56:32 | 07:57:42 | 07:57:43.271 | 07:57:46.960 | 07:58:44.513 | 07:58:45.903 | 07:58:47.040 | 175.040 s |
| OEJN | 37→38 | 08:00:45 | 08:01:36 | 08:02:37 | 08:02:37.755 | 08:02:41.851 | 08:03:49.464 | 08:03:53.357 | 08:03:53.555 | 188.555 s |
| UUWW | 18→19 | 08:05:23 | 08:05:38 | 08:06:42 | 08:06:43.677 | 08:06:47.889 | 08:06:49.038 | 08:06:52.488 | 08:06:52.732 | 89.732 s |

Все clocks UTC, дата 2026-08-29. LLBG, EDDM, OEJN и UUWW имеют доказанную
exact-next identity. LTAC полезен для latency transport, но не является
доказательным exact-next market case: рынок имел `≤21`, а не exact `21`; entry
не был разрешён.

## Интервалы и статистика

Метод p95: линейная интерполяция по пяти наблюдениям.

| этап | min | p50 | p95 | max | причина |
|---|---:|---:|---:|---:|---|
| source first seen → successful publication | 15.000 | 40.000 | 60.600 | 63.000 | минутный publish; EDDM включает потерянную generation |
| publication → Server68 arrival | 61.000 | 66.000 | 72.400 | 73.000 | фаза pull + копирование 11 файлов |
| arrival → claim | 0.755 | 1.010 | 1.596 | 1.677 | быстрый OnSuccess trigger |
| claim → request | 3.688 | 3.845 | 4.189 | 4.212 | существующий bridge и запись immutable request |
| request → atomic worker receive | 1.149 | 57.553 | 69.269 | 69.683 | race/coalescing активного path-triggered oneshot |
| worker receive → exact HTTP start | 1.390 | 3.450 | 4.388 | 4.511 | resolve/enrichment и порядок 22 token rows |
| exact HTTP → book | 0.198 | 0.362 | 1.200 | 1.216 | реальный CLOB GET |
| source first seen → book | 89.732 | 175.040 | 186.938 | 188.555 | сумма двух основных ожиданий |

## Доказательство причин

### 1. Periodic publish/pull — основной внешний bottleneck

Оба таймера имеют `OnUnitActiveSec=1min`, `AccuracySec=10s`. Фактические
generation Server174 появлялись около `:30–:39`, а следующий pull Server68
получал их примерно через `61–73 s`. Pull предыдущего цикла начинался до новой
publication и поэтому забирал старую generation.

`pull_executor_state.py` переносит не один source receipt, а 11 файлов, включая
два quote cache примерно по 2.28 MB каждый, forecast history и topology. Сервис
имеет `Nice=15` и `CPUQuota=20%`; один успешный цикл потреблял `2.54–3.01 CPU-s`
и заканчивался примерно через 15–18 wall-seconds после запуска.

EDDM дополнительно попал в доказанный SCP failure для generation `07:54:31`.
Следующий успешный pull доставил generation `07:55:31`. Это показывает, почему
полный state sync нельзя считать low-latency event transport.

### 2. Race request/path — основной локальный bottleneck

Последовательность сейчас такая:

1. pull атомарно заменяет quote cache;
2. `weather-station-max-jump-atomic-v1.path` немедленно запускает worker;
3. только после успешного pull запускается source trigger;
4. source trigger синхронно запускает bridge;
5. bridge пишет request примерно через четыре секунды.

Примеры:

- LLBG: worker `07:52:36–07:53:03`, request `07:52:40.638`; offset в выводе
  worker не изменился. Новый worker получил request только `07:53:50`;
- LTAC: worker `07:57:42–07:57:50`, request `07:57:46.960`; получение
  `07:58:44`;
- OEJN: worker `08:02:37–08:02:44`, request `08:02:41.851`; получение
  `08:03:49`;
- UUWW оказался удачной фазой: первый worker закончился `08:06:47`, request
  записался `08:06:47.889`, и второй запуск начался сразу; задержка `1.149 s`.

Совпадение задержек с ближайшим последующим PathChanged и неизменный journal
offset в преждевременном запуске доказывают race/serialization, а не медленный
CLOB.

### 3. CPU — усилитель, но не первопричина

В 08:00 Server68 имел run queue `8`, load average `13.26`, CPU:
`32.22% user + 41.03% nice + 19.83% system + 2.29% iowait + 1.68% steal`,
idle только `2.94%`. RAM не была узким местом: доступно около 2.32 GB.

Server174 в том же окне имел run queue `1`, load `0.42–0.51`, idle
`69.94–72.09%`. Высокая нагрузка Server68 и низкий приоритет pull увеличивают
wall time копирования, но не объясняют дискретное ожидание `36–70 s` после уже
созданного request. Его объясняет path/service race.

### 4. Полный ladder и CLOB

Worker перед target HTTP обогащает station context и идёт по набору из 22
YES/NO token rows. Это добавило лишь `1.390–4.511 s` до exact HTTP. Exact CLOB
ответил за `0.198–1.216 s`. Полный ladder создаёт лишнюю нагрузку и даёт
небольшой резерв ускорения, но не является источником 80–180 секунд.

## Оценка безопасных вариантов

| вариант | verdict | потенциально снимает | условия безопасности |
|---|---|---:|---|
| immutable event-driven source receipt 174→68 | **SAFE** | около `40 + 67 = 107 s` p50; до ~136 s в случае потерянного полного sync | 174 пишет immutable receipt с source identity/hash; 68 валидирует и остаётся единственным writer claims/requests; periodic sync остаётся fallback/control |
| immediate Server68 trigger после валидного receipt | **SAFE** | `~1 s` arrival→claim и, при правильной сериализации, до `58 s` p50 request→worker | использовать существующие bridge/atomic owners; request должен быть durable до постановки worker; bounded drain/recheck journal перед выходом |
| exact-next priority в том же worker | **PARTIAL** | ориентировочно `1–4 s`, плюс меньше CPU/network до snapshot | fail-closed exact bucket semantics; тот же generation/token; остальные обязательные роли достраиваются без изменения card/model result |
| уменьшение глобального timer interval | **UNSAFE** | теоретически до 30–60 s | сейчас каждый pull копирует 11 файлов, Server68 почти без idle и уже есть overlap/failure; повышает нагрузку и не устраняет race |
| отдельный atomic worker | **UNSAFE** | не доказано | создаёт риск второго writer/lock contention и не нужен для устранения установленной причины |

`SAFE` означает безопасный архитектурный вариант при перечисленных инвариантах,
а не разрешение немедленно устанавливать без тестов и canary.

## Рекомендуемый порядок ремонта

1. **Сначала убрать локальный race без нового worker.** Существующий canonical
   atomic worker должен bounded-drain/recheck request journal до стабильного
   offset либо получать явную очередь после durable request. Quote-cache retry
   остаётся fallback, но не должен поглощать новый request во время активного
   oneshot. Это минимальный ремонт с наибольшим быстрым эффектом: p50 около
   `57.6 s`.
2. **Добавить маленький immutable source receipt.** В той же точке, где
   executor уже сохраняет новый high-water, Server174 фиксирует
   `station/local_date/previous/new/source_event_id/source_first_seen/
   persisted_at/source payload hash/generation`. Server68 принимает только
   проверенный receipt и запускает существующий owner. Полный минутный sync
   остаётся сверкой и восстановлением, а не low-latency transport.
3. **После этого exact-next-first внутри того же writer.** Сначала фиксировать
   exact target book, затем достраивать остальной ladder/card. Никакой entry не
   разрешать до прежних обязательных проверок.
4. Тесты → shadow canary → несколько новых естественных событий. Требовать
   `delivery gaps=0`, exact identity, один writer, неизменный paper/PnL и
   фактический `source→book ≤300 s`; затем измерять новую p50/p95/max.

Ожидаемый, но ещё не доказанный естественным canary результат после шагов 1–2:
source→book порядка секунд/десятков секунд вместо p50 `175 s`. До canary это
только инженерная оценка, не `PROVEN`.

## Ограничения измерения

- Clock фактической локальной записи high-water существует в `day_state.json`
  как `day_max_source_persisted_at_utc`, но не переносится в causal bundle.
  Поэтому аудит не может разложить `first_seen → successful publication` на
  точные `first_seen → write` и `write → publish` для уже удалённых
  generations. Для следующего измерения clock надо только пронести в evidence;
  менять reached/model для этого не требуется.
- В текущем evidence event resolution и token resolution записываются одним
  combined clock после capture; их отдельные интервалы независимо измерить
  нельзя. Token identity и реальный HTTP clock доказаны строкой immutable book.
- Старые published generations удерживаются только в количестве 10. Для EDDM
  содержимое первой, не доставленной generation уже недоступно; failure и
  следующая успешная generation доказаны journal.
- Выборка — пять независимых естественных station-events. Этого достаточно для
  локализации детерминированных timer/race причин, но не для точной долгосрочной
  оценки хвостов p95.

## Safety и текущее здоровье

- Runtime, units, timers, credentials и файлы состояния не менялись.
- Сервисы не перезапускались.
- Live/orders/risk/Telegram не включались и не изменялись.
- Модель, Transition V2, reached, exact-next, sizing, TP, owners, positions и
  PnL не менялись.
- Server174 executor active, `NRestarts=0`.
- На момент финальной проверки есть pre-existing failed units:
  `weather-hunt-healthcheck.service`,
  `weather-missed-opportunity-shadow.service` на Server68 и
  `polymeteo-deadman-174.service` на Server174. Аудит их не ремонтировал и не
  маскировал.

## Evidence paths

- Server174 source persistence:
  `/opt/polymeteo_releases/current/polymeteo_unified.py`;
- Server174 publish:
  `/opt/polymeteo_releases/current/deploy/bin/publish_executor_state.py`,
  `polymeteo-executor-state-publish.{timer,service}`;
- Server68 pull:
  `/opt/weather-hunt/new-chat/deploy/bin/pull_executor_state.py`,
  `weather-executor-state-pull.{timer,service}`;
- source trigger/bridge:
  `weather-source-first-seen-reached-trigger-v1.service`,
  `/opt/weather-hunt/new-chat/work/bridge_station_max_jump_source_v1.py`;
- atomic owner:
  `weather-station-max-jump-atomic-v1.{path,service}`,
  `/opt/weather-hunt/new-chat/work/capture_station_max_jump_atomic_v1.py`;
- immutable event bundles:
  `/opt/weather-hunt/state/server68/outputs/transition_v2_natural_canary_v1/evidence/`;
- primary journal evidence: systemd journals перечисленных units, окно
  `2026-08-29 07:49–08:07 UTC`;
- связанный exact-book аудит:
  `docs/EXACT_BOOK_LATENCY_SAFE_ACCELERATION_AUDIT_2026-08-29.md`.
