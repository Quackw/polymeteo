# Полный археологический аудит legacy B-series Polymeteo

Дата аудита: 2026-08-28  
Режим: строго read-only  
Git baseline: `e7eec1e57e80c5485c470a159df78d7c629bc26c`
(`codex/time-to-peak-layer`)  
Server68: `68.183.9.4:/opt/weather-hunt/new-chat`  
Server174: `174.138.0.113:/opt/polymeteo_executor`

## Короткий вывод

Историческая B-series действительно существовала как программа улучшений
`B00`–`B13`. Но активными самостоятельными runtime-контурами на 2026-08-28
являются не все эти номера:

- на Server68 живёт почасовая смешанная цепочка
  `B11 -> official revision -> B06 -> WU-lag -> ledger -> B10 -> B12 -> B13`;
- B04b и B05 уже отключены и являются замороженными research-артефактами;
- B10 читается только B13, а B13 не имеет машинного потребителя: это доказанная
  активная цепочка `legacy -> legacy -> no consumer`;
- B11 нельзя удалять вместе с B06: кроме B06 его данные читает settlement
  alignment, от которого зависят современные coverage/readiness-контуры;
- на Server174 ни один B-контур не запускается; туда лишь попало около 100 KiB
  server68-oriented кода и deploy-артефактов;
- текущий Git HEAD не замыкает собственный `b06_route`: четыре вызываемых файла
  отсутствуют в HEAD, хотя активные runtime-копии на Server68 соответствуют
  историческому commit `041d1fa69bbc70158d080e829d321d3ce8a98d0a`.

Итоговая классификация: старые отчётные/replay-контуры преимущественно
`ARCHIVE`; актуальные source/range/causality-инварианты `KEEP`; B11 — `REPLACE`
только после доказанной миграции consumers; B06 — решение отдельного глубокого
подаудита, не переопределённое этим документом.

## Границы и метод

Аудит охватил:

- текущий Git HEAD, все локально доступные refs и Git history;
- исторический Server68 snapshot `027956431399b053df894fb55bfad05f80e38a53`;
- current runtime обоих серверов;
- systemd units/timers, cron, runners, manifests, процессы и journal;
- producers, inputs, outputs и фактические машинные consumers;
- runtime SHA-256, соответствие Git commits, freshness и естественные циклы;
- CPU/RAM/swap/I/O только по наблюдаемым естественным запускам, без benchmark.

Markdown, handoff и ручной просмотр не считались машинным consumer. Простое
совпадение `Bxx` в SHA, base64 или имени спутникового канала также не считалось
контуром. `B03` в имени Himawari `*_b03_*.jpg` — ложное совпадение; `B07` в
тексте B10 без producer/unit/output — не runtime-контур.

Глубокий аудит B06 не повторялся. Здесь B06 описан только как узел графа,
runtime-owner, источник/потребитель и нагрузка. Его окончательный verdict должен
быть взят из отдельного B06-аудита.

Ориентация перед remote-проверками подтверждена скриптом
`scripts/verify_runtime_orientation.py --target ...`: Server68 имеет роль
`weather_hunt_runtime`, Server174 — `polymeteo_executor`.

## Сводный реестр B00–B13

| ID | Историческая функция | Current producer / runtime | Реальные consumers | Verdict |
|---|---|---|---|---|
| B00 | Causal PnL time guard | Инвариант интегрирован в current arbiter/accounting; отдельного B00 job нет | Текущий accounting | **KEEP** инвариант; старые bulk-replay артефакты архивны |
| B01 | Fact-reached-bucket recovery replay | Producer отсутствует; старый replay только в history | Нет машинного consumer | **UNKNOWN**: replay архивен, но эквивалентность новой physical-floor логике не доказана |
| B02 | Open-ended range semantics | Семантика встроена в current capture/outcome/causal layers | Текущие interval-aware consumers | **KEEP** инвариант / **REPLACE** старый standalone shadow |
| B03 | Явные роли forecast/trajectory/settlement sources | `core/market_source_passports.py`, `core/weather_market_source_contract.py`, source registry | Много современных source-contract consumers | **KEEP** |
| B03b | Official maximum revision journal | На 68 активен внутри B06 route; в HEAD отсутствует | Consumer его state/summary/journal не найден | **ARCHIVE candidate**, окончательно вместе с B06 repair |
| B03c | Moscow exact NOAA/WRH observer | Не B-owned runtime; часть source layer | Source diagnostics | **KEEP/REPLACE вне B-cleanup** |
| B04 | Adjacent-pair hypothesis / label | Самостоятельного unit нет; label формируется current unified arbiter | B10 читает историческую проекцию; active scorecard живёт отдельно | **KEEP** current producer; старую B04 projection **ARCHIVE/UNKNOWN** до отделения артефактов |
| B04b | Prospective adjacent-pair replay | Timer disabled; script отсутствует runtime/HEAD | Нет | **ARCHIVE** |
| B05 | Narrow B05/B06 contradiction cohort | Timer disabled; runtime config отсутствует; outputs frozen | Нет | **ARCHIVE** |
| B06 | Source-lag/WU-lag family | Активный hourly chain на 68; отсутствует на 174; core-файлы частично history-only | Ledger, B10, B05 historical, scorecards | **UNKNOWN / defer to deep B06 audit** |
| B07 | Exit-proof scorecard | Producer отсутствует | Нет; invariant теперь у современных exit/accounting owners | **REPLACE** old aggregate report; затем **ARCHIVE** leaf |
| B08 | Alert-dedup shadow evaluator | Producer отсутствует | Нет | **ARCHIVE** evaluator; не путать с действующим Telegram dedup |
| B09 | Telegram coverage audit | Producer отсутствует | Нет; есть современные readiness/gate owners | **REPLACE/ARCHIVE** старый leaf |
| B10 | Shadow signal router | Hourly на 68 внутри B06 route; producer отсутствует в HEAD | Только B13 | **ARCHIVE** после B06 hidden-consumer proof |
| B11 | Provisional official floor | Hourly на 68; current code/config/tests присутствуют | B06 и settlement alignment -> coverage/overnight/launch/readiness | **REPLACE**, не blind archive |
| B12 | Active market coverage reconciliation | Активен и используется | `audit_three_weather_layers.py` и B13 | **KEEP** |
| B13 | System end-to-end contract | Hourly на 68; builder присутствует в HEAD | Нет машинного consumer | **ARCHIVE/REPLACE** после отделения от modern health owner |

`UNKNOWN` означает не «оставить навсегда», а отсутствие доказанной безопасной
границы замены. Для B01/B04 это прежде всего семантическая эквивалентность; для
B06 — намеренная передача решения глубокому подаудиту.

## Фактический producer -> inputs -> outputs -> consumers

### B04 и B04b

Current B04-label не имеет отдельного unit. Его source:

```text
weather-strategy-arbiter.timer (:08,:23,:38,:53)
 -> build_weather_strategy_arbiter.py
 -> weather_strategy_arbiter_YYYY-MM-DD.json
 -> current adjacent-pair scorecard и legacy B10 projection
```

Producer свежий и не является legacy B-only job: `KEEP`. Но B10 сообщает 78
ready cases и `+$223.35`, тогда как active adjacent-pair scorecard сообщает 84
closed cases и `-$318.65`. Это не косметическое расхождение, а сильный признак
устаревшего accounting projection в B10.

B04b:

```text
weather-b04b-prospective.timer (disabled/inactive)
 -> weather-b04b-prospective.service
 -> work/run_b04b_prospective_cycle.py (missing)
 -> b04b_prospective_scorecard.json / B04B_PROSPECTIVE_SCORECARD.md
 -> no machine consumer
```

Последняя запись outputs: 2026-08-05. Результат заморожен в docs: 29/29 cases,
13 wins / 16 losses, conservative pair PnL `-$15.32`. Runtime unit stubs
указывают на отсутствующий script. Это уже завершённый research-контур.

### B05

```text
polymeteo-b05-narrow-shadow.timer (disabled/inactive)
 -> run_b05_narrow_daily.py
 -> B05/B06 replay + prospective scorecard
inputs: 3 daily ladder JSONL + B06 review queue + frozen config
outputs: daily replay + prospective cases + scorecard
 -> no machine consumer
```

Outputs не обновлялись после 2026-08-17; frozen cohort: 338/338 resolved,
25 dates / 45 cities, `$51.289970` (`$50.253756` без лучшего case). Runtime
config отсутствует, то есть job не воспроизводим в установленном виде. Git-only
анализ мог оставить B05 как prospective research, но свежий runtime-сигнал
разрешает неопределённость в пользу `ARCHIVE` с сохранением evidence.

### B06 boundary

```text
weather-b06-source-lag-shadow.timer (enabled, hourly :17)
 -> run_serialized_weather_analysis.py --task b06_route
 -> B11
 -> official_max_revision_journal
 -> B06 source_lag_recovery
 -> WU-only lag
 -> WU-fast lag
 -> strategy ledger
 -> B10
 -> B12
 -> B13
```

Наблюдаемые B06 outputs включают daily recovery/review queues, WU lag shadow,
scorecards, relevant-books caches и ledger. Relevant-books caches занимают
около 184 MiB, прочие B06 queue/recovery/scorecard — около 1.8 MiB;
official-revision adjunct — около 14 MiB. Общий ladder journal (~6 GiB) является
shared input многих не-B процессов и не должен учитываться как B-owned storage
или удаляться при B-cleanup.

Этот документ не принимает решение о B06 и не заменяет его детальный аудит.

### B10 -> B13

```text
current arbiter rows + B06 recovery rows
 -> build_b10_shadow_signal_router.py
 -> B10_SHADOW_SIGNAL_ROUTER.{json,md}
 -> build_system_end_to_end_contract.py (B13)
 -> SYSTEM_END_TO_END_CONTRACT.{json,md}
 -> no machine consumer
```

B10 не имеет отдельного расписания, но выполняется каждый час как шаг B06
route. Код явно держит `telegram_sent=0`, `order_sent=0`, `live_changed=false`.
Единственный найденный consumer — B13 в следующем шаге той же цепочки. У B13
нет downstream machine consumer. Вместе они занимают около 192 KiB и обычно
около 2 секунд цикла: выгода от архивации — корректность и упрощение, а не
существенная экономия CPU.

B12 не следует удалять вместе с B13: `audit_three_weather_layers.py` является
его независимым современным consumer.

### B11

```text
WU historical payload + versioned B11 config
 + temperature_ladder_books/latest.json + persistent B11 state
 -> b11_provisional_official_floor_DATE.json + state
 -> (1) B06 recovery
 -> (2) settlement_source_alignment_audit
       -> live preprint / coverage / overnight audit / launch pack / readiness
```

B11 deliberately читает atomic `latest.json`, а не многогигабайтный append
journal. Код и config совпадают с current HEAD. В отличие от B10/B13, B11 не
является no-consumer leaf. Концептуально он дублирует современный
`settlement_source_identity_runtime_v1`, source-authority audit и official
closeouts, но сначала нужна equivalence-проверка и миграция settlement consumer.

## Git/history и runtime drift

### Current HEAD не является замкнутым runtime manifest

`deploy/bin/run_serialized_weather_analysis.py` в current HEAD вызывает:

| Шаг | Файл в HEAD | Server68 runtime |
|---|---:|---:|
| B11 provisional floor | есть | есть, SHA совпадает HEAD |
| official max revision | **нет** | есть, совпадает `041d1fa...` |
| B06 recovery | **нет** | есть, совпадает `041d1fa...` |
| WU-only lag | есть | есть |
| WU-fast lag | **нет** | есть, совпадает `041d1fa...` |
| strategy ledger | есть | есть |
| B10 router | **нет** | есть, совпадает `041d1fa...` |
| B12 coverage | есть | есть |
| B13 contract | есть | есть |

При идентичном HEAD runtime падал бы на втором шаге. Успешные natural cycles на
Server68 доказывают, что active runtime опирается на history/runtime-only code.

Ключевые SHA-256:

| Файл | SHA-256 / происхождение |
|---|---|
| serialized runner | `73574eff28ceb986a17a70dcce6054236d02e7626cf99d0115d4d3909a2fb119` — HEAD/runtime match |
| B11 producer | `ac41eb84db6df9fc2d21a4e935ecaf27c6ce48a39d085b7a533f899778cf2cbe` — HEAD/runtime match |
| official revision | `6633dcce9fc4355a86f021776cdf0786a3c7d4b8a12a1154c217fd64ecdc85c2` — runtime/history only |
| B06 recovery | `e046f3cae5f1cd9fb95c2871d57b5c354d84f8384155988669ae5c7f46bb90e8` — runtime/history only |
| WU-fast lag | `87255ba0bb3807988642b65e80f28d4425567afb6fdd828b3690c71f60b89dbe` — runtime/history only |
| B10 router | `744c78f7638134295c62c169bfc71263dc7dc1ec1dc14c20eeb5ad6ff10fde3d` — runtime/history only |
| B13 builder | `53524f76aefa451cfbbcd534e605ff092a4fd3e8da2f990d9c6ce8df6921f7cf` — HEAD |
| tracked B06 timer | `728f48da580239224b3795f7fc49a9e0e75eb773aff3c664c5f8516816964865` — HEAD/runtime match |

Installed B06 `.service` не найден ни в current HEAD, ни в доступной Git
history: это runtime-only launcher. B04b/B05 installed units также runtime-only.

### Server174 branch/release drift

Active release Server174: `20260827T1347Z`, commit
`85bb2b0b1bf4538915a94bc1787e02e292ede07b`, branch
`codex/missed-ledger-projection-v1`; этот commit не является ancestor
аудированного local HEAD. Все присутствующие сравнивавшиеся B-файлы байт-в-байт
совпадают с local worktree, но сам payload role-нечистый:

- содержит server68 runner с hardcoded `/opt/weather-hunt/new-chat`;
- содержит B05/B11/B13 code и B06 timer, которые не запускаются на 174;
- тот же runner неполон: B06/B10/official-revision producers отсутствуют;
- B11 и B13 не входят ни в runtime identity, ни в canonical-entrypoint manifest.

Это deployment duplication без duplicate execution.

## Runtime Server68 и нагрузка естественных циклов

Свежие циклы B06 route на 2026-08-27/28:

- лёгкие: примерно 59–124 s wall;
- тяжёлые: 594 s, 1,045 s и 1,100 s wall;
- CPU: примерно 10 s – 2m47s на цикл;
- memory peak: повторяющиеся 500 MiB (граница `MemoryMax=500M`);
- swap peak: 17.8–150.4 MiB;
- пример 08:17 UTC: 1,045 s wall, 2m47.530s CPU, 500 MiB RAM,
  121.1 MiB swap.

На момент проверки Server68 имел 3.8 GiB RAM, 571 MiB swap used и load average
17.45/18.93/16.60; более поздний sample показывал 1.0–1.1 GiB swap. Нагрузка
хоста не объясняется одной B-series: одновременно работают современные
observers. Но почасовой 500-MiB/swap-heavy B06 replay — доказанный additive
pressure source. Shared serialization lock предотвращает overlap только для
jobs, которые действительно используют этот runner.

Current unified arbiter (не legacy B job) в естественном цикле использовал
4.604 CPU seconds, 167.3 MiB peak, 0 swap; весь его трёхшаговый service занял
около 54 s wall. B11 обычно добавляет около 1–27 s. B10+B13 — около 2 s.

Для disabled B04b/B05 свежего accounting нет; исторические настройки B05:
`CPUQuota=80%`, `MemoryMax=512M`. B05 outputs занимают ~2.5 MiB, B04b ~140 KiB.

## Runtime Server174

На Server174 нет ни одного естественно работающего B-контура:

- нет installed B unit/timer;
- нет B cron;
- нет B process/open file;
- нет B output;
- нет B journal event за 30 дней.

Наблюдаемая атрибутируемая нагрузка: **0 CPU, 0 resident RAM, 0 I/O**. B-related
payload занимает около 100 KiB. Host имел 3.8 GiB RAM, 3.2 GiB available,
158.5 MiB swap used и 76% disk; эти показатели не приписываются B-series.

## Доказанные duplicate/legacy chains

1. `B04b -> frozen scorecard -> no consumer`: отключён, script отсутствует.
2. `B05 <- B06 review queue -> frozen B05 scorecard -> no consumer`: отключён,
   config отсутствует; legacy consumes legacy.
3. `current arbiter + B06 -> B10 -> B13 -> no consumer`: активная почасовая
   legacy reporting chain; B10 противоречит current adjacent-pair scorecard.
4. `B11 -> B06` — legacy-labelled path, но параллельный
   `B11 -> settlement alignment -> current readiness` является реальным и
   блокирует blind archive.
5. `official_max_revision_journal -> no found consumer`: растущий scan по 1,226
   retained provider-days, `decision_influence=false`; сильный ARCHIVE candidate
   внутри B06 repair.
6. Server174 пакует server68 B-code без запуска: cross-role payload duplication,
   не ресурсный duplicate runtime.

## Решения по слоям, а не только по номерам

Номер Bxx иногда обозначал одноразовую кампанию, а не вечного owner. Поэтому
безопасное действие должно разделять:

- **инвариант**: causality B00, range semantics B02, source roles B03 — KEEP;
- **современный producer**: unified arbiter/B04 label и B12 — KEEP;
- **старый evaluator/report**: B07/B08/B09/B10/B13 — REPLACE или ARCHIVE;
- **замороженный research cohort**: B04b/B05 — ARCHIVE с сохранением evidence;
- **source adapter с живыми consumers**: B11 — сначала REPLACE/migrate;
- **смешанный активный маршрут**: B06 — только по отдельному deep audit.

## Максимум три следующих ремонта по пользе/риску

1. **Закрыть canonical runtime code closure B06 route — очень высокая польза,
   низкий риск.** Read-only manifest должен зафиксировать launcher, installed
   unit и SHA каждого шага, затем выбрать один versioned owner commit. Добавить
   release check: runner невалиден, если хотя бы один вызываемый файл отсутствует.
   Это исправляет опаснейший drift, не меняя модель или runtime-поведение.

2. **После hidden-consumer sign-off глубокого B06-аудита убрать B10+B13 из
   hourly route и формально архивировать B04b/B05 — высокая польза, низкий риск.**
   Сохранить последние outputs, hashes и provenance. B10/B13 не имеют полезного
   downstream consumer и дают противоречивое B04 accounting; B04b/B05 уже
   отключены и невоспроизводимы как установлены.

3. **Мигрировать B11 consumers на canonical settlement/source identity — высокая
   польза, средний риск.** Сначала параллельная equivalence-проверка для B06 и
   settlement alignment, затем переключение consumers, и только после этого
   retirement B11. Одновременно сделать Server174 release allowlist role-aware,
   чтобы server68-only B payload больше не попадал на executor.

## Safety attestation

Аудит выполнялся только командами чтения (`git`, `systemctl show/status/cat`,
`journalctl`, `find`, `grep/rg`, `sed`, `stat`, `du`, `sha256sum`, `ps`,
`vmstat`, `iostat`). Ничего не отключалось, не удалялось, не переносилось и не
перезапускалось. Модель, Transition V2, paper/PnL, live, orders, risk и Telegram
не изменялись.
