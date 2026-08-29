# Server68 — аудит задержки critical path и фоновой нагрузки

Дата наблюдения: `2026-08-29`
Режим: `READ_ONLY`
Runtime: `/opt/weather-hunt/new-chat` → `/opt/weather-hunt/releases/20260829T1015Z_fast_receipt_race_closure_v1`
Git при подготовке отчёта: `885ddea0ca49`

## Короткий вердикт

`CPU CONTENTION PROVEN; ONE EXACT-BOOK DELAY DIRECTLY ATTRIBUTED TO AN ATOMIC WORKER TIMEOUT.`

Высокий load на Server68 реален: сервер имеет 2 vCPU, оба ядра практически постоянно заняты, средняя очередь выполнения заметно больше числа CPU, а фоновые nice-процессы потребляют почти половину процессорного времени. Диск в коротком canary не был насыщен, но активный swap и memory/IO pressure усиливают задержки.

После актуальной границы `EXACT_CAUSAL_METAR_CLOCK_V1_20260829T074800Z` причинный SLA по доказательным карточкам соблюдён: `17/17 <= 300 s`, delivery gaps — `0`. Но один случай LIMC показал прямой ущерб от нагрузки: уже созданный request ждал atomic worker `119.629 s`, потому что текущий atomic-run исчерпал `TimeoutStartSec=120s` и был убит; следующий запуск обработал request. Это добавило почти две минуты перед exact book.

Самое медленное устойчивое звено сейчас — не HTTP стакана, а путь `source_first_seen → request_created`. Сам exact event/token/book после старта worker обычно короткий.

## Границы и выборка

- Общая forward boundary Canary 1: `2026-08-28T04:20:00Z`.
- Актуальная граница измерения exact latency: `2026-08-29T07:48:00Z`.
- После общей boundary: `131` карточка с доказанным causal clock; `72` старых нарушения SLA относятся к периоду до актуального latency-ремонта.
- После актуальной latency boundary: `17` измеримых естественных карточек, `17` в SLA, `0` свыше 300 секунд.
- Для основных timestamp `source/request/book/decision/card` пропусков в этих 17 случаях нет.
- Детальный `source_claimed_at` присутствует только в `5/17`: это новый receipt-schema, поэтому статистика claim отдельно является частичной.
- Atomic result связывался с карточкой строго по `request_id + book_snapshot_sha256`; выбор «последнего result по request_id» запрещён, поскольку retry поколения могут дать ложную временную линию.

## Critical-path latency после актуальной boundary

Фактическая архитектурная последовательность такова: source/reached создаёт request; canonical atomic worker совместно разрешает exact event, exact token и exact book; Transition decision следует сразу после доказанного book. Поэтому искусственный показатель `Transition → exact book` неприменим: book причинно предшествует decision. Для скорости исполнения полезный аналог — `request → exact book`.

| Stage | Count | p50 | p95 | Max | Примечание |
|---|---:|---:|---:|---:|---|
| source first seen → reached/request captured | 17 | 135.0 s | 167.6 s | 174.0 s | ожидание публикации/доставки high-water |
| request captured → request created | 17 | 50.8 s | 68.2 s | 70.8 s | bridge/claim/request |
| source first seen → request created | 17 | 165.8 s | 220.6 s | 233.7 s | главный устойчивый bottleneck |
| request created → atomic worker received | 17 | 1.0 s | 79.7 s | 119.6 s | tail от serialization/перегрузки |
| atomic worker → exact capture start | 17 | 0.0 s | 0.0 s | 0.0 s | fast-path начинает exact capture сразу |
| exact capture start → exact book | 17 | 3.3 s | 27.2 s | 28.4 s | HTTP/event/token/book capture |
| request created → exact book | 17 | 5.1 s | 84.4 s | 123.7 s | p95 раздувает ожидание worker |
| exact book → Transition decision | 17 | 0.0 s | 0.4 s | 0.8 s | практически мгновенно |
| source first seen → Transition/book | 17 | 207.2 s | 252.0 s | 275.0 s | все 17 уложились в 5 минут |
| Transition decision → visible card | 17 | 29.5 s | 120.0 s | 317.9 s | отчётный observer; exact book уже получен |
| source first seen → visible card | 17 | 232.9 s | 345.5 s | 386.9 s | card visibility не равна book latency |

Вывод: HTTP exact-book не является главным препятствием. Его p50 — `3.3 s`. Основные резервы находятся до создания request и в редком ожидании atomic worker.

## Ресурсы Server68

| Ресурс | Фактическое значение | Пик/наблюдение | Влияние на source→card |
|---|---:|---:|---|
| vCPU | 2 | оба ядра 99.7–100% заняты в canary | прямое |
| load average | 12.23 / 14.09 / 12.96 | sar: run queue до 30; отдельный vmstat 18–22 | прямое scheduler contention |
| CPU PSI `some` | 98.84% / 98.88% / 98.76% | практически постоянное ожидание CPU | прямое |
| CPU за день | user 22.73%, nice 42.81%, system 18.84%, idle 5.93% | nice+user+system ≈84% | фон съедает CPU, приоритет не устраняет конкуренцию |
| iowait | среднее 7.11%; короткий canary 0–0.5% | vda util 8.5–9.5% в canary | вторично, диск не главный текущий bottleneck |
| steal | среднее 2.59%; canary 1–1.5% | умеренно | не объясняет load 7–14 |
| RAM | 3.8 GiB, available около 2.0 GiB в снимке | memory PSI some 18–20% | вторично |
| swap | 668 MiB занято | sar avg swap-in/out 4788/3454 pages/s | усиливает latency и I/O pressure |
| disk | 61/77 GiB, 80% | 16 GiB свободно | не причина CPU delay, но требует наблюдения |

У critical units нет CPU affinity. Atomic worker имеет `CPUWeight=900`, но также `CPUQuota=50% одного CPU`, `MemoryMax=384 MiB`, `TimeoutStartSec=120s`. Source trigger имеет weight 1000 и quota 50%. Фоновые shadow units имеют Nice 10–19 и часто idle I/O, но их много; nice не предотвращает memory pressure, чтение больших файлов, systemd churn и использование оставшегося CPU.

## Timer storm

После `07:48Z` systemd зарегистрировал `6363` запуска `weather-*` за `175` минут, в которых были старты: среднее `36.36` старта на активную минуту, максимум `66` стартов за одну минуту. Это не один «тяжёлый процесс», а thundering herd из множества небольших и нескольких долгих jobs.

## Основные потребители Server68

Числа ниже — фактический короткий process-sample и CPU/memory последнего systemd invocation; это не долгосрочный billing-профиль.

| Process / contour | CPU / runtime | Физический или логический I/O | Frequency | Class |
|---|---|---|---|---|
| station-max-jump atomic | до 39% в sample; проблемный run 15.539 CPU-s / 120 s wall | exact event/token/book | event-driven | A — CRITICAL |
| source-first-seen reached trigger | до 35% в sample | малый receipt/requests journal | event-driven | A — CRITICAL |
| Transition natural paper bridge | 35.990 CPU-s; 128 MiB RAM, 296 MiB swap peak | cards/owners/paper evidence | 5 min after inactive | A — CRITICAL ECONOMY |
| source divergence shadow | 43.27 CPU-s / ~938 s; 160 MiB cap | 535.9 MiB physical reads за 67 s в sample | every minute, non-reentrant while active | C — RESEARCH |
| owner-blocked shadow | 33.74 CPU-s / ~639 s; 128 MiB | 740.3 MiB physical reads за 106 s в sample | 5 min after inactive | C — RESEARCH |
| full temperature ladder books | 31.93 CPU-s / 71 s | все активные ladder books | every 5 min | B — NECESSARY BACKGROUND |
| official closeout shadow | 36.96 CPU-s / 326 s; 236.8 MiB | 291.7 MiB reads в текущем sample | every 15 min | B — NECESSARY BACKGROUND |
| WeatherBuck v2 closeout-only | 31.21 CPU-s / 346 s; 226 MiB | legacy portfolio closeout | hourly | B — NECESSARY BACKGROUND |
| flip paper shadow | 16.2 CPU-s / 111 s; 266.9 MiB RAM | 93.2 MiB read + 22 MiB write за 106 s | hourly | C — RESEARCH |
| reprice strategy lab | 7.6% среднего CPU за 66 s; 137 MiB RAM | 72 MiB read + 26.8 MiB write | periodic | C — RESEARCH |
| WeatherBuck early-value board | 27% среднего CPU за 15 s; 135 MiB RAM | 57.5 MiB physical read | periodic | C — REPORT/RESEARCH |
| operator paper portfolio | 7.6% среднего CPU за 33 s; 110 MiB RAM | 9.9 MiB read + 3.4 MiB write | periodic | C — REPORTING |

`D — REDUNDANT`: в рамках этого latency-аудита ни один процесс не объявлен redundant. Для удаления нужен отдельный dependency/consumer proof.

## Доказанный конфликт

### LIMC 2026-08-29, 27→28

| Timestamp | Event |
|---|---|
| 09:25:45 | source first seen |
| 09:27:08 | reached/request captured |
| 09:28:15.514 | request created |
| 09:27:47–09:29:47 | уже работавший atomic service исчерпал 120 s timeout; всего 15.539 CPU-s; systemd завершил его `status=15/TERM` |
| 09:30:13 | следующий atomic service started |
| 09:30:15.144 | atomic worker received request |
| 09:30:19.191 | exact book received |
| 09:30:20 | Transition decision |

Интервалы: `source→request = 150.514 s`, `request→worker = 119.629 s`, `worker→book = 4.048 s`, `source→book = 274.191 s`.

В `09:30` sysstat зафиксировал run queue `21` и load `26.90`. В том же окне одновременно стартовали/работали full temperature ladder, natural paper bridge, canary observer, operational edge, execution lab, source audits, paper accounting и многочисленные shadow jobs.

Это достаточное техническое доказательство, что exact-book был задержан не сетью Polymarket: request уже существовал, но canonical worker получил его только после timeout предыдущего запуска. Нагрузка и serialization совместно создали хвост. Отделить долю чистого scheduler wait от чтения/swap до секунды по ретроспективным данным нельзя, поэтому формулировка — `CPU/MEMORY CONTENTION + SERIALIZED WORKER TIMEOUT`, а не «только CPU».

### Другие медленные события

У OEJN request→book был `71.7 s`; у EDDM — `30.0 s`. Их окна совпадают с высоким load и многочисленными timer starts, но отдельного timeout/lock receipt для них не найдено. Их связь с конкретным background job классифицирована `PARTIAL`, а не доказанная причина.

## TOP-5 фоновых кандидатов, способных мешать critical path

1. `source_divergence_shadow_v1` — долгий почти непрерывный reader, сотни MiB за цикл, C.
2. `transition_v2_owner_blocked_shadow_v1` — большой повторный read card journal, C.
3. `temperature_ladder_books` — нужный, но тяжёлый all-market capture; столкнулся по времени с exact atomic, B.
4. `flip_paper_shadow` / `reprice_strategy_lab` — тяжёлые исследовательские пересчёты с крупными read/write, C.
5. `WeatherBuck early-value` и operator portfolio boards — отчётные полные перечитывания на перегруженном authoritative host, C.

Official closeout и WeatherBuck closeout тоже тяжёлые, но их нельзя переносить или отключать без доказательства сохранности lifecycle; они остаются B.

## Потенциальный выигрыш

- Удаление только очереди `request→worker` из tail может сэкономить около `79 s` на p95 и до `119 s` в доказанном LIMC-кейсе.
- Exact capture после фактического старта worker занимает p50 `3.3 s`, поэтому увеличивать HTTP-параллелизм сейчас не нужно.
- Новый immediate receipt пока имеет только 5 полных claim timestamps: p50 `source→claim = 89.9 s`, claim→request `4.0 s`. Если он стабильно заменит старое ожидание, наблюдаемый median source→request потенциально может сократиться примерно на 70 секунд, но это пока `PARTIAL`, не обещание.
- Реалистичный первый технический резерв по source→book — порядка `60–120 s` в tail. Доказательств для большего обещания нет.

## Минимальный порядок оптимизации — не выполнен в этом аудите

1. **Сначала устранить thundering herd вокруг atomic worker:** сохранить единственного canonical writer, но не допускать, чтобы C-jobs и полный ladder одновременно занимали оба CPU в момент event-driven request. Проверить canary на неизменность result hashes.
2. **Перенести/предвычислять на Server174 по одному C-контуру:** сначала source divergence, затем owner-blocked/reprice/flip. Только схема `immutable generation + SHA256 → Server68 consume`; shared writers запрещены.
3. **Убрать полные перечитывания card journals из C-отчётов:** инкрементальные checkpoints или компактные projections, не меняя торговые данные.
4. **Развести B-задачи по времени:** full ladder, closeout и health/reporting не должны образовывать минутный пик. Atomic exact-next остаётся приоритетным.
5. После каждого шага повторить natural canary и сравнить `source→request`, `request→worker`, p50/p95/max, delivery gaps и paper-state hash.

## Итоговые ответы

1. Самое медленное звено — `source_first_seen → request_created` (p50 165.8 s). В tail дополнительно появляется `request → worker` до 119.6 s.
2. CPU contention доказан: 2/2 CPU насыщены, CPU PSI ≈99%, run queue значительно выше 2, idle около 0–6%, активен swap.
3. TOP фоновой нагрузки: source divergence, owner-blocked shadow, full ladder, flip/reprice, WeatherBuck/operator boards.
4. Безопаснее всего оптимизировать/переносить C-контуры. Full ladder — не удалять, а развести с exact atomic. Closeout остаётся на 68 до отдельного lifecycle proof.
5. Доказанный доступный резерв — примерно 60–120 секунд в tail; медианный дополнительный резерв до request может быть около 70 секунд, но требует новых receipt-наблюдений.
6. Да: LIMC 27→28 — доказанный exact-book delay из-за timeout/serialization на перегруженном Server68.

## Текущее здоровье и безопасность

- Fleet health на `2026-08-29T10:40:48Z`: `AMBER / NEEDS_COVERAGE`.
- `102/102` source identities и transition routes доказаны.
- Bridge delivery gaps `0`, canary delivery gaps `0`.
- Post-latency-boundary `17/17 <= 300 s`, latency status `PROVEN`.
- AMBER вызван `12` model-context missing, а не текущим causal-latency SLA.
- Во время аудита `systemctl --failed` показывал один `polymeteo-deadman-68.service`; ремонт не выполнялся.
- Никакие сервисы/таймеры/cron не менялись и не перезапускались.
- Модель, Transition V2, sources, exact bucket, sizing, TP, owners, paper-state, PnL и activation boundaries не изменялись.
- Live, orders, risk и Telegram не включались и не менялись.
