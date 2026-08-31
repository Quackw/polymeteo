# Model Context и runtime — повторная проверка 2026-08-31

Проверено 2026-08-30 21:18–21:29 UTC (31 августа по Киеву).
Работа read-only на обоих серверах. Код, конфигурации, расписания, модель, Transition V2, позиции и PnL не изменялись. Создан только локальный отчёт.

## Итог

**PARTIAL / NEEDS_COVERAGE (AMBER).** Последние ремонты Peak Timing продолжают работать. «12 missing» — шесть станций × две даты, отсутствующих в замороженной исторической выборке, а не двенадцать потерянных сделок. Это действующее ограничение, не исключительно старый хвост.

Дополнительно обнаружено подтверждённое расхождение retry → shadow/card: успешная повторная atomic-попытка KSFO не вытесняет первый отказ в наблюдательной цепочке. Отдельный минимальный ремонт требует сохранения первоначального отказа, явной lineage повторов и защиты от повторного экономического действия. В этом аудите он не внедрялся.

## Runtime

- Git: codex/missed-ledger-projection-v1, dc81f0028f17c7737f55aba626305bb42ce9da3b.
- Server68: /opt/weather-hunt/releases/20260830T1930Z_peak_cache_file_identity_v1.
- Server174: /opt/polymeteo_releases/20260830T0806Z_fast_source_monotonic_v1.
- Server68 identity 518/518 PROVEN; topology 126/126 PROVEN; shared writers 0.
- Failed units: 0 на обоих; Server174 executor active, NRestarts=0.
- PAPER_EVIDENCE_HEALTH: NEEDS_EVIDENCE, без BROKEN. Это не подтверждение прибыли.
- Естественный Peak Timing 21:17:53–21:18:19 UTC: 26 сек, 2.607357 CPU-сек.
- Server68 load 3.44/5.73/6.09; RAM 874/3915 MiB, available 3041 MiB; swap 230 MiB; диск 82%, 15 GiB свободно.
- Server174 load 0.60/0.51/0.54; RAM 771/3915 MiB, available 3144 MiB; swap 78 MiB; диск 80%, 16 GiB свободно.

## 12 строк

Каждой не хватает historical_plateau_context.rate, historical_reheat_context.rate, historical_reversal_context.rate в замороженном наборе. Профиль sealed 2026-08-21T10:09:42Z: 45 станций, 503 дневных профиля.

Актуальная стабилизация: POLYMETEO_STABILIZATION_FREEZE_V1_20260827T190000Z, не устаревшая 12:00 из прежнего документа.

| Station | Market date | Requests / cards | Boundary | Classification |
|---|---|---:|---|---|
| HKO | 2026-08-30 | 1 / 1 | POST_BOUNDARY | EXPECTED_MISSING |
| HKO | 2026-08-31 | 0 / 0 | POST_BOUNDARY | EXPECTED_MISSING |
| LTFM | 2026-08-30 | 4 / 4 | POST_BOUNDARY | EXPECTED_MISSING |
| LTFM | 2026-08-31 | 0 / 0 | POST_BOUNDARY | EXPECTED_MISSING |
| ZSJN | 2026-08-30 | 20 / 20 | POST_BOUNDARY | EXPECTED_MISSING |
| ZSJN | 2026-08-31 | 0 / 0 | POST_BOUNDARY | EXPECTED_MISSING |
| UUWW | 2026-08-30 | 9 / 9 | POST_BOUNDARY | EXPECTED_MISSING |
| UUWW | 2026-08-31 | 0 / 0 | POST_BOUNDARY | EXPECTED_MISSING |
| MPMG | 2026-08-30 | 0 / 0 | POST_BOUNDARY | EXPECTED_MISSING |
| MPMG | 2026-08-31 | 0 / 0 | POST_BOUNDARY | EXPECTED_MISSING |
| ZHCC | 2026-08-30 | 0 / 0 | POST_BOUNDARY | EXPECTED_MISSING |
| ZHCC | 2026-08-31 | 0 / 0 | POST_BOUNDARY | EXPECTED_MISSING |

Соответствие: HKO — Гонконг; LTFM — Стамбул; ZSJN — Цзинань; UUWW — Москва; MPMG — Панама/Альбрук; ZHCC — Чжэнчжоу.

Все 12 source identities доказаны, routes SUPPORTED. Таблица относится к историческому контексту FULL_CONTROL/SIMPLIFIED shadow, а не ко всем стратегиям города. Среди этих market-date строк 34 requests и 34 cards; многие остановлены ещё до расчёта контекста.

Классификация именно 12 market rows: EXPECTED_MISSING=12, PRE_BOUNDARY=0, RECOVERABLE_EVIDENCE=0, TRUE_COVERAGE_GAP=0. Это не означает отсутствие других дефектов в проекте.

## Новые естественные события

Отбор по source_first_seen из request, а не по позднему времени расчёта; уникальность по source_request_id.

| Граница UTC | Всего доступных уникальных requests со shadow receipt | Контекст PROVEN | NO_PRIOR_CAUSAL_DAYS | Остановлены до проверки истории |
|---|---:|---:|---:|---:|
| 2026-08-27 19:00 | 685 | 395 | 29 | 261 |
| 2026-08-30 09:36:45 direct intake | 140 | 113 | 0 | 27 |
| 2026-08-30 19:24:58.443104 последний ремонт | 12 | 10 | 0 | 2 |

После direct-intake: 113/113 среди достигших этапа истории, не 140/140. После ремонта: 10/10, не 12/12. Новейшая выборка не доказывает покрытие шести отсутствующих станций.
После стабилизации missing встречался в UUWW=20, MPMG=3, HKO=2, LTFM=4. Ни одна такая запись не выдала строгий probability output. Среди станций, имеющихся в frozen profiles, NO_PRIOR_CAUSAL_DAYS не найдено.
25 записей decision-clock когорты после стабилизации не имеют доказанного source clock; в natural cohort их не включали.

## Latency и пределы метрик

Среди последних 12 карточек 10 содержат доказанный source_first_seen→book: p50 21.64 сек, p95 107.93 сек, max 116.25 сек; 0 >300 сек. p95 — линейная интерполяция. Две карточки без book не считаются успехом SLA.

Fleet latest на 21:15 UTC: 102 market events, 102 source identities, 102 supported routes; unsupported/observation-only/broken=0; model context 90/102; reported bridge/canary gaps=0; 113 measured cards после direct-intake, 0 SLA breaches. Нулевой reported gap НЕ исключает пропуска успешной повторной попытки ниже.

### KSFO: успешный повтор не отражён в shadow/card

Request 471cea29c2fb7a60080a5f19da7637cfcf4d2755e01c064da833da21ac8775c6.

- Source first seen: 20:23:36 UTC.
- Request: 20:23:53.088896.
- Первая попытка: exact_station_date_event_missing_or_duplicate, NO_EVIDENCE; создан REJECTED shadow receipt и PARTIAL card в 20:23:59.
- Вторая попытка того же request: PROVEN; exact book 20:24:21.136713, то есть 45.136713 сек от first seen.
- Generation успешной попытки: 325d167e-3917-45a7-b232-a0074be8ed2f.
- В проверенном shadow journal и cards остался только первый отказ.

Причина в work/run_transition_shadow_observer_v1.py:118–135: любой уже записанный source_request_id исключает bundle из дальнейшего рассмотрения независимо от результата первой попытки и поколения retry. Canary зависит от новых shadow receipts и пропускает уже известный shadow_observation_id.

Локальный и runtime SHA совпали:
- shadow observer: 5211779a5a6128ec9d5cb0196083bdf4260a6d73d66eeae232cc8019df83c447
- canary observer: 418929019fadfd99959305251cfcf59032511741f6d68f186519540eef13922b

Доказан дефект отражения попыток в shadow/card; потеря основного paper-entry или прибыли этим НЕ доказана.

### MMMX: отдельный явный отказ

Request ea992d5a4f95f71fb1078c2de20e9939f83d7aaa4a8f1374f58fbfddc4c59868.
26→27°C, source first seen 21:00:23; atomic reason atomic_target_exact_bucket_identity_mismatch. Точная причина несоответствия контракту ещё не доказана; нельзя автоматически считать это ошибкой или разрешать entry.

## Нагрузка

20-секундная выборка до 21:25:59 UTC: temperature-ladder 13.32 CPU-сек (66.4% одного ядра), 174.3 MiB RSS; owner-blocked shadow 1.79 CPU-сек; source authority audit 1.00; ladder health 0.99.
Выборка учитывает только процессы, живые на обоих концах интервала. Это не полный профиль нагрузки и не доказательство причинной задержки конкретной карточки. Автоматический перенос/изменение расписаний не обоснован.

## Ограничение fleet-таблицы

work/build_transition_source_fleet_health_v1.py задаёт reached/atomic/request/card как AWAITING без полноценного соединения с журналами жизненного цикла. Такие поля — preflight, а не доказательство отсутствия реально созданной карточки.

## Следующий узкий ремонт

1. Проверить downstream-потребителей и identity receipt; исправить учёт retry в shadow/card только для новых доказанных попыток: первая запись остаётся, успешная retry получает отдельную lineage, повторная доставка идемпотентна. Ни backfill исторического PnL, ни повторный entry не разрешены.
2. Отдельно локализовать MMMX exact-bucket mismatch, не менять выбор корзины и не подменять exact пороговым рынком.
3. Историю шести станций не дописывать в frozen model. Её расширение требует отдельного решения и новой версии с prospective boundary.

## Источники

Server68 /opt/weather-hunt/new-chat/:
- config/transition_trading_v2_frozen_history_profiles_v1.json
- config/polymeteo_stabilization_freeze_v1.json
- outputs/transition_source_fleet_health_v1/latest.json
- outputs/station_max_jump_atomic_v1/requests.jsonl
- outputs/station_max_jump_atomic_v1/results.jsonl
- outputs/station_max_jump_atomic_v1/captures/<request_id>/evidence_bundle.json.gz
- outputs/transition_v2_shadow_observer_v1/journal.jsonl
- outputs/transition_v2_canary1_observer_v1/cards.jsonl

Зафиксированные префиксы журналов на 2026-08-30T21:22:31.596282+00:00:
- station_max_jump_atomic_v1/requests.jsonl: 17793353 bytes, 7795 rows, SHA256 36131ce3cd3703e86a2169c5f3cf81a33e8009244a176ef56d08e15129ccc593, parse errors 0
- transition_v2_shadow_observer_v1/journal.jsonl: 13530355 bytes, 3925 rows, SHA256 7567d88cde55e1c73897db3e7c37fa85d95f485bd6afbf3bbbc5e38213e1ffe1, parse errors 0
- transition_v2_canary1_observer_v1/cards.jsonl: 11285602 bytes, 2088 rows, SHA256 4f1871bd4676e38076063c6bfecdc8d6082e49da3f2e1454da08b70b7b0dba2e, parse errors 0

Журналы продолжают расти; SHA относится к прочитанному префиксу, не к будущему целому файлу. Проверка не является транзакционным снимком всех writers.
